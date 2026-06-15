import os
import json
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
from langchain_openai import ChatOpenAI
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
            prompt_text += f'\n【长期记忆】\n{friend.memory or ""}\n'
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

            # 5. Define LangGraph Workflow
            workflow = StateGraph(AgentState)

            # Node: Call LLM
            def call_model(state: AgentState):
                messages = state.messages
                
                # Default to Gemini
                api_key = os.environ.get("GEMINI_API_KEY")
                if not api_key:
                    raise ValueError("GEMINI_API_KEY is not configured in .env file.")

                llm = ChatOpenAI(
                    model="gemini-3.5-flash",
                    api_key=api_key,
                    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                    streaming=True,
                    model_kwargs={
                        "stream_options": {
                            "include_usage": True,
                        }
                    }
                )
                
                # Attempt to bind Google Search tool, fallback if API doesn't support it
                try:
                    llm_with_search = llm.bind(tools=[{"google_search": {}}])
                    response = llm_with_search.invoke(messages)
                except Exception:
                    response = llm.invoke(messages)

                return {"messages": [response]}

            # Build graph nodes and transitions
            workflow.add_node("agent", call_model)
            workflow.add_edge(START, "agent")
            workflow.add_edge("agent", END)

            # Compile the graph
            app = workflow.compile()

            inputs = {"messages": initial_messages}

            def event_stream():
                final_usage = {}
                ai_response_text = ""
                for msg, metadata in app.stream(inputs, stream_mode="messages"):
                    if isinstance(msg, BaseMessageChunk):
                        if msg.content:
                            content_str = str(msg.content)
                            ai_response_text += content_str
                            yield f"data: {json.dumps({'content': content_str}, ensure_ascii=False)}\n\n"
                        if hasattr(msg, 'usage_metadata') and msg.usage_metadata:
                            final_usage = msg.usage_metadata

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
                    total_tokens=total_tokens
                )

                # Update Friend last chat timestamp
                friend.last_chat_time = now()
                friend.save()

                # Increment Character chat count
                character.chat_count += 1
                character.save()

                # Update memory
                update_memory(friend)

                # Yield final message metadata
                meta_data = {
                    'id': new_message.id,
                    'user_message': new_message.user_message,
                    'output': new_message.output,
                    'create_time': new_message.create_time.isoformat(),
                    'usage': final_usage
                }
                yield f"data: {json.dumps({'meta': meta_data}, ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"
                print(final_usage)

            response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
            response['Cache-Control'] = 'no-cache'
            return response

        except Exception as e:
            return Response({
                'result': False,
                'msg': f"AI Chat Error: {str(e)}"
            })


