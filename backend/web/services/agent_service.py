import os
import uuid
import time
import threading
import logging
from typing import Annotated, Sequence
from dataclasses import dataclass, field

from django.utils.timezone import localtime, now
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import close_old_connections

from google import genai
from google.genai import types as google_types

from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START
from langgraph.graph.message import add_messages
from langchain_core.tools import tool
from langgraph.prebuilt import ToolNode, tools_condition

from web.models.friend import Friend, Message
from web.services.chat_history_service import ChatHistoryService
from web.utils.vector_db import query_character_lore
from web.utils.tts import VALID_EMOTION_TAGS

logger = logging.getLogger('chat')


_gemini_client: genai.Client | None = None
_base_llm: ChatGoogleGenerativeAI | None = None


def _get_gemini_client() -> genai.Client:
    global _gemini_client
    if _gemini_client is None:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not configured in .env file.")
        _gemini_client = genai.Client(api_key=api_key)
    return _gemini_client


def _get_base_llm() -> ChatGoogleGenerativeAI:
    global _base_llm
    if _base_llm is None:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not configured in .env file.")
        _base_llm = ChatGoogleGenerativeAI(
            model="gemini-3.6-flash",
            google_api_key=api_key,
        )
    return _base_llm


@tool
def get_current_time() -> str:
    """Get the current local date, time, and day of the week.
    Call this tool when the user asks about the time, date, weekday, or what day it is today.
    """
    try:
        local_dt = localtime(now())
        weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        weekday_str = weekdays[local_dt.weekday()]
        return f"Current Date and Time: {local_dt.strftime('%Y-%m-%d %H:%M:%S')}, Day of the week: {weekday_str}."
    except Exception as e:
        return "System Notification: Failed to get current time. Do NOT call this tool again. Please tell the user you cannot check the time right now."


@dataclass
class AgentState:
    messages: Annotated[Sequence[BaseMessage], add_messages] = field(default_factory=list)


class AgentService:
    def __init__(self, friend: Friend, user_message_text: str, voice_enabled: bool = False):
        self.friend = friend
        self.character = friend.character
        self.user_message_text = user_message_text
        self.voice_enabled = voice_enabled
        self.image_threads: list[threading.Thread] = []  # 后台图片生成线程
        self.parent_msg_ready = threading.Event()
        self.parent_message: Message | None = None
        self.dumped_input: str = ''

    @property
    def has_pending_images(self) -> bool:
        """本次对话是否触发了后台生图任务"""
        return len(self.image_threads) > 0

    def notify_parent_saved(self, parent_message: Message | None, dumped_input: str = ''):
        """通知后台生图线程：主文本消息已存入数据库"""
        self.parent_message = parent_message
        self.dumped_input = dumped_input
        self.parent_msg_ready.set()

    def get_initial_messages(self, prompt_text: str | None = None) -> list[BaseMessage]:
        if prompt_text is None:
            prompt_text = self.build_prompt()

        initial_messages: list[BaseMessage] = []
        initial_messages.append(SystemMessage(content=prompt_text))
        
        # Load up to 5 latest main messages for context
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
        parts = []

        # 1. 角色人设 (Load prompt from CharacterDetail)
        character_detail = getattr(self.character, 'detail', None)
        if character_detail and character_detail.prompt:
            parts.append(character_detail.prompt.strip())

        # 2. 音频情绪标签指引（仅在启用语音时注入，并严格限定在 TTS 支持的白名单内）
        if self.voice_enabled:
            supported_tags_str = ", ".join(f"[{tag}]" for tag in sorted(VALID_EMOTION_TAGS))
            parts.append(
                "[Audio Emotion Tag Guidance]\n"
                "You can naturally insert appropriate audio emotion tags in your replied text based on current emotion.\n"
                f"ALLOWED TAGS ONLY: {supported_tags_str}\n"
                "Rules:\n"
                "- You MUST ONLY use tags from the allowed list above. Do NOT invent other tags (e.g., do NOT use [smiles], [chuckles], [blushes]).\n"
                "- Use them sparingly and only when appropriate to convey authentic emotion."
            )

        # 3. 长期记忆（仅在有记忆内容时拼接）
        if self.friend.memory and self.friend.memory.strip():
            parts.append(f"[Long-term Memory]\n{self.friend.memory.strip()}")

        return "\n\n".join(parts)

    def _async_generate_and_save_image(self, scene_desc: str):
        """后台线程方法：执行实际图片生成，并在主消息保存后存入数据库。"""
        try:
            client = _get_gemini_client()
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
                logger.info("✅ [照片生成 ASYNC] 完成: %s", db_image_url)

                # Save to database in the background thread to ensure it's not lost on SSE timeout
                close_old_connections()
                try:
                    # 使用 threading.Event 同步等待主消息保存，超时 5 秒（0ms 唤醒延迟）
                    if not self.parent_msg_ready.wait(timeout=5.0):
                        logger.warning("⚠️ [照片生成 ASYNC DB] 等待主消息保存超时")

                    img_msg = ChatHistoryService.save_image_message(
                        friend=self.friend,
                        # pyrefly: ignore [bad-argument-type]
                        parent_message=self.parent_message,
                        img_url=db_image_url,
                        dumped_input=self.dumped_input
                    )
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

    def compile_graph(self):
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

            # 启动后台线程，立即返回，不阻塞 LangGraph
            t = threading.Thread(
                target=self._async_generate_and_save_image,
                args=(scene_description,),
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
                    lore_chunks = query_character_lore(self.character.id, query, top_k=3)
                    if lore_chunks:
                        return "\n".join(f"- {chunk}" for chunk in lore_chunks)
                return "No relevant background settings found. Do NOT call this tool again for the same query."
            except Exception as e:
                return "System Notification: Failed to query settings database. Do NOT call this tool again in this turn. Please tell the user you forgot or cannot recall."

        tools = [get_current_time, generate_selfie, query_my_lore]
        tool_node = ToolNode(tools)

        # 复用全局 Base LLM 单例，仅针对当前请求工具进行 bind_tools（零重复实例化开销）
        base_llm = _get_base_llm()
        llm_with_tools = base_llm.bind_tools(
            tools + [{"google_search": {}}],
            tool_config={"include_server_side_tool_invocations": True}
        )

        def call_model(state: AgentState):
            response = llm_with_tools.invoke(state.messages)
            return {"messages": [response]}

        workflow = StateGraph(AgentState)
        workflow.add_node("agent", call_model)
        workflow.add_node("tools", tool_node)
        workflow.add_edge(START, "agent")
        workflow.add_conditional_edges("agent", tools_condition)
        workflow.add_edge("tools", "agent")

        return workflow.compile()
