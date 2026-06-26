import os
import json
import base64
import queue
import threading
from typing import Optional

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

            app = agent_service.compile_graph()
            inputs = {"messages": initial_messages}

            # 4. Stream Generator function
            def event_stream():
                final_usage = {}
                ai_response_text = ""
                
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
                                sentence_queue.put(truncated)
                                total_sent_len += len(truncated)
                        audio_truncated = True
                    else:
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
                        use_tts=use_tts,
                        accumulated_audio_bytes=accumulated_audio_bytes,
                        audio_format=audio_format
                    )
                    saved = True
                    return new_msg

                def tts_worker():
                    from web.utils.tts import synthesize_audio
                    nonlocal audio_format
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
                                audio_bytes, fmt = synthesize_audio(clean_sentence, voice_id, gender, friend=friend)
                                if audio_bytes:
                                    audio_format = fmt
                                    accumulated_audio_bytes.append(audio_bytes)
                                    audio_b64 = base64.b64encode(audio_bytes).decode('utf-8')
                                    audio_queue.put(audio_b64)
                            except Exception as ex:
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
                            # Skip tool calls and tool call chunks from being rendered as text
                            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                                continue
                            if hasattr(msg, 'tool_call_chunks') and msg.tool_call_chunks:
                                continue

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
                                ai_response_text += content_str
                                yield f"data: {json.dumps({'content': content_str}, ensure_ascii=False)}\n\n"
                                
                                # Accumulate text for TTS processing
                                if use_tts:
                                    accumulated_sentence += content_str
                                    process_accumulated(is_final=False)

                            if hasattr(msg, 'usage_metadata') and msg.usage_metadata:
                                final_usage = msg.usage_metadata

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
