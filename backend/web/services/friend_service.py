"""
Friend & Message domain service.

All friend CRUD, chat streaming orchestration, history/image polling, ASR, and TTS
business logic lives here and never touches DRF `Request` / `Response` objects.
"""
import base64
import json
import logging
import time
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db.models import Prefetch
from google.genai import types
from langchain_core.messages import BaseMessageChunk, ToolMessage
from langgraph.errors import GraphRecursionError

from web import realtime
from web.models.character import Character
from web.models.friend import Friend, Message, MessageStatus
from web.models.user import UserProfile
from web.services import photo_service
from web.services.agent_service import AgentService
from web.services.chat_history_service import discard_turn, finish_turn, start_photo, start_turn
from web.services.chat_stream import (
    SSE_DONE,
    TextChunkCleaner,
    UsageAccumulator,
    build_meta_payload,
    photo_events_for_turn,
    sse_event,
    stream_voice_reply,
)
from web.services.tts_service import synthesize_audio
from web.utils.ai_models import ASR_MODEL
from web.utils.errors import AppError, BadRequestError, ErrorCode, NotFoundError
from web.utils.gemini_key import (
    GeminiKeyError,
    classify_gemini_error,
    gemini_client,
    get_user_gemini_key,
    search_unavailable,
    translate_gemini_errors,
)

logger = logging.getLogger('chat')

FRIEND_PAGE_SIZE = 20
HISTORY_PAGE_SIZE = 10

ASR_SYSTEM_INSTRUCTION = """You are a precise, verbatim Speech-to-Text (ASR) engine.

TASK:
Transcribe the attached audio exactly as spoken. You MUST auto-detect the spoken language and output the transcription in that exact same language.

RULES:
1. LANGUAGE MATCHING: DO NOT TRANSLATE. Output the exact language spoken. (e.g., Output Japanese characters for Japanese speech, English for English speech, and Simplified Chinese for Chinese speech).
2. CODE-SWITCHING: If the speaker mixes multiple languages in a single sentence (e.g., Chinese mixed with English terms), transcribe the mixed languages exactly as spoken.
3. PUNCTUATION: Insert standard punctuation (.,?!) based on audio pauses and intonation.
4. VOCABULARY BIASING: Use the provided [CONTEXT CLUES] (including character name, tags, and settings context) to bias and correct homophones, proper nouns, specialized terminology, and character names. If a spoken phrase sounds phonetically similar to any name or term mentioned in the context cues, you MUST prioritize transcribing it as that specific proper noun instead of a common word or homophone.

OUTPUT CONSTRAINT:
Provide ONLY the final transcript. NO preambles, NO markdown formatting, NO explanations."""


class TTSSynthesisError(AppError):
    status_code = 500
    default_code = ErrorCode.INTERNAL_ERROR


# -- Friend CRUD ---------------------------------------------------------------

def list_friends(user, items_count: int = 0) -> list[Friend]:
    return list(
        Friend.objects
        .filter(me__user=user)
        .select_related('character__author__user')
        .order_by('-last_chat_time', '-create_time')[items_count : items_count + FRIEND_PAGE_SIZE]
    )


def get_or_create_friend(user, character_id: int) -> tuple[Friend, Character, bool]:
    character = Character.objects.select_related('author__user').filter(id=character_id).first()
    if not character:
        raise NotFoundError('Character not found.')

    user_profile, _ = UserProfile.objects.get_or_create(user=user)

    # Private characters can only be added by their author; existing friendships stay accessible.
    # Respond as "not found" so private character ids can't be probed.
    if not (
        character.is_public
        or character.author_id == user_profile.id
        or Friend.objects.filter(me=user_profile, character=character).exists()
    ):
        raise NotFoundError('Character not found.')

    friend, created = Friend.objects.get_or_create(me=user_profile, character=character)
    return friend, character, created


def remove_friend(user, friend_id: int) -> None:
    friend = Friend.objects.filter(id=friend_id, me__user=user).first()
    if not friend:
        raise NotFoundError('Friend not found or you do not have permission to remove it.')
    # Cascade deletes Messages; web/signals.py cleans up media files
    friend.delete()


# -- Chat History & Image Polling ----------------------------------------------

def get_chat_history(user, friend_id: int, last_message_id: int = 0) -> list[Message]:
    friend = Friend.objects.filter(id=friend_id, me__user=user).first()
    if not friend:
        raise NotFoundError('Friend not found')

    # 只返回已完成的消息和照片，排除生成中或失败的记录
    done_replies = Prefetch('replies', queryset=Message.objects.filter(status=MessageStatus.DONE))
    messages_query = (
        Message.objects
        .filter(friend=friend, reply_to__isnull=True, status=MessageStatus.DONE)
        .prefetch_related(done_replies)
        .order_by('-id')
    )
    if last_message_id > 0:
        messages_query = messages_query.filter(id__lt=last_message_id)

    return list(messages_query[:HISTORY_PAGE_SIZE])


