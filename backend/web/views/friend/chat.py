import os
import json
import threading
import queue
import base64
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer
from django.utils.timezone import now
from django.http import StreamingHttpResponse
from web.models.friend import Friend, Message
from web.models.user import UserProfile
from web.views.friend.message.memory.update import update_memory

# Import LangChain / LangGraph components
from typing import Annotated, Sequence, Optional
from dataclasses import dataclass, field
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, SystemMessage, BaseMessageChunk
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages


# Define LangGraph Agent State
@dataclass
class AgentState:
    messages: Annotated[Sequence[BaseMessage], add_messages] = field(default_factory=list)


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

            # 2. Get Friend and UserProfile
            try:
                friend = Friend.objects.select_related('character__detail').get(id=friend_id, me__user=request.user)
            except Friend.DoesNotExist:
                return Response({'result': False, 'msg': 'Friend relationship not found.'})

            character = friend.character

            # 3. Construct Initial LangGraph messages with System Prompt & Memory
            initial_messages: list[BaseMessage] = []
            
            # Load prompt from CharacterDetail (large text, separate table)
            character_detail = getattr(character, 'detail', None)
            prompt_text = character_detail.prompt if character_detail else ''
            
            # Retrieve relevant character lore from LanceDB if indexed successfully
            if character.lore_status == 'success':
                # Skip RAG query for short greetings/casual talk to save network latency
                skip_rag = False
                clean_msg = user_message_text.lower().strip("?,.，。！？")
                if len(clean_msg) <= 4 or clean_msg in {"你好", "在吗", "早上好", "中午好", "下午好", "晚上好", "hi", "hello", "hey", "haha", "哈哈", "呵呵", "拜拜", "再见", "嗯", "哦", "拉倒", "好吧"}:
                    skip_rag = True
                
                if not skip_rag:
                    from web.utils.vector_db import query_character_lore
                    lore_chunks = query_character_lore(character.id, user_message_text, top_k=3)
                    if lore_chunks:
                        prompt_text += "\n【相关背景设定】\n"
                        for idx, chunk in enumerate(lore_chunks, 1):
                            prompt_text += f"{idx}. {chunk}\n"

            prompt_text += f'\n【长期记忆】\n{friend.memory or ""}\n'
            
            # System instructions for Tool usage (concise to speed up prefill)
            tool_instructions = (
                "\n\n[Tools]\n"
                "- `update_emotion(emotion)`: Call immediately if emotion changes (happy, shy, sad, love, angry, surprised, default).\n"
                "- `get_current_time()`: Call if user asks date/time.\n"
                "- `generate_selfie(scene_description)`: Call to show/send photos/selfies.\n"
                "- `save_key_memory(fact)`: Call immediately to save user personal facts (e.g. names, hobbies, schedule)."
            )
            
            # Guidelines for natural human conversation flow & response length limits
            chat_rules = (
                "\n\n[Chat Rules]\n"
                "- 保持像真实人类在社交软件上聊天一样自然、简短，避免冗长段落或连珠炮式的发言。\n"
                "- 每次回复建议字数在 30 ~ 80 字之间，最长严格控制在 120 字以内。\n"
                "- 优先以互动性的方式、反问或简短的情感回应来引导对话，不要单方向向用户输出大段背景设定或剧情。"
            )
            
            prompt_text += tool_instructions + chat_rules
            
            initial_messages.append(SystemMessage(content=prompt_text))

            # 4. Compile Chat History (Load up to 6 latest messages for context to speed up prefill)
            # No need to load LLM details — only user_message and output are required for context
            message_raw = list(Message.objects.filter(friend=friend).order_by('-id')[:6])
            message_raw.reverse()
            for msg in message_raw:
                initial_messages.append(HumanMessage(content=msg.user_message))
                initial_messages.append(AIMessage(content=msg.output))

            # Add the new user message
            initial_messages.append(HumanMessage(content=user_message_text))

            # Serialize the input prompt list
            dumped_input = json.dumps([m.model_dump() for m in initial_messages], ensure_ascii=False)[:10000]

            # 5. Define LangGraph Workflow & Tools
            triggered_events = []
            generated_images = []

            from langchain_core.tools import tool

            @tool
            def get_current_time() -> str:
                """Get the current local date, time, and day of the week.
                Call this tool when the user asks about the time, date, weekday, or what day it is today.
                """
                from django.utils.timezone import localtime, now
                local_dt = localtime(now())
                weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
                weekday_str = weekdays[local_dt.weekday()]
                return f"Current Date and Time: {local_dt.strftime('%Y-%m-%d %H:%M:%S')}, Day of the week: {weekday_str}."

            @tool
            def update_emotion(emotion: str) -> str:
                """Update your current emotional expression.
                Call this tool when your emotions change based on the user's input (e.g. when you feel shy, happy, sad, angry, surprised, love, or back to default).
                Allowed values for emotion: 'default', 'happy', 'shy', 'sad', 'angry', 'surprised', 'love'.
                """
                # Print debug info to Django server terminal console
                print(f"\n🔥 [情绪改变] 角色 '{character.name}' 的情绪改变为: '{emotion}'\n")
                triggered_events.append({'type': 'emotion', 'value': emotion})
                return f"Success: Emotion updated to '{emotion}'."

            @tool
            def save_key_memory(fact: str) -> str:
                """Save an important fact, preference, or schedule about the user to your long-term memory immediately.
                Call this when the user shares something significant about themselves (e.g., they just got a pet, their name, hobbies, plans, or preferences).
                """
                if friend is not None:
                    current_memory = friend.memory or ""
                    if fact not in current_memory:
                        if current_memory:
                            new_memory = current_memory + f"\n- {fact}"
                        else:
                            new_memory = f"- {fact}"
                        friend.memory = new_memory
                        friend.save()
                        triggered_events.append({'type': 'memory', 'value': fact})
                        return f"Successfully saved to memory: {fact}"
                return "Failed to save memory: Friend relation not found."

            @tool
            def generate_selfie(scene_description: str) -> str:
                """Generate and send a photo, selfie, or illustration of yourself based on the scene description.
                Call this when the user asks you to send a photo, a selfie, or an illustration of yourself in a certain scene.
                The scene_description parameter MUST be written in English. Translate the user's request and add descriptive elements (style, lighting, pose) to make the image beautiful.
                """
                import urllib.parse
                
                # 1. First channel: Nano Banana (via Gemini API)
                try:
                    from google import genai
                    from google.genai import types
                    import uuid
                    from django.conf import settings
                    
                    api_key_genai = os.environ.get("GEMINI_API_KEY")
                    if api_key_genai:
                        client = genai.Client(api_key=api_key_genai)
                        # Use the new recommended Gemini Image model: 'gemini-3.1-flash-image'
                        response = client.models.generate_content(
                            model='gemini-3.1-flash-image',
                            contents=scene_description,
                            config=types.GenerateContentConfig(
                                response_modalities=["IMAGE"],
                                image_config=types.ImageConfig(
                                    aspect_ratio="1:1"
                                )
                            )
                        )
                        image_bytes = None
                        if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
                            for part in response.candidates[0].content.parts:
                                if part.inline_data:
                                    image_bytes = part.inline_data.data
                                    break

                        if image_bytes:
                            # Save to Django media folder
                            unique_filename = f"{uuid.uuid4().hex}.jpg"
                            filepath = os.path.join(settings.MEDIA_ROOT, "selfies", unique_filename)
                            os.makedirs(os.path.dirname(filepath), exist_ok=True)
                            with open(filepath, 'wb') as f:
                                f.write(image_bytes)
                            
                            # Database path: always relative portable path
                            db_image_url = f"/media/selfies/{unique_filename}"
                            
                            # Client path: absolute URI
                            abs_url = request.build_absolute_uri(db_image_url)
                            triggered_events.append({'type': 'image_url', 'value': abs_url})
                            generated_images.append(db_image_url)
                            return abs_url
                except Exception as e:
                    print(f"Nano Banana image generation failed: {e}")
                
                # 2. Fallback channel: Pollinations.ai
                encoded_prompt = urllib.parse.quote(scene_description)
                image_url = f"https://image.pollinations.ai/p/{encoded_prompt}?width=512&height=512&nologo=true"
                triggered_events.append({'type': 'image_url', 'value': image_url})
                generated_images.append(image_url)
                return image_url

            tools = [get_current_time, update_emotion, save_key_memory, generate_selfie]

            from langgraph.prebuilt import ToolNode, tools_condition
            tool_node = ToolNode(tools)

            workflow = StateGraph(AgentState)

            # Node: Call LLM
            def call_model(state: AgentState):
                messages = state.messages
                
                api_key = os.environ.get("GEMINI_API_KEY")
                if not api_key:
                    raise ValueError("GEMINI_API_KEY is not configured in .env file.")

                llm = ChatGoogleGenerativeAI(
                    model="gemini-3.1-flash-lite",
                    google_api_key=api_key,
                )

                if search_enabled:
                    from google.genai import types as genai_types
                    google_search_tool = genai_types.Tool(google_search=genai_types.GoogleSearch())
                    llm_with_tools = llm.bind_tools(tools)
                    kwargs = getattr(llm_with_tools, "kwargs", {})
                    current_tools = list(kwargs.get('tools', []))
                    current_tools.append(google_search_tool)
                    llm_with_tools = llm_with_tools.bind(tools=current_tools)
                else:
                    llm_with_tools = llm.bind_tools(tools)

                response = llm_with_tools.invoke(messages)
                return {"messages": [response]}

            # Build graph nodes and transitions
            workflow.add_node("agent", call_model)
            workflow.add_node("tools", tool_node)
            workflow.add_edge(START, "agent")
            workflow.add_conditional_edges("agent", tools_condition)
            workflow.add_edge("tools", "agent")

            # Compile the graph
            app = workflow.compile()

            inputs = {"messages": initial_messages}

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
                    provider = os.environ.get("TTS_PROVIDER", "edge").lower()
                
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
                
                def tts_worker():
                    from web.utils.tts import synthesize_audio
                    nonlocal audio_format
                    while True:
                        try:
                            # Wait for a sentence to synthesize. If the LLM is done and queue is empty, we exit.
                            sentence = sentence_queue.get(timeout=0.1)
                        except queue.Empty:
                            if llm_finished.is_set():
                                break
                            continue
                        
                        clean_sentence = sentence.strip()
                        if clean_sentence:
                            try:
                                audio_bytes, fmt = synthesize_audio(clean_sentence, voice_id, gender)
                                if audio_bytes:
                                    audio_format = fmt
                                    accumulated_audio_bytes.append(audio_bytes)
                                    audio_b64 = base64.b64encode(audio_bytes).decode('utf-8')
                                    audio_queue.put(audio_b64)
                            except Exception as ex:
                                print(f"TTS Error in thread: {ex}")
                        
                        sentence_queue.task_done()
                    
                    audio_queue.put(None)
                
                if use_tts:
                    tts_thread = threading.Thread(target=tts_worker, daemon=True)
                    tts_thread.start()
                else:
                    tts_thread = None

                for msg, metadata in app.stream(inputs, stream_mode="messages"):
                    # Yield any events triggered during tool execution
                    while triggered_events:
                        ev = triggered_events.pop(0)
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
                                delimiters = [",", ".", "?", "!", ";", "\n", "，", "。", "？", "！", "；"]
                                if any(d in content_str for d in delimiters):
                                    last_idx = -1
                                    for d in delimiters:
                                        idx = accumulated_sentence.rfind(d)
                                        if idx > last_idx:
                                            last_idx = idx
                                    
                                    if last_idx != -1:
                                        sentence_to_send = accumulated_sentence[:last_idx+1]
                                        accumulated_sentence = accumulated_sentence[last_idx+1:]
                                        sentence_queue.put(sentence_to_send)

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
                if use_tts and accumulated_sentence.strip():
                    sentence_queue.put(accumulated_sentence)

                # Check one last time for any events triggered at the end
                while triggered_events:
                    ev = triggered_events.pop(0)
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

                # Token statistics extraction
                input_tokens = final_usage.get('input_tokens') or final_usage.get('prompt_tokens') or 0
                output_tokens = final_usage.get('output_tokens') or final_usage.get('completion_tokens') or 0
                total_tokens = final_usage.get('total_tokens') or (input_tokens + output_tokens)

                # Save the accumulated audio to media directory
                audio_relative_path = None
                if use_tts and accumulated_audio_bytes:
                    try:
                        from django.conf import settings
                        import uuid
                        
                        if audio_format == "wav":
                            # Strip the 44-byte WAV headers and combine raw PCM
                            raw_pcm = bytearray()
                            for chunk in accumulated_audio_bytes:
                                if len(chunk) > 44:
                                    raw_pcm.extend(chunk[44:])
                            # Re-wrap the combined PCM in a fresh WAV header
                            from web.utils.tts import pcm_to_wav
                            final_audio = pcm_to_wav(bytes(raw_pcm), sample_rate=24000)
                        else:
                            # MP3 can be concatenated directly
                            final_audio = b"".join(accumulated_audio_bytes)
                            
                        # Save file to media/audio_replies/
                        filename = f"msg_{uuid.uuid4().hex}.{audio_format}"
                        relative_path = f"audio_replies/{filename}"
                        full_path = os.path.join(settings.MEDIA_ROOT, "audio_replies", filename)
                        os.makedirs(os.path.dirname(full_path), exist_ok=True)
                        
                        with open(full_path, "wb") as f:
                            f.write(final_audio)
                            
                        audio_relative_path = relative_path
                    except Exception as e:
                        print(f"Error saving persistent audio file: {e}")

                # 6. Save message log and update timestamps
                # Message table only stores lightweight display fields
                new_message = Message.objects.create(
                    friend=friend,
                    user_message=user_message_text,
                    output=ai_response_text,
                    message_type='text',
                    audio_file=audio_relative_path
                )

                # Save LLM audit data (input prompt + token counts) to the detail table
                from web.models.friend import MessageLlmDetail
                MessageLlmDetail.objects.create(
                    message=new_message,
                    input=dumped_input,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    total_tokens=total_tokens,
                )

                # Update Friend last chat timestamp
                friend.last_chat_time = now()
                friend.save()

                # Increment Character chat count
                character.chat_count += 1
                character.save()

                # Update memory every 10 conversations asynchronously
                total_messages = Message.objects.filter(friend=friend).count()
                if total_messages % 10 == 0:
                    threading.Thread(target=update_memory, args=(friend,), daemon=True).start()

                # Yield final message metadata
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
                    'usage': final_usage
                }
                yield f"data: {json.dumps({'meta': meta_data}, ensure_ascii=False)}\n\n"

                # Save generated images to database and yield metadata
                for img_url in generated_images:
                    img_msg = Message.objects.create(
                        friend=friend,
                        user_message=user_message_text,
                        output=img_url,
                        message_type='image'
                    )
                    # Attach LLM audit detail (input prompt + zero tokens for images)
                    MessageLlmDetail.objects.create(
                        message=img_msg,
                        input=dumped_input,
                        input_tokens=0,
                        output_tokens=0,
                        total_tokens=0,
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

            response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
            response['Cache-Control'] = 'no-cache'
            response['X-Accel-Buffering'] = 'no'  # 禁止 nginx 缓冲
            return response

        except Exception as e:
            return Response({
                'result': False,
                'msg': f"AI Chat Error: {str(e)}"
            })


