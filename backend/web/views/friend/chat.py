import os
import json
import base64
import queue
import threading
import logging
import time
from typing import Optional

logger = logging.getLogger('chat')

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer
from django.http import StreamingHttpResponse

from web.models.friend import Friend, Message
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
            search_enabled = request.data.get('search_enabled', False)
            voice_enabled = request.data.get('voice_enabled', False)

            if not friend_id:
                return Response({'result': False, 'msg': 'friend_id is required.'})
            if not user_message_text:
                return Response({'result': False, 'msg': 'message is required.'})

            # 2. Get Friend relationship
            try:
                friend = Friend.objects.select_related('character__detail').get(id=friend_id, me__user=request.user)
            except Friend.DoesNotExist:
                return Response({'result': False, 'msg': 'Friend relationship not found.'})

            character = friend.character

            # 3. Initialize AgentService to build prompt and graph
            agent_service = AgentService(
                friend=friend,
                user_message_text=user_message_text,
                search_enabled=search_enabled
            )
            prompt_text = agent_service.build_prompt()
            initial_messages = agent_service.get_initial_messages(prompt_text)
            dumped_input = json.dumps([m.model_dump() for m in initial_messages], ensure_ascii=False)[:10000]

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
                
                # Setup TTS queue if voice is enabled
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
                
                sentence_queue: queue.Queue[str] = queue.Queue()
                audio_queue: queue.Queue[Optional[str]] = queue.Queue()
                llm_finished = threading.Event()
                accumulated_sentence = ""
                
                accumulated_audio_bytes = []
                audio_format = "mp3"
                saved = False
                total_sent_len = 0
                audio_truncated = False

                import re
                punc_pattern = re.compile(
                    r'(?:[。！？\n]|(?<![Mm]r)(?<![Dd]r)(?<![Mm]s)(?<![Mm]rs)(?<![Jj]r)(?<![Ss]r)(?<!e\.g)(?<!i\.e)(?<!vs)(?<!\d)[.?!;](?=\s|$))'
                )

                def send_to_tts(sentence: str):
                    nonlocal total_sent_len, audio_truncated
                    if audio_truncated:
                        return
                    
                    clean_s = sentence.strip()
                    if not clean_s:
                        return
                        
                    if total_sent_len + len(clean_s) > 150:
                        allowed_len = 150 - total_sent_len
                        if allowed_len > 0:
                            from web.utils.tts import truncate_text_for_tts
                            truncated = truncate_text_for_tts(clean_s, max_len=allowed_len)
                            if truncated:
                                # ── LOG 3: 发给 TTS 的文本（截断） ─────────────────────
                                logger.info("\n🔊 [TTS INPUT][truncated] %r", truncated)
                                sentence_queue.put(truncated)
                                total_sent_len += len(truncated)
                        audio_truncated = True
                    else:
                        # ── LOG 3: 发给 TTS 的文本 ──────────────────────────────
                        logger.info("\n🔊 [TTS INPUT] %r", clean_s)
                        sentence_queue.put(clean_s)
                        total_sent_len += len(clean_s)

                def process_accumulated(is_final=False):
                    nonlocal accumulated_sentence
                    if audio_truncated:
                        accumulated_sentence = ""
                        return
                        
                    while len(accumulated_sentence) > 0:
                        matches = list(punc_pattern.finditer(accumulated_sentence))
                        if matches:
                            first_match = matches[0]
                            end_idx = first_match.end()
                            sentence = accumulated_sentence[:end_idx]
                            accumulated_sentence = accumulated_sentence[end_idx:]
                            send_to_tts(sentence)
                            continue
                            
                        if len(accumulated_sentence) >= 35:
                            lvl2_pattern = re.compile(r'[，、：,:]')
                            lvl2_matches = list(lvl2_pattern.finditer(accumulated_sentence))
                            if lvl2_matches:
                                last_match = lvl2_matches[-1]
                                end_idx = last_match.end()
                                sentence = accumulated_sentence[:end_idx]
                                accumulated_sentence = accumulated_sentence[end_idx:]
                                send_to_tts(sentence)
                                continue
                                
                        if len(accumulated_sentence) >= 50:
                            sentence = accumulated_sentence[:50]
                            accumulated_sentence = accumulated_sentence[50:]
                            send_to_tts(sentence)
                            continue
                            
                        if is_final:
                            send_to_tts(accumulated_sentence)
                            accumulated_sentence = ""
                        break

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
                        use_tts=use_tts,
                        accumulated_audio_bytes=accumulated_audio_bytes,
                        audio_format=audio_format
                    )
                    saved = True
                    return new_msg

                def tts_worker():
                    from web.utils.tts import synthesize_audio
                    nonlocal audio_format, t_first_audio
                    while True:
                        try:
                            sentence = sentence_queue.get(timeout=0.1)
                        except queue.Empty:
                            if llm_finished.is_set():
                                break
                            continue
                        
                        clean_sentence = sentence.strip()
                        if clean_sentence:
                            try:
                                t_tts_start = time.monotonic()
                                audio_bytes, fmt = synthesize_audio(clean_sentence, voice_id, gender, friend=friend)
                                t_tts_elapsed = time.monotonic() - t_tts_start
                                if audio_bytes:
                                    audio_format = fmt
                                    accumulated_audio_bytes.append(audio_bytes)
                                    audio_b64 = base64.b64encode(audio_bytes).decode('utf-8')
                                    logger.info(
                                        "\n✅ [TTS OUTPUT] text=%r  format=%s  bytes=%d  耗时=%.2fs",
                                        clean_sentence, fmt, len(audio_bytes), t_tts_elapsed
                                    )
                                    if t_first_audio is None:
                                        t_first_audio = time.monotonic()
                                        logger.info(
                                            "\n🔔 [首音频就绪] 自请求进入=%.2fs  自 LLM 结束=%.2fs",
                                            t_first_audio - t0,
                                            (t_first_audio - t_llm_done) if t_llm_done else 0
                                        )
                                    audio_queue.put(audio_b64)
                            except Exception as ex:
                                logger.error("\n❌ [TTS ERROR] text=%r  error=%s", clean_sentence, ex)
                                print(f"TTS Error in thread: {ex}")
                        
                        sentence_queue.task_done()
                    
                    audio_queue.put(None)
                
                try:
                    if use_tts:
                        tts_thread = threading.Thread(target=tts_worker, daemon=True)
                        tts_thread.start()
                    else:
                        tts_thread = None

                    from langchain_core.messages import BaseMessageChunk

                    for msg, metadata in app.stream(inputs, stream_mode="messages"):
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
                                # 追踪 { } 深度，深度 > 0 的字符属于 JSON 块，不输出/送 TTS/存数据库。
                                # 这个方法正确处理混合 chunk（如 "对白...{"）和嵌套括号。
                                clean_content_chars = []
                                for ch in content_str:
                                    if ch == '{':
                                        _json_brace_depth += 1
                                    elif ch == '}':
                                        _json_brace_depth = max(0, _json_brace_depth - 1)
                                    elif _json_brace_depth == 0:
                                        clean_content_chars.append(ch)
                                clean_content = ''.join(clean_content_chars)

                                # 只有当剥除后还有非空内容时，才输出给前端/存入 DB/送往 TTS
                                if clean_content:
                                    ai_response_text += clean_content
                                    yield f"data: {json.dumps({'content': clean_content}, ensure_ascii=False)}\n\n"

                                    if use_tts:
                                        accumulated_sentence += clean_content
                                        process_accumulated(is_final=False)

                            if hasattr(msg, 'usage_metadata') and msg.usage_metadata:
                                new_usage = msg.usage_metadata
                                # 提取模型名（存在于 response_metadata 里）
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
                                    # 按模型分组累加
                                    entry = model_usage.setdefault(model_name, {'input': 0, 'output': 0})
                                    entry['input']  += new_in
                                    entry['output'] += new_out
                                    # 汇总到 final_usage
                                    if not isinstance(final_usage, dict):
                                        final_usage = {'input_tokens': 0, 'output_tokens': 0, 'total_tokens': 0}
                                    final_usage['input_tokens']  = final_usage.get('input_tokens', 0)  + new_in
                                    final_usage['output_tokens'] = final_usage.get('output_tokens', 0) + new_out
                                    final_usage['total_tokens']  = final_usage['input_tokens'] + final_usage['output_tokens']

                        # Yield any pending audio chunks synthesized so far
                        if use_tts:
                            while not audio_queue.empty():
                                try:
                                    audio_chunk = audio_queue.get_nowait()
                                    if audio_chunk is None:
                                        break
                                    yield f"data: {json.dumps({'audio': audio_chunk}, ensure_ascii=False)}\n\n"
                                except queue.Empty:
                                    break

                    # ── LOG 2: 模型完整输出（在信号前记录，确保一定打印）────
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

                    # Signal that LLM generation has finished
                    llm_finished.set()

                    if use_tts:
                        process_accumulated(is_final=True)

                    # Check one last time for any events triggered at the end
                    while agent_service.triggered_events:
                        ev = agent_service.triggered_events.pop(0)
                        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

                    # Drain remaining audio chunks from the queue
                    if use_tts and tts_thread:
                        while True:
                            try:
                                audio_chunk = audio_queue.get(timeout=5.0)
                                if audio_chunk is None:
                                    break
                                yield f"data: {json.dumps({'audio': audio_chunk}, ensure_ascii=False)}\n\n"
                            except queue.Empty:
                                if not tts_thread.is_alive():
                                    break

                    # ── 等待后台图片生成线程（最多30s）────────────────────────────
                    if agent_service.image_threads:
                        logger.info("\n⏳ [照片等待] 等待后台图片生成线程完成 (共 %d 个)...", len(agent_service.image_threads))
                        for _img_thread in agent_service.image_threads:
                            _img_thread.join(timeout=30.0)
                            if _img_thread.is_alive():
                                logger.warning("\n⚠️ [照片等待] 线程超时(30s)，可能图片未生成完成")
                        logger.info("\n✅ [照片等待] 所有图片线程已完成，generated_images=%s", agent_service.generated_images)

                    new_message = save_to_db()
                    if new_message:
                        audio_url = ""
                        if new_message.audio_file:
                            from django.conf import settings
                            audio_url = request.build_absolute_uri(settings.MEDIA_URL + new_message.audio_file)

                        meta_data = {
                            'id': new_message.id,
                            'user_message': new_message.user_message,
                            'output': new_message.output,
                            'message_type': new_message.message_type,
                            'create_time': new_message.create_time.isoformat(),
                            'audio_url': audio_url,
                            'usage': final_usage,
                            'audio_truncated': audio_truncated
                        }
                        yield f"data: {json.dumps({'meta': meta_data}, ensure_ascii=False)}\n\n"

                        # Save generated images to database and yield metadata
                        for img_url in agent_service.generated_images:
                            img_msg = ChatHistoryService.save_image_message(
                                friend=friend,
                                user_message_text=user_message_text,
                                img_url=img_url,
                                dumped_input=dumped_input
                            )
                            img_meta = {
                                'id': img_msg.id,
                                'user_message': img_msg.user_message,
                                'output': request.build_absolute_uri(img_msg.output) if img_msg.output.startswith('/') else img_msg.output,
                                'message_type': img_msg.message_type,
                                'create_time': img_msg.create_time.isoformat(),
                                'usage': {}
                            }
                            yield f"data: {json.dumps({'meta': img_meta}, ensure_ascii=False)}\n\n"

                    yield "data: [DONE]\n\n"
                finally:
                    if not saved:
                        try:
                            save_to_db()
                        except Exception as e:
                            print(f"Error saving chat history in finally block: {e}")

            response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
            response['Cache-Control'] = 'no-cache'
            response['X-Accel-Buffering'] = 'no'
            return response

        except Exception as e:
            return Response({
                'result': False,
                'msg': f"AI Chat Error: {str(e)}"
            })
