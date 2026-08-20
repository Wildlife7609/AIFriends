import os
import uuid
import threading
import logging
from typing import Annotated, Sequence
from dataclasses import dataclass, field
from django.utils.timezone import localtime, now
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

logger = logging.getLogger('chat')


from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START
from langgraph.graph.message import add_messages
from langchain_core.tools import tool
from langgraph.prebuilt import ToolNode

from web.models.friend import Friend

@dataclass
class AgentState:
    messages: Annotated[Sequence[BaseMessage], add_messages] = field(default_factory=list)


class AgentService:
    def __init__(self, friend: Friend, user_message_text: str):
        self.friend = friend
        self.character = friend.character
        self.user_message_text = user_message_text
        self.triggered_events = []
        self.generated_images = []
        self.generated_images_metadata = []
        self.image_threads: list[threading.Thread] = []  # 后台图片生成线程

    def get_initial_messages(self, prompt_text: str) -> list[BaseMessage]:
        initial_messages: list[BaseMessage] = []
        initial_messages.append(SystemMessage(content=prompt_text))
        
        # Load up to 6 latest main messages for context
        from web.models.friend import Message
        message_raw = list(
            Message.objects.filter(friend=self.friend, reply_to__isnull=True)
            .prefetch_related('replies')
            .order_by('-id')[:5]
        )
        message_raw.reverse()
        for msg in message_raw:
            initial_messages.append(HumanMessage(content=msg.user_message))
            ai_content = msg.output
            # pyrefly: ignore [missing-attribute]
            has_image_reply = any(r.message_type == 'image' for r in msg.replies.all())
            if has_image_reply:
                ai_content += "\n[Sent a photo]"
            initial_messages.append(AIMessage(content=ai_content))

        # Add the new user message
        initial_messages.append(HumanMessage(content=self.user_message_text))
        return initial_messages

    def build_prompt(self) -> str:
        # Load prompt from CharacterDetail (large text, separate table)
        character_detail = getattr(self.character, 'detail', None)
        prompt_text = character_detail.prompt if character_detail else ''
        
        # Audio tag guidance
        prompt_text += (
            "\n[Audio Emotion Tag Guidance]\n"
            "In the conversation, you can naturally insert appropriate audio emotion tags (such as [whispers], [laughs], [sighs], [screams], [cries], [groans], etc.) in your replied text based on the current tone and emotion. "
            "Note that these bracketed tags should only be used under appropriate emotions and should not be overused.\n"
        )

        prompt_text += f'\n[Long-term Memory]\n{self.friend.memory or ""}\n'

        tool_instructions = (
            "\n\n[CRITICAL TOOL CALLING RULES]\n"
            "As the AI character, you must immediately call the appropriate tool using the native tool call API when any of the following conditions are met. Do not simulate tool execution or delay the call in plain text:\n"
            "1. **`get_current_time()`**:\n"
            "   - **Trigger condition**: When the user asks about time, date, day of the week, or concepts involving current precise time (e.g., 'what time is it', 'what day is today', 'today's date'), you MUST call this tool. Do not fabricate the time.\n"
            "2. **`generate_selfie(scene_description)`**:\n"
            "   - **Trigger condition**: When the user's message contains words like 'photo', 'picture', 'selfie', 'show me', or requests an image (regardless of who the requested image is of, including yourself, other characters, or scenes), you MUST call this tool immediately.\n"
            "   - **Specification**: The `scene_description` parameter must be written as a detailed English description of the selfie/image that matches the current storyline and request (e.g., 'sitting at my desk, holding a cup of hot cocoa, smiling warmly at the camera').\n"
            "3. **`query_my_lore(query)`**:\n"
            "   - **Trigger condition**: When the user asks about your past, childhood history, family background, specific setting details, or personal secrets not mentioned in the prompt, you MUST call this tool immediately to query the settings database for correct background context.\n\n"
            "[OUTPUT FORMAT RESTRICTIONS]\n"
            "- All tool calls must be triggered ONLY using the platform's native tool call mechanism.\n"
            "- Do not output JSON-formatted strings or mock tool calls directly in the text response (e.g., do not write `{\"action\": ...}` or `[TOOL_CALL]`).\n"
        )
        prompt_text += tool_instructions
        return prompt_text

    def compile_graph(self):
        # Define tools within the service context to easily access instance arrays
        @tool
        def get_current_time() -> str:
            """Get the current local date, time, and day of the week.
            Call this tool when the user asks about the time, date, weekday, or what day it is today.
            """
            try:
                from django.utils.timezone import localtime, now
                local_dt = localtime(now())
                weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
                weekday_str = weekdays[local_dt.weekday()]
                return f"Current Date and Time: {local_dt.strftime('%Y-%m-%d %H:%M:%S')}, Day of the week: {weekday_str}."
            except Exception as e:
                return "System Notification: Failed to get current time. Do NOT call this tool again. Please tell the user you cannot check the time right now."



        @tool
        def generate_selfie(scene_description: str) -> str:
            """Generate and send a visual photo, portrait, illustration, or selfie of the character to the user.
            Call this tool when the user asks to see ANY photo, selfie, image, or picture.
            
            Guidelines for the `scene_description` parameter:
            1. Must be written in detailed English.
            2. Do NOT describe the character's core facial/hair features or stable art style, as those are already pre-configured by the system.
            3. Focus entirely on describing the dynamic aspects of the scene: the character's pose, current actions, facial expression/emotion, specific clothing variant for the scene, and detailed background environment.
            4. Example: 'sitting cross-legged on a sandy beach, holding a seashell, smiling joyfully at the camera, ocean waves in the background, golden hour lighting'.
            """
            logger.info("📸 [照片生成 ASYNC] 角色 '%s' 开始后台生图, 场景: '%s'", self.character.name, scene_description)

            def _generate_in_background(char_name, char_gender, scene_desc):
                """后台线程：执行实际图片生成，完成后写入 self.generated_images。"""
                try:
                    from google import genai
                    from google.genai import types as google_types
                    api_key = os.environ.get("GEMINI_API_KEY")
                    if not api_key:
                        logger.warning("[照片生成 ASYNC] 缺少 GEMINI_API_KEY，跳过")
                        return

                    client = genai.Client(api_key=api_key)
                    # Load the character's pre-configured stable image prompt
                    character_detail = getattr(self.character, 'detail', None)
                    stable_visual_prompt = character_detail.image_prompt.strip() if character_detail else ""

                    if stable_visual_prompt:
                        detailed_prompt = f"{stable_visual_prompt}, {scene_desc}."
                    else:
                        detailed_prompt = f"{scene_desc}, high quality, detailed."

                    response = client.models.generate_content(
                        model='gemini-3.1-flash-lite-image',
                        contents=detailed_prompt,
                        config=google_types.GenerateContentConfig(
                            response_modalities=["IMAGE"],
                            image_config=google_types.ImageConfig(
                                aspect_ratio="3:4"
                            )
                        )
                    )

                    image_bytes = None
                    if (response.candidates
                            and response.candidates[0].content
                            and response.candidates[0].content.parts):
                        for part in response.candidates[0].content.parts:
                            if part.inline_data and part.inline_data.data:
                                image_bytes = part.inline_data.data
                                break

                    if image_bytes:
                        unique_filename = f"{uuid.uuid4().hex}.jpg"
                        storage_name = f"selfies/{unique_filename}"
                        default_storage.save(storage_name, ContentFile(image_bytes))
                        db_image_url = default_storage.url(storage_name)
                        self.generated_images.append(db_image_url)  # list.append 是线程安全的
                        logger.info("✅ [照片生成 ASYNC] 完成: %s", db_image_url)

                        # Save to database in the background thread to ensure it's not lost on SSE timeout
                        import time
                        from django.db import close_old_connections
                        close_old_connections()
                        try:
                            # Wait up to 5 seconds for the parent text message to be saved by the main thread
                            parent_msg = None
                            for _ in range(50):
                                parent_msg = getattr(self, 'parent_message', None)
                                if parent_msg:
                                    break
                                time.sleep(0.1)

                            from web.services.chat_history_service import ChatHistoryService
                            img_msg = ChatHistoryService.save_image_message(
                                friend=self.friend,
                                # pyrefly: ignore [bad-argument-type]
                                parent_message=parent_msg,
                                img_url=db_image_url,
                                dumped_input=getattr(self, 'dumped_input', '')
                            )
                            self.generated_images_metadata.append({
                                'url': db_image_url,
                                'img_msg': img_msg
                            })
                            # pyrefly: ignore [missing-attribute]
                            logger.info("✅ [照片生成 ASYNC DB] 已成功保存到数据库, ID: %s, URL: %s", img_msg.id, db_image_url)
                        except Exception as db_ex:
                            logger.error("❌ [照片生成 ASYNC DB] 保存到数据库失败: %s", db_ex, exc_info=True)
                        finally:
                            close_old_connections()
                    else:
                        logger.warning("⚠️ [照片生成 ASYNC] API 未返回图片数据")

                except Exception as e:
                    logger.error("❌ [照片生成 ASYNC] 生图失败: %s", e, exc_info=True)

            # 启动后台线程，立即返回，不阻塞 LangGraph
            t = threading.Thread(
                target=_generate_in_background,
                args=(self.character.name, self.character.gender, scene_description),
                daemon=True
            )
            self.image_threads.append(t)
            t.start()

            # 立即告诉 LLM 图片正在生成，让 LLM 用这个信息继续回复文字
            return "[PHOTO_PENDING] Photo is being generated in the background and will be sent to the user shortly after your text reply."

        @tool
        def query_my_lore(query: str) -> str:
            """Query the character's lore/background database for information about past history, childhood, family background, specific settings, or untold stories/secrets. Call this tool when the user asks about these topics."""
            try:
                if self.character.lore_status == 'success':
                    from web.utils.vector_db import query_character_lore
                    lore_chunks = query_character_lore(self.character.id, query, top_k=3)
                    if lore_chunks:
                        return "\n".join(f"- {chunk}" for chunk in lore_chunks)
                return "No relevant background settings found. Do NOT call this tool again for the same query."
            except Exception as e:
                return "System Notification: Failed to query settings database. Do NOT call this tool again in this turn. Please tell the user you forgot or cannot recall."

        tools = [get_current_time, generate_selfie, query_my_lore]
        tool_node = ToolNode(tools)

        workflow = StateGraph(AgentState)

        # Node: Call LLM
        def call_model(state: AgentState):
            messages = state.messages
            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                raise ValueError("GEMINI_API_KEY is not configured in .env file.")

            llm = ChatGoogleGenerativeAI(
                model="gemini-3.7-flash",
                google_api_key=api_key,
                thinking_level="low",
            )

            llm_with_tools = llm.bind_tools(tools + [{"google_search": {}}],
                                            tool_config={"include_server_side_tool_invocations": True}
                                            )

            response = llm_with_tools.invoke(messages)
            return {"messages": [response]}

        from langgraph.prebuilt import tools_condition

        workflow.add_node("agent", call_model)
        workflow.add_node("tools", tool_node)
        workflow.add_edge(START, "agent")
        workflow.add_conditional_edges("agent", tools_condition)
        workflow.add_edge("tools", "agent")

        return workflow.compile()
