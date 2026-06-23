import os
import json
import threading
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
from typing import Annotated, Sequence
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

            if not friend_id:
                return Response({'result': False, 'msg': 'friend_id is required.'})
            if not user_message_text:
                return Response({'result': False, 'msg': 'message is required.'})

            # 2. Get Friend and UserProfile
            try:
                friend = Friend.objects.get(id=friend_id, me__user=request.user)
            except Friend.DoesNotExist:
                return Response({'result': False, 'msg': 'Friend relationship not found.'})

            character = friend.character

            # 3. Construct Initial LangGraph messages with System Prompt & Memory
            initial_messages: list[BaseMessage] = []
            
            prompt_text = character.prompt or ''
            
            # Retrieve relevant character lore from LanceDB if indexed successfully
            if character.lore_status == 'success':
                from web.utils.vector_db import query_character_lore
                lore_chunks = query_character_lore(character.id, user_message_text, top_k=3)
                if lore_chunks:
                    prompt_text += "\n【相关背景设定】\n"
                    for idx, chunk in enumerate(lore_chunks, 1):
                        prompt_text += f"{idx}. {chunk}\n"

            prompt_text += f'\n【长期记忆】\n{friend.memory or ""}\n'
            
            # System instructions for Tool usage (forcing AI to call emotion/memory tools dynamically)
            tool_instructions = (
                "\n\n[System Instructions for Interactive Tools]\n"
                "1. You have a tool to update your emotional state: `update_emotion`.\n"
                "   - If the user praises, flatters, or says something sweet to you, call `update_emotion('shy')` or `update_emotion('happy')` immediately before replying.\n"
                "   - If the user criticizes, insults, or says something offensive/sad (e.g., '你太难看了', '你真笨', '我很伤心'), call `update_emotion('sad')` immediately.\n"
                "   - If the user expresses romantic interest, confesses, flirts, or says something very affectionate (e.g., '我喜欢你', '我爱你'), call `update_emotion('love')` immediately.\n"
                "   - If the user attacks you, insults you aggressively, or makes you extremely angry, call `update_emotion('angry')` immediately.\n"
                "   - If the user shares shocking, unexpected, or surprising news (e.g., '我中彩票了', '我今天离职了', '猜猜发生了什么'), call `update_emotion('surprised')` immediately.\n"
                "   - If the conversation returns to normal, casual talk, call `update_emotion('default')`.\n"
                "2. You can query the current date and time using `get_current_time` if the user asks.\n"
                "3. You can generate illustrations/selfies of yourself using `generate_selfie` when requested.\n"
                "4. You can save user facts immediately using `save_key_memory` if they tell you new personal details."
            )
            prompt_text += tool_instructions
            
            initial_messages.append(SystemMessage(content=prompt_text))

            # 4. Compile Chat History (Load up to 10 latest messages for context and reverse)
            message_raw = list(Message.objects.filter(friend=friend).order_by('-id')[:10])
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
                        # Use the new recommended Gemini Image model: 'gemini-2.5-flash-image'
                        response = client.models.generate_content(
                            model='gemini-2.5-flash-image',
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
                    model="gemini-3.5-flash",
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
                        if hasattr(msg, 'usage_metadata') and msg.usage_metadata:
                            final_usage = msg.usage_metadata

                # Check one last time for any events triggered at the end
                while triggered_events:
                    ev = triggered_events.pop(0)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

                # Token statistics extraction
                input_tokens = final_usage.get('input_tokens') or final_usage.get('prompt_tokens') or 0
                output_tokens = final_usage.get('output_tokens') or final_usage.get('completion_tokens') or 0
                total_tokens = final_usage.get('total_tokens') or (input_tokens + output_tokens)

                # 6. Save message log and update timestamps
                new_message = Message.objects.create(
                    friend=friend,
                    user_message=user_message_text,
                    input=dumped_input,
                    output=ai_response_text,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    total_tokens=total_tokens,
                    message_type='text'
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
                meta_data = {
                    'id': new_message.id,
                    'user_message': new_message.user_message,
                    'output': new_message.output,
                    'message_type': new_message.message_type,
                    'create_time': new_message.create_time.isoformat(),
                    'usage': final_usage
                }
                yield f"data: {json.dumps({'meta': meta_data}, ensure_ascii=False)}\n\n"

                # Save generated images to database and yield metadata
                for img_url in generated_images:
                    img_msg = Message.objects.create(
                        friend=friend,
                        user_message=user_message_text,
                        input=dumped_input,
                        output=img_url,
                        input_tokens=0,
                        output_tokens=0,
                        total_tokens=0,
                        message_type='image'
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