def check_message_image(user, parent_message_id: int) -> dict:
    image_msg = (
        Message.objects.filter(
            reply_to_id=parent_message_id,
            message_type='image',
            friend__me__user=user,
        )
        .order_by('-id')
        .first()
    )
    if not image_msg:
        return {'status': 'pending'}

    status, error_code, error_msg = photo_service.status_of(image_msg)
    if status == MessageStatus.FAILED:
        return {'status': 'failed', 'code': error_code, 'msg': error_msg}
    if status != MessageStatus.DONE:
        return {'status': 'pending'}
    return {'status': 'ready', 'image_msg': image_msg}


# -- ASR & TTS -----------------------------------------------------------------

def transcribe_audio(user, audio_data: bytes, mime_type: str = 'audio/webm', friend_id: int | None = None) -> str:
    if not audio_data:
        raise BadRequestError('Empty audio data.')

    api_key = get_user_gemini_key(user)
    context_clues = []

    if friend_id is not None:
        friend = Friend.objects.select_related('character').filter(id=friend_id, me__user=user).first()
        if friend and friend.character:
            char = friend.character
            context_clues.append(f"- AI Character name: '{char.name}'")
            if char.tags:
                context_clues.append(f"- Specialized Vocabulary/Tags: '{char.tags}'")
            if char.profile:
                context_clues.append(f"- Character Setting/Profile Context: '{char.profile[:250].strip()}'")

            last_msg = (
                Message.objects.filter(friend=friend, reply_to__isnull=True, status=MessageStatus.DONE)
                .order_by('-id')
                .first()
            )
            if last_msg:
                if last_msg.user_message:
                    context_clues.append(f"- Previous User message: '{last_msg.user_message[:100]}'")
                if last_msg.output:
                    context_clues.append(f"- Last AI reply: '{last_msg.output[:100]}'")

    instruction = ASR_SYSTEM_INSTRUCTION
    if context_clues:
        instruction += "\n\n[CONTEXT CLUES]\n" + "\n".join(context_clues)

    with translate_gemini_errors():
        client = gemini_client(api_key)
        # 指令放在 system_instruction 里：放在内容里时模型不够遵守，偶尔会把普通话转写成繁体（实测）
        response = client.models.generate_content(
            model=ASR_MODEL,
            contents=[types.Part.from_bytes(data=audio_data, mime_type=mime_type or 'audio/webm')],
            config=types.GenerateContentConfig(system_instruction=instruction),
        )

    return (response.text or '').strip()


def synthesize_audition(
    user,
    *,
    text: str,
    voice_id: str,
    gender: str = 'female',
    tts_config: dict | None = None,
) -> tuple[str, str]:
    api_key = get_user_gemini_key(user)
    with translate_gemini_errors():
        audio_bytes, audio_format = synthesize_audio(
            text, voice_id, gender or 'female', tts_config=tts_config or None, api_key=api_key
        )
    if not audio_bytes:
        raise TTSSynthesisError('Could not synthesize speech')
    return base64.b64encode(audio_bytes).decode('utf-8'), audio_format


def synthesize_message_audio(user, message_id: int) -> str:
    message = Message.objects.select_related('friend__character').filter(
        id=message_id,
        friend__me__user=user,
    ).first()
    if not message:
        raise NotFoundError('Message not found')

    if message.audio_file:
        return default_storage.url(message.audio_file)

    if not message.output:
        raise BadRequestError('Message content is empty')

    # 已有语音文件时上面已直接返回，只有需要新合成时才用到用户的 Key
    api_key = get_user_gemini_key(user)
    character = message.friend.character
    with translate_gemini_errors():
        audio_bytes, audio_format = synthesize_audio(
            message.output,
            character.voice_id,
            character.gender or 'female',
            character=character,
            api_key=api_key,
        )
    if not audio_bytes:
        raise TTSSynthesisError('Could not synthesize speech')

    relative_path = f"audio_replies/msg_{uuid.uuid4().hex}.{audio_format}"
    default_storage.save(relative_path, ContentFile(audio_bytes))

    message.audio_file = relative_path
    message.save(update_fields=['audio_file'])
    return default_storage.url(message.audio_file)


# -- Chat Streaming ------------------------------------------------------------

def start_chat_stream(
    user,
    *,
    friend_id: int,
    message: str,
    voice_enabled: bool = False,
    photo_requested: bool = False,
    search_allowed: bool = False,
):
    friend = Friend.objects.select_related('character__detail').filter(
        id=friend_id, me__user=user
    ).first()
    if not friend:
        raise NotFoundError('Friend relationship not found.')

    api_key = get_user_gemini_key(user)

    # 先建好这一轮的记录（状态 GENERATING）：照片等附属内容从一开始就能挂在它下面
    turn = start_turn(friend, message)
    agent = AgentService(
        friend=friend,
        user_message_text=message,
        api_key=api_key,
        voice_enabled=voice_enabled,
        photo_requested=photo_requested,
        search_allowed=search_allowed,
    )
    initial_messages = agent.get_initial_messages()
    dumped_input = json.dumps(
        [{'type': m.type, 'content': m.content} for m in initial_messages],
        ensure_ascii=False,
    )[:10000]
    logger.info("📥 [LLM INPUT] friend=%s user=%s\n%s", friend.id, user.username, dumped_input)

    app = agent.compile_graph()
    return _chat_event_stream(
        app=app,
        initial_messages=initial_messages,
        turn=turn,
        agent=agent,
        dumped_input=dumped_input,
        api_key=api_key,
        user_id=user.id,
        voice_enabled=voice_enabled,
    )


