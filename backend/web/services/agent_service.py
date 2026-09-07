import os
import uuid
import threading
import logging
from typing import Annotated, Sequence, Any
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
            thinking_level="minimal"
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


# ── 1. 生图意图触发规则常量 ──────────────────────────────────────────────
SELFIE_NEGATIVE_PATTERNS = frozenset([
    "怎么老", "为什么老", "别发", "不要发", "别再发", "不要再发",
    "又发", "还发", "老发", "总是发", "为什么发", "干嘛老发",
    "stop sending", "don't send", "why do you keep sending", "why are you sending"
])

SELFIE_STRONG_REQUESTS = frozenset([
    "自拍", "发照片", "发张照片", "发个照片", "来张照片", "发一张照片",
    "看照片", "看看照片", "看看你", "看你长", "你长什么样", "你的长相",
    "发个照", "来张照", "爆照", "发张图", "来张图", "发个图",
    "send me a photo", "send a photo", "send a selfie", "take a selfie",
    "show me a photo", "show me a picture", "your picture", "your photo",
    "picture of you", "photo of you"
])

SELFIE_PHOTO_WORDS = frozenset(["照", "自拍", "相片", "photo", "selfie", "picture", "portrait"])
SELFIE_ACTION_WORDS = frozenset(["发", "看", "给", "来张", "拍", "想看", "要", "send", "show", "give", "share", "see", "want"])

# ── 2. 联网搜索意图触发规则常量 ──────────────────────────────────────────
SEARCH_PERSONAL_NEGATIVES = frozenset([
    "你知道我", "你知道你", "你知道自己的", "你觉得我", "我今天", "我昨天",
    "do you know me", "what do you think of me"
])

SEARCH_DOMAIN_KEYWORDS = frozenset([
    # 体育与赛事
    "世界杯", "欧冠", "奥运", "nba", "英超", "西甲", "欧锦赛", "亚运", "比分", "谁赢了", "夺冠", "决赛", "半决赛",
    # 科技、财经与重大事件
    "发布会", "股价", "大盘", "汇率", "天气", "台风", "地震", "大选",
    # 娱乐与文化热点
    "热搜", "票房", "奥斯卡", "金球奖", "格莱美", "新番", "新电影", "新专辑", "演唱会",
    # 旅游与生活实用查询
    "怎么去", "门票", "附近美食", "好吃的", "营业时间", "攻略", "路线"
])

SEARCH_TIME_WORDS = frozenset(["最近", "今天", "昨天", "前天", "今年", "最新", "这几天", "刚刚", "recently", "today", "yesterday", "latest"])
SEARCH_EVENT_WORDS = frozenset(["你知道", "听说", "看了", "发生", "出事", "新闻", "大瓜", "八卦", "比赛", "消息", "did you hear", "do you know about"])
SEARCH_EXPLICIT_COMMANDS = frozenset(["查一下", "搜一下", "查查", "搜搜", "搜索", "search", "lookup"])


@dataclass
class AgentState:
    messages: Annotated[Sequence[BaseMessage], add_messages] = field(default_factory=list)


