import os
import json
import base64
import threading
import logging
import time

logger = logging.getLogger('chat')

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer
from django.http import StreamingHttpResponse
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from web.models.friend import Friend
from web.services.agent_service import AgentService
from web.services.chat_history_service import ChatHistoryService

# Define a pseudo-renderer to prevent DRF errors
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
            # 1. Read request parameters
            friend_id = request.data.get('friend_id')
            user_message_text = request.data.get('message', '').strip()
            voice_enabled = request.data.get('voice_enabled', False)

            if not friend_id:
                return Response({'result': False, 'msg': 'friend_id is required.'}, status=400)
            if not user_message_text:
                return Response({'result': False, 'msg': 'message is required.'}, status=400)

            # 2. Get Friend relationship
            try:
                friend = Friend.objects.select_related('character__detail').get(id=friend_id, me__user=request.user)
            except Friend.DoesNotExist:
                return Response({'result': False, 'msg': 'Friend relationship not found.'}, status=404)

            character = friend.character

            # 3. Initialize AgentService to build prompt and graph
            agent_service = AgentService(
                friend=friend,
                user_message_text=user_message_text
            )
            prompt_text = agent_service.build_prompt()
            initial_messages = agent_service.get_initial_messages(prompt_text)
            
            # Extract only essential fields to clean up logs and save database space
            clean_input_list = [{"type": m.type, "content": m.content} for m in initial_messages]
            dumped_input = json.dumps(clean_input_list, ensure_ascii=False)[:10000]

            # ── LOG 1: 模型收到的完整输入 ──────────────────────────────────────
            logger.info(
                "\n" + "═" * 60 +
                "\n📥 [LLM INPUT] friend=%s  user=%s"
                "\n%s"
                "\n" + "─" * 60,
                friend.id, request.user.username, dumped_input
            )

            app = agent_service.compile_graph()
            inputs = {"messages": initial_messages}

            # 4. Stream Generator function
            def event_stream():
                t0 = time.monotonic()         # 请求进入时刻
                t_first_token = None          # LLM 首个 token 到达时刻
                t_llm_done = None             # LLM 流结束时刻
                t_first_audio = None          # 首个音频 chunk 就绪时刻
                final_usage = {}
                model_usage = {}      # model_name → {'input': 0, 'output': 0}
                ai_response_text = ""
                _json_brace_depth = 0         # 字符级 { } 深度，屏蔽 JSON tool call 内容
                
                # Setup TTS if voice is enabled
                voice_id = character.voice_id
                gender = character.gender or "female"
                
                # Check provider
                provider = None
                if voice_id and ":" in voice_id:
                    provider = voice_id.split(":", 1)[0].lower()
                if not provider:
                    provider = os.environ.get("TTS_PROVIDER", "gemini").lower()
                
                has_gemini_key = bool(os.environ.get("GEMINI_API_KEY"))
                has_tts_capability = True
                if provider == "gemini" and not has_gemini_key:
                    has_tts_capability = False
                
                use_tts = voice_enabled and has_tts_capability
                accumulated_pcm_bytes = bytearray()
                saved = False

                def save_to_db():
                    nonlocal saved
                    if saved:
                        return None
                    new_msg = ChatHistoryService.save_chat_to_db(
                        friend=friend,
                        user_message_text=user_message_text,
                        ai_response_text=ai_response_text,
                        dumped_input=dumped_input,
                        final_usage=final_usage,
                        model_usage=model_usage,
                        use_tts=False,
                        accumulated_audio_bytes=[],
                        audio_format="wav"
                    )
                    saved = True
                    return new_msg

                try:
                    from langchain_core.messages import BaseMessageChunk
                    from langgraph.errors import GraphRecursionError

                    config = {"recursion_limit": 8}
                    stream_generator = app.stream(inputs, stream_mode="messages", config=config)
                    while True:
                        try:
                            msg, metadata = next(stream_generator)
                        except StopIteration:
                            break
                        except GraphRecursionError as gre:
                            logger.warning("Graph recursion limit reached: %s", gre)
                            fallback_reply = f"*{character.name} scratches head and smiles* Oops, I got a bit distracted just now. What were we saying?"
                            yield f"data: {json.dumps({'content': fallback_reply}, ensure_ascii=False)}\n\n"
                            ai_response_text = fallback_reply
                            break

                        # Yield any events triggered during tool execution (e.g. emotion change, images, memory info)
                        while agent_service.triggered_events:
                            ev = agent_service.triggered_events.pop(0)
                            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

                        if isinstance(msg, BaseMessageChunk):
                            if msg.content:
                                if isinstance(msg.content, list):
                                    content_str = ""
                                    for part in msg.content:
                                        if isinstance(part, dict):
                                            content_str += part.get("text", "")
                                        elif hasattr(part, "text"):
                                            content_str += part.text
                                        elif isinstance(part, str):
                                            content_str += part
                                else:
                                    content_str = msg.content

                                # 首个 token 时间
                                if content_str and t_first_token is None:
                                    t_first_token = time.monotonic()
                                    logger.info("\n⚡ [TTFT] 首 token 延迟=%.2fs", t_first_token - t0)

                                # ── 字符级剥除 JSON tool call 块 ───────────────
                                clean_content_chars = []
                                for ch in content_str:
                                    if ch == '{':
                                        _json_brace_depth += 1
                                    elif ch == '}':
                                        _json_brace_depth = max(0, _json_brace_depth - 1)
                                    elif _json_brace_depth == 0:
                                        clean_content_chars.append(ch)
                                clean_content = ''.join(clean_content_chars)

                                # 只有当剥除后还有非空内容时，才输出给前端/存入 DB
                                if clean_content:
                                    ai_response_text += clean_content
                                    yield f"data: {json.dumps({'content': clean_content}, ensure_ascii=False)}\n\n"

                            if hasattr(msg, 'usage_metadata') and msg.usage_metadata:
                                new_usage = msg.usage_metadata
                                model_name = 'unknown'
                                if hasattr(msg, 'response_metadata') and isinstance(msg.response_metadata, dict):
                                    model_name = (
                                        msg.response_metadata.get('model')
                                        or msg.response_metadata.get('model_name')
                                        or msg.response_metadata.get('model_version')
                                        or 'unknown'
                                    )
                                logger.info("\n📊 [USAGE RAW] model=%s  type=%s  repr=%s", model_name, type(new_usage).__name__, repr(new_usage))
                                new_in  = new_usage.get('input_tokens', 0)  if isinstance(new_usage, dict) else getattr(new_usage, 'input_tokens', 0)
                                new_out = new_usage.get('output_tokens', 0) if isinstance(new_usage, dict) else getattr(new_usage, 'output_tokens', 0)
                                if new_in > 0 or new_out > 0:
                                    entry = model_usage.setdefault(model_name, {'input': 0, 'output': 0})
                                    entry['input']  += new_in
                                    entry['output'] += new_out
                                    if not isinstance(final_usage, dict):
                                        final_usage = {'input_tokens': 0, 'output_tokens': 0, 'total_tokens': 0}
                                    final_usage['input_tokens']  = final_usage.get('input_tokens', 0)  + new_in
                                    final_usage['output_tokens'] = final_usage.get('output_tokens', 0) + new_out
                                    final_usage['total_tokens']  = final_usage['input_tokens'] + final_usage['output_tokens']

                    # ── LOG 2: 模型完整输出 ────
                    t_llm_done = time.monotonic()
                    logger.info(
                        "\n" + "─" * 60 +
                        "\n💬 [LLM OUTPUT] friend=%s  chars=%d  生成耗时=%.2fs  首token延迟=%.2fs"
                        "\n%s"
                        "\n" + "═" * 60,
                        friend.id, len(ai_response_text),
                        t_llm_done - t0,
                        (t_first_token - t0) if t_first_token else -1,
                        ai_response_text
                    )

                    # Check one last time for any events triggered at the end
                    while agent_service.triggered_events:
                        ev = agent_service.triggered_events.pop(0)
                        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

                    # Save main text message to DB early (so we have its ID for reply_to)
                    new_message = save_to_db()
                    agent_service.parent_message = new_message
                    agent_service.dumped_input = dumped_input

                    # If image thread was started, notify the frontend that an image is pending
                    if agent_service.image_threads:
                        yield f"data: {json.dumps({'type': 'image_pending', 'parent_message_id': new_message.id}, ensure_ascii=False)}\n\n"

                    # Yield any generated images metadata
                    for img_meta in agent_service.generated_images_metadata:
                        img_msg = img_meta['img_msg']
                        yield_meta = {
                            'id': img_msg.id,
                            'user_message': img_msg.user_message,
                            'output': img_msg.output,
                            'message_type': img_msg.message_type,
                            'create_time': img_msg.create_time.isoformat(),
                            'usage': {}
                        }
                        yield f"data: {json.dumps({'meta': yield_meta}, ensure_ascii=False)}\n\n"

                    # ── 4. 原生流式 TTS 合成（直接基于完整文字进行流式推流）────
                    if use_tts and ai_response_text:
                        from web.utils.tts import synthesize_audio_stream, pcm_to_wav
                        from django.core.files.base import ContentFile
                        from django.core.files.storage import default_storage
                        import uuid

                        try:
                            t_tts_start = time.monotonic()
                            for pcm_chunk, fmt in synthesize_audio_stream(
                                ai_response_text,
                                voice_id=voice_id,
                                gender=gender,
                                friend=friend,
                                character=character
                            ):
                                if pcm_chunk:
                                    if t_first_audio is None:
                                        t_first_audio = time.monotonic()
                                        logger.info(
                                            "\n🔔 [首音频Chunk就绪] 自请求进入=%.2fs  自 LLM 结束=%.2fs",
                                            t_first_audio - t0,
                                            (t_first_audio - t_llm_done) if t_llm_done else 0
                                        )
                                    accumulated_pcm_bytes.extend(pcm_chunk)
                                    audio_b64 = base64.b64encode(pcm_chunk).decode('utf-8')
                                    yield f"data: {json.dumps({'audio': audio_b64, 'format': 'pcm'}, ensure_ascii=False)}\n\n"

                            t_tts_elapsed = time.monotonic() - t_tts_start
                            logger.info("\n✅ [TTS STREAM 结束] bytes=%d  耗时=%.2fs", len(accumulated_pcm_bytes), t_tts_elapsed)

                            # 将累积的 PCM 封装为标准 WAV 文件持久化落盘并更新 DB
                            if accumulated_pcm_bytes:
                                final_wav = pcm_to_wav(bytes(accumulated_pcm_bytes), sample_rate=24000)
                                filename = f"msg_{uuid.uuid4().hex}.wav"
                                relative_path = f"audio_replies/{filename}"
                                default_storage.save(relative_path, ContentFile(final_wav))

                                if new_message:
                                    new_message.audio_file = relative_path
                                    new_message.save()
                        except Exception as e:
                            logger.error("\n❌ [TTS STREAM ERROR] error=%s", e, exc_info=True)

                    # Send final text message meta event (containing complete audio_url and usage stats)
                    if new_message:
                        audio_url = ""
                        if new_message.audio_file:
                            audio_url = default_storage.url(new_message.audio_file)

                        meta_data = {
                            'id': new_message.id,
                            'user_message': new_message.user_message,
                            'output': new_message.output,
                            'message_type': new_message.message_type,
                            'create_time': new_message.create_time.isoformat(),
                            'audio_url': audio_url,
                            'usage': final_usage,
                        }
                        yield f"data: {json.dumps({'meta': meta_data}, ensure_ascii=False)}\n\n"

                    yield "data: [DONE]\n\n"
                finally:
                    if not saved:
                        try:
                            save_to_db()
                        except Exception as e:
                            logger.error("Error saving chat history in finally block: %s", e, exc_info=True)

            response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
            response['Cache-Control'] = 'no-cache'
            response['X-Accel-Buffering'] = 'no'
            return response

        except Exception as e:
            logger.error("AI Chat Exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': "An error occurred during AI chat processing. Please try again later."
            }, status=500)