def _chat_event_stream(*, app, initial_messages, turn, agent, dumped_input, api_key, user_id, voice_enabled):
    """一次聊天的完整流：1) 逐字推流 2) 落库 3) 推送照片状态 4) 流式语音 5) 发送 meta。"""
    t0 = time.monotonic()
    t_first_token = None
    character = agent.character
    cleaner = TextChunkCleaner()
    usage = UsageAccumulator()
    ai_response_text = ''
    photo_ids: list[int] = []
    finalized = False

    try:
        # 1. 推流 LLM 回复
        stream_gen = app.stream({'messages': initial_messages}, stream_mode='messages', config={'recursion_limit': 8})
        while True:
            try:
                msg, _ = next(stream_gen)
            except StopIteration:
                break
            except GraphRecursionError as gre:
                logger.warning("Graph recursion limit reached: %s", gre)
                fallback = f"*{character.name} scratches head and smiles* Oops, I got a bit distracted just now. What were we saying?"
                ai_response_text = fallback
                yield sse_event('content', content=fallback)
                break
            except Exception as e:
                error = classify_gemini_error(e)
                if error:
                    logger.warning("Gemini problem during chat: user=%s code=%s", user_id, error.code)
                else:
                    logger.error("Unexpected error during chat: user=%s", user_id, exc_info=True)
                    error = GeminiKeyError(
                        "Something went wrong while replying. Please try again.",
                        ErrorCode.INTERNAL_ERROR,
                        status=500,
                    )
                discard_turn(turn)
                finalized = True
                yield sse_event('error', msg=f"{error.msg} This message wasn't saved, so please send it again.", code=error.code)
                yield SSE_DONE
                return

            if isinstance(msg, ToolMessage):
                logger.info("📥 [TOOL RESULT] 工具 '%s' 返回结果 (len=%d)", getattr(msg, 'name', 'tool'), len(str(msg.content)))
                # 模型决定拍照后，立刻在主线程建照片记录并投递生图（和后面的文字推流并行，且不碰 LangGraph 的内部线程）
                while agent.pending_photo_scenes:
                    scene = agent.pending_photo_scenes.pop(0)
                    photo = start_photo(turn)
                    photo_ids.append(photo.id)
                    realtime.submit(photo_service.generate, photo.id, scene, api_key)
            if isinstance(msg, BaseMessageChunk):
                for tc in getattr(msg, 'tool_calls', None) or []:
                    logger.info("🔧 [TOOL CALL] %s | args=%s", tc.get('name'), tc.get('args'))
                clean_text = cleaner.feed(msg.content)
                if clean_text:
                    if t_first_token is None:
                        t_first_token = time.monotonic()
                        logger.info("⚡ [TTFT] 首 token 延迟=%.2fs", t_first_token - t0)
                    ai_response_text += clean_text
                    yield sse_event('content', content=clean_text)
                usage.record(msg)

        t_llm_done = time.monotonic()
        logger.info(
            "💬 [LLM OUTPUT] friend=%s chars=%d 耗时=%.2fs TTFT=%.2fs",
            turn.friend_id, len(ai_response_text), t_llm_done - t0, (t_first_token - t0) if t_first_token else -1,
        )

        # 联网搜索状态（搜索不可用时提示并由前端关掉开关；真的搜了时按条款原样显示搜索建议）
        if agent.search_failed:
            unavailable = search_unavailable()
            yield sse_event('warning', msg=unavailable.msg, code=unavailable.code)
        if agent.search_suggestions_html:
            yield sse_event('search_suggestions', html=agent.search_suggestions_html)

        # 2. 落库（标记这一轮为 DONE）
        finish_turn(turn, ai_response_text, dumped_input, usage.total, usage.by_model)
        finalized = True

        # 3. 照片状态（已失败则直接发 warning，否则发 image_pending 让前端轮询）
        yield from photo_events_for_turn(turn, photo_ids)

        # 4. 流式语音合成
        if voice_enabled and ai_response_text:
            yield from stream_voice_reply(turn, ai_response_text, character, api_key, t0=t0, t_llm_done=t_llm_done)

        # 5. 发送最终 meta 与结束标志
        yield sse_event('meta', meta=build_meta_payload(turn, usage.total))
        yield SSE_DONE

    finally:
        # 用户中途打断（发下一条、关窗口）连接断开：已生成文字就保存，一个字都没出就删掉空记录
        if not finalized:
            try:
                if ai_response_text.strip():
                    finish_turn(turn, ai_response_text, dumped_input, usage.total, usage.by_model)
                else:
                    discard_turn(turn)
            except Exception as e:
                logger.error("Error finalizing interrupted turn %s: %s", turn.id, e, exc_info=True)