class AgentService:
    def __init__(self, friend: Friend, user_message_text: str, voice_enabled: bool = False):
        self.friend = friend
        self.character = friend.character
        self.character_detail = getattr(friend.character, 'detail', None)
        self.user_message_text = user_message_text
        self.voice_enabled = voice_enabled
        self.image_threads: list[threading.Thread] = []  # 后台图片生成线程
        self.parent_msg_ready = threading.Event()
        self.parent_message: Message | None = None

    @property
    def has_pending_images(self) -> bool:
        """本次对话是否触发了后台生图任务"""
        return len(self.image_threads) > 0

    def notify_parent_saved(self, parent_message: Message | None):
        """通知后台生图线程：主文本消息已存入数据库"""
        self.parent_message = parent_message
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
                ai_content += "\n[System Context: You shared a photo in this turn]"
            initial_messages.append(AIMessage(content=ai_content))

        # Add the new user message
        initial_messages.append(HumanMessage(content=self.user_message_text))
        return initial_messages

    def build_prompt(self) -> str:
        parts = []

        # 1. 角色人设 (Load prompt from CharacterDetail)
        if self.character_detail and self.character_detail.prompt:
            parts.append(self.character_detail.prompt.strip())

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

        # 4. 图像生成与历史规则
        parts.append(
            "[Photo Sharing Rules]\n"
            "- '[System Context: You shared a photo in this turn]' in chat history is only an objective record of past events. NEVER mimic or repeat this text.\n"
            "- NEVER send a photo or call the selfie tool unprompted. Only send a photo when the user explicitly requests one in the current turn."
        )

        return "\n\n".join(parts)

    def _async_generate_and_save_image(self, scene_desc: str):
        """后台线程方法：执行实际图片生成，并在主消息保存后存入数据库。"""
        try:
            client = _get_gemini_client()
            # Load the character's pre-configured stable image prompt
            stable_visual_prompt = self.character_detail.image_prompt.strip() if self.character_detail else ""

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
                logger.info("✅ [照片生成 ASYNC] 完成并保存至存储: %s", storage_name)

                # Save to database in the background thread to ensure it's not lost on SSE timeout
                close_old_connections()
                try:
                    # 使用 threading.Event 同步等待主消息保存，超时放宽至 30 秒（彻底避免流式输出耗时超过 5 秒导致关联丢失）
                    if not self.parent_msg_ready.wait(timeout=30.0):
                        logger.warning("⚠️ [照片生成 ASYNC DB] 等待主消息保存超时 (30s)")

                    img_msg = ChatHistoryService.save_image_message(
                        friend=self.friend,
                        parent_message=self.parent_message,
                        img_url=storage_name,
                        dumped_input=detailed_prompt
                    )
                    # pyrefly: ignore [missing-attribute]
                    logger.info("✅ [照片生成 ASYNC DB] 已成功保存到数据库, ID: %s, Storage: %s", img_msg.id, storage_name)
                except Exception as db_ex:
                    logger.error("❌ [照片生成 ASYNC DB] 保存到数据库失败: %s", db_ex, exc_info=True)
                finally:
                    close_old_connections()
            else:
                logger.warning("⚠️ [照片生成 ASYNC] API 未返回图片数据")

        except Exception as e:
            logger.error("❌ [照片生成 ASYNC] 生图失败: %s", e, exc_info=True)

    def _should_enable_selfie_tool(self) -> bool:
        """仅在用户本轮消息明确索要照片/自拍时，才给 LLM 挂载发图工具"""
        text = self.user_message_text.lower().strip()
        if any(p in text for p in SELFIE_NEGATIVE_PATTERNS):
            return False
        if any(r in text for r in SELFIE_STRONG_REQUESTS):
            return True
        return any(w in text for w in SELFIE_PHOTO_WORDS) and any(w in text for w in SELFIE_ACTION_WORDS)

    def _should_enable_search_tool(self) -> bool:
        """智能识别用户是否在询问/分享现实世界事件、时事新闻、比赛或查询类信息"""
        text = self.user_message_text.lower().strip()
        if any(p in text for p in SEARCH_PERSONAL_NEGATIVES):
            return False
        if any(k in text for k in SEARCH_DOMAIN_KEYWORDS):
            return True
        if any(t in text for t in SEARCH_TIME_WORDS) and any(e in text for e in SEARCH_EVENT_WORDS):
            return True
        return any(c in text for c in SEARCH_EXPLICIT_COMMANDS)

    def generate_selfie(self, scene_description: str) -> str:
        """Generate and send a visual photo, portrait, illustration, or selfie of the character to the user.
        
        CRITICAL CALLING RULES:
        1. ONLY call this tool if the user's CURRENT message EXPLICITLY and CLEARLY asks to see a photo, picture, or selfie (e.g., '给我发张照片', '发自拍', '看看你', 'show me a photo').
        2. NEVER call this tool spontaneously when the user did NOT ask for a photo (e.g. answering '你在干嘛', '你好', or general chatting).
        3. NEVER call this tool when the user is questioning, complaining, or asking WHY you sent photos (e.g., '怎么老发图片', '为什么发照片').
        4. NEVER call this tool repeatedly just because past messages had photos.
        5. When in doubt, DO NOT call this tool. Reply with text only.
        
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

    def query_my_lore(self, query: str) -> str:
        """Query the character's lore/background database for information about past history, childhood, family background, specific settings, or untold stories/secrets. Call this tool when the user asks about these topics."""
        try:
            if self.character.lore_status == 'success':
                lore_chunks = query_character_lore(self.character.id, query, top_k=3)
                if lore_chunks:
                    return "\n".join(f"- {chunk}" for chunk in lore_chunks)
            return "No relevant background settings found. Do NOT call this tool again for the same query."
        except Exception as e:
            return "System Notification: Failed to query settings database. Do NOT call this tool again in this turn. Please tell the user you forgot or cannot recall."

    def compile_graph(self):
        tools = [get_current_time]

        # 仅当角色真正配置了背景设定库且索引成功时，才挂载设定库检索工具
        if getattr(self.character, 'lore_status', None) == 'success':
            tools.append(tool(self.query_my_lore))
            logger.info("📚 [工具按需挂载] 角色 '%s' 已配置专属设定库，挂载 query_my_lore 工具", self.character.name)
        else:
            logger.debug("🚫 [工具按需过滤] 角色 '%s' 未配置设定库，不暴露 query_my_lore 工具", self.character.name)

        # 仅在用户本轮明确表达看照片意图时，才挂载发图工具
        if self._should_enable_selfie_tool():
            tools.append(tool(self.generate_selfie))
            logger.info("📸 [工具按需挂载] 用户本轮索要照片，已挂载 generate_selfie 工具")
        else:
            logger.info("🚫 [工具按需过滤] 本轮对话未检测到索要照片意图，不暴露 generate_selfie 工具")

        tool_node = ToolNode(tools)

        # 仅在检测到查询或实时事件意图时，才挂载 google_search
        bound_tools: list[Any] = list(tools)
        if self._should_enable_search_tool():
            bound_tools.append({"google_search": {}})
            logger.info("🌐 [工具按需挂载] 用户本轮涉及实时话题/查询，已挂载 google_search")
        else:
            logger.info("🚫 [工具按需过滤] 本轮对话无需联网，不挂载 google_search")

        # 复用全局 Base LLM 单例，仅针对当前请求工具进行 bind_tools（零重复实例化开销）
        base_llm = _get_base_llm()
        llm_with_tools = base_llm.bind_tools(
            bound_tools,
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
