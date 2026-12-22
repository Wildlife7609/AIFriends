import json
import logging
import time

from django.http import StreamingHttpResponse
from langchain_core.messages import BaseMessageChunk, ToolMessage
from langgraph.errors import GraphRecursionError
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from web import realtime
from web.models.friend import Friend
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
from web.utils.errors import ErrorCode
from web.utils.gemini_key import GeminiKeyError, classify_gemini_error, get_user_gemini_key, search_unavailable

logger = logging.getLogger('chat')


# Define a pseudo-renderer to prevent DRF content negotiation errors on text/event-stream
class SSERenderer(BaseRenderer):
    media_type = 'text/event-stream'
    format = 'txt'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, (dict, list)):
            return json.dumps(data, ensure_ascii=False)
        return data


class FriendChatView(APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [SSERenderer]

    def post(self, request):
        try:
            friend_id = request.data.get('friend_id')
            user_message_text = request.data.get('message', '').strip()
            voice_enabled = request.data.get('voice_enabled', False)
            photo_requested = request.data.get('photo') is True
            search_allowed = request.data.get('search') is True

            if not friend_id:
                return Response({'result': False, 'msg': 'friend_id is required.'}, status=400)
            if not user_message_text:
                return Response({'result': False, 'msg': 'message is required.'}, status=400)

            friend = Friend.objects.select_related('character__detail').filter(
                id=friend_id, me__user=request.user
            ).first()
            if not friend:
                return Response({'result': False, 'msg': 'Friend relationship not found.'}, status=404)

            try:
                api_key = get_user_gemini_key(request.user)
            except GeminiKeyError as e:
                return e.to_response()

            # 先建好这一轮的记录（状态 GENERATING）：照片等附属内容从一开始就能挂在它下面
            turn = start_turn(friend, user_message_text)
            agent = AgentService(
                friend=friend,
                user_message_text=user_message_text,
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
            logger.info("📥 [LLM INPUT] friend=%s user=%s\n%s", friend.id, request.user.username, dumped_input)

            app = agent.compile_graph()
            stream = _chat_event_stream(
                app=app,
                initial_messages=initial_messages,
                turn=turn,
                agent=agent,
                dumped_input=dumped_input,
                api_key=api_key,
                user_id=request.user.id,
                voice_enabled=voice_enabled,
            )
            response = StreamingHttpResponse(stream, content_type='text/event-stream')
            response['Cache-Control'] = 'no-cache'
            response['X-Accel-Buffering'] = 'no'
            return response

        except Exception as e:
            logger.error("AI Chat Exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': "An error occurred during AI chat processing. Please try again later.",
            }, status=500)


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
                    error = GeminiKeyError("Something went wrong while replying. Please try again.", ErrorCode.CHAT_FAILED, status=500)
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
