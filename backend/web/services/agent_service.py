import logging
from typing import Annotated, Sequence, Any
from dataclasses import dataclass, field

from django.db.models import Prefetch
from django.utils.timezone import localtime, now

from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START
from langgraph.graph.message import add_messages
from langchain_core.tools import tool
from langgraph.prebuilt import tools_condition

from web.models.friend import Friend, Message, MessageStatus
from web.utils.ai_models import CHAT_MODEL
from web.utils.vector_db import query_character_lore
from web.services.tts_service import VALID_AUDIO_TAGS
from web.utils.gemini_key import classify_gemini_error, GEMINI_TIMEOUT_SECONDS, GEMINI_MAX_RETRIES

logger = logging.getLogger('chat')


def _create_base_llm(api_key: str, *, thinking_level: str = "minimal") -> ChatGoogleGenerativeAI:
    # 每个请求使用当前聊天用户自己的 Gemini Key，因此不能再共用全局单例
    return ChatGoogleGenerativeAI(
        model=CHAT_MODEL,
        google_api_key=api_key,
        thinking_level=thinking_level,
        timeout=GEMINI_TIMEOUT_SECONDS,
        max_retries=GEMINI_MAX_RETRIES,  # 改为 2 次：LangChain 默认重试 6 次，额度用完时会长时间占用线程
    )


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
    except Exception:
        return "System Notification: Failed to get current time. Do NOT call this tool again. Please tell the user you cannot check the time right now."


@dataclass
class AgentState:
    messages: Annotated[Sequence[BaseMessage], add_messages] = field(default_factory=list)


class AgentService:
    def __init__(
        self,
        friend: Friend,
        user_message_text: str,
        api_key: str,
        voice_enabled: bool = False,
        photo_requested: bool = False,
        search_allowed: bool = False,
    ):
        self.friend = friend
        self.api_key = api_key  # 聊天用户自己的 Gemini Key
        # 📷：用户为这一条消息点了照片（单次有效，必须生成）
        self.photo_requested = photo_requested
        # 🌐：这个对话开着联网开关，模型需要时才会搜索（挂上工具不等于一定搜索）
        self.search_allowed = search_allowed
        self.search_failed = False  # 联网搜索不可用（免费 Key 不支持或额度用完）时改为不联网回答
        # 模型真的搜索了时，Google 要求在回复旁原样显示的"搜索建议"（HTML），按条款不能保存
        self.search_suggestions_html = ''
        self.character = friend.character
        self.character_detail = friend.character.detail
        self.user_message_text = user_message_text
        self.voice_enabled = voice_enabled
        self.pending_photo_scenes: list[str] = []  # 模型调用 generate_selfie 时记录场景，由 chat.py 主线程启动生图

    def get_initial_messages(self, prompt_text: str | None = None) -> list[BaseMessage]:
        if prompt_text is None:
            prompt_text = self.build_prompt()

        initial_messages: list[BaseMessage] = [SystemMessage(content=prompt_text)]

        # 只取最近 5 轮已完成的对话，排除正在生成的这一轮，也排除未完成/失败的照片
        done_replies = Prefetch('replies', queryset=Message.objects.filter(status=MessageStatus.DONE))
        message_raw = list(
            Message.objects.filter(friend=self.friend, reply_to__isnull=True, status=MessageStatus.DONE)
            .prefetch_related(done_replies)
            .order_by('-id')[:5]
        )
        message_raw.reverse()
        for msg in message_raw:
            initial_messages.append(HumanMessage(content=msg.user_message))
            ai_content = msg.output
            # pyrefly: ignore [missing-attribute]
            if any(r.message_type == 'image' for r in msg.replies.all()):
                ai_content += "\n[System Context: You shared a photo in this turn]"
            initial_messages.append(AIMessage(content=ai_content))

        initial_messages.append(HumanMessage(content=self.user_message_text))
        return initial_messages

    def build_prompt(self, search_failed: bool = False) -> str:
        parts = []

        # 1. 角色人设
        if self.character_detail.prompt:
            parts.append(self.character_detail.prompt.strip())

        # 2. 声音标签指引（仅在启用语音时注入，并严格限定在 Gemini 3.8 TTS 支持的白名单内）
        if self.voice_enabled:
            supported_tags_str = ", ".join(f"<{tag}>" for tag in sorted(VALID_AUDIO_TAGS))
            parts.append(
                "[Voice Sound Tags]\n"
                "Your reply is read aloud. You can insert a sound tag where you would naturally make that sound, "
                "e.g. \"You came back <laugh> I knew you would.\"\n"
                f"ALLOWED TAGS ONLY: {supported_tags_str}\n"
                "Rules:\n"
                "- Use only tags from the list, in angle brackets, written in English. Do NOT invent others (no <smile>, <blush>).\n"
                "- Use them sparingly, at most one or two per reply, only when they fit the emotion.\n"
                "- Older messages may contain square-bracket tags like [serious] or [laughs]; never write those."
            )

        # 3. 长期记忆（仅在有记忆内容时拼接）
        if self.friend.memory and self.friend.memory.strip():
            parts.append(
                "[Long-term Memory About the User]\n"
                "The following are facts about the user you are talking to, not facts about you or your character. "
                "Use them to personalize your responses; do not attribute them to yourself.\n"
                f"{self.friend.memory.strip()}"
            )

        # 4. 照片：只有用户为这一条消息点了 📷 才能发
        photo_rules = [
            "[Photo Sharing Rules]",
            "- '[System Context: You shared a photo in this turn]' in chat history is only an objective record of past events. NEVER mimic or repeat this text.",
        ]
        if self.photo_requested:
            photo_rules.append(
                "- The user tapped the photo button for this message. Call generate_selfie exactly once, choosing the scene "
                "from their message and the recent conversation, then reply naturally as if you are sending them the photo."
            )
        else:
            photo_rules.append(
                "- You cannot send a photo in this reply. If the user asks for one, say in character that you can't right "
                "now. Never claim that you sent a photo."
            )
        parts.append("\n".join(photo_rules))

        # 5. 联网：对话开着 🌐 开关时才挂 google_search，由模型判断是否需要搜索
        if self.search_allowed and not search_failed:
            parts.append(
                "[Web Search]\n"
                "You can use google_search. Use it only when the user asks about real-world facts you can't be sure of, "
                "such as news, weather, prices, scores or recent events. Don't search for casual chat or for things in "
                "your own story and world.\n"
                "IMPORTANT: Always stay in character and strictly follow any language, tone, and output format rules defined "
                "in your character instructions above—even if search results are in another language. "
                "Never switch languages or drop your required format just because search snippets are in a different language."
            )
        else:
            parts.append(
                "[Web Search]\n"
                "You cannot look anything up right now. If the user asks about news, weather, prices, scores or other "
                "real-time facts, don't guess or make them up; say in character that you can't check that right now."
            )

        return "\n\n".join(parts)

    def _record_search_suggestions(self, response):
        """模型真的搜索了时，Gemini 在 grounding_metadata 里返回搜索词和现成的"搜索建议"HTML。"""
        grounding = (getattr(response, 'response_metadata', None) or {}).get('grounding_metadata') or {}
        rendered = (grounding.get('search_entry_point') or {}).get('rendered_content') or ''
        if rendered:
            self.search_suggestions_html = rendered
            logger.info("🌐 [联网搜索] 模型搜索了: %s", grounding.get('web_search_queries'))

    def generate_selfie(self, scene_description: str) -> str:
        """Generate and send a photo or selfie of the character to the user.

        This tool is only available when the user tapped the photo button for this message. Call it exactly once.
        If the user's message doesn't describe a scene, pick one that fits the recent conversation and the character.

        Guidelines for the `scene_description` parameter:
        1. Must be written in detailed English.
        2. Do NOT describe the character's core facial/hair features or stable art style, as those are already pre-configured by the system.
        3. Focus entirely on describing the dynamic aspects of the scene: the character's pose, current actions, facial expression/emotion, specific clothing variant for the scene, and detailed background environment.
        4. Example: 'sitting cross-legged on a sandy beach, holding a seashell, smiling joyfully at the camera, ocean waves in the background, golden hour lighting'.
        """
        logger.info("📸 [照片生成] 角色 '%s' 准备生图, 场景: '%s'", self.character.name, scene_description)
        self.pending_photo_scenes.append(scene_description)
        return "[PHOTO_PENDING] Photo is being generated in the background and will be sent to the user shortly after your text reply."

    def query_my_lore(self, query: str) -> str:
        """Look up facts from your own story and world: your past, family, relationships, places, events, missions, quests, dungeons, the rules of your world, and your secrets. Call this tool whenever the user asks about any of these, instead of guessing."""
        try:
            if self.character.lore_status == 'success':
                lore_chunks = query_character_lore(self.character.id, query, top_k=3, api_key=self.api_key)
                if lore_chunks:
                    # 只给资料的话，模型可能按人设（如"懒得说"）拒答；紧挨着资料提醒它用这些回答
                    return ("Facts from your own story. Answer the user's question with them, in your own voice:\n"
                            + "\n".join(f"- {chunk}" for chunk in lore_chunks))
            return "No relevant background settings found. Do NOT call this tool again for the same query."
        except Exception:
            return "System Notification: Failed to query settings database. Do NOT call this tool again in this turn. Please tell the user you forgot or cannot recall."

    def compile_graph(self):
        tools = [get_current_time]

        if getattr(self.character, 'lore_status', None) == 'success':
            tools.append(tool(self.query_my_lore))
            logger.info("📚 [工具按需挂载] 角色 '%s' 已配置专属设定库，挂载 query_my_lore 工具", self.character.name)
        else:
            logger.debug("🚫 [工具按需过滤] 角色 '%s' 未配置设定库，不暴露 query_my_lore 工具", self.character.name)

        if self.photo_requested:
            tools.append(tool(self.generate_selfie))
            logger.info("📸 [工具挂载] 用户点了照片按钮，挂载并强制调用 generate_selfie")

        tools_by_name = {t.name: t for t in tools}

        def run_tools(state: AgentState):
            # 在当前线程里直接跑工具（不用 ToolNode 的线程池）：工具都很快，且 generate_selfie 要写数据库，
            # 复用当前请求的数据库连接更干净
            last = state.messages[-1]
            outputs = []
            for tc in getattr(last, 'tool_calls', None) or []:
                fn = tools_by_name.get(tc['name'])
                try:
                    content = fn.invoke(tc['args']) if fn else f"Unknown tool: {tc['name']}"
                except Exception as e:
                    logger.error("Tool '%s' failed: %s", tc['name'], e, exc_info=True)
                    content = f"System Notification: Tool '{tc['name']}' failed."
                outputs.append(ToolMessage(content=str(content), name=tc['name'], tool_call_id=tc['id']))
            return {"messages": outputs}

        bound_tools: list[Any] = list(tools)
        if self.search_allowed:
            bound_tools.append({"google_search": {}})
            logger.info("🌐 [工具挂载] 用户点了联网按钮，挂载 google_search")

        # 联网搜索时给少量思考预算，减少搜索结果把角色语种/回复格式拉偏的概率；纯聊天保持 minimal 最低延迟
        base_llm = _create_base_llm(
            self.api_key,
            thinking_level="low" if self.search_allowed else "minimal",
        )
        llm_with_tools = base_llm.bind_tools(
            bound_tools,
            tool_config={"include_server_side_tool_invocations": True},
        )
        # 用户点了 📷 时照片必须生成：第一轮强制调用 generate_selfie，之后照常回复文字。
        # 强制调用只能用于函数工具，所以这一轮不带 google_search
        llm_must_take_photo = base_llm.bind_tools(tools, tool_choice="generate_selfie") if self.photo_requested else None
        # Gemini 3+ 的免费版不提供联网搜索（Google 只返回笼统的 429），失败时改用不带搜索的模型回答
        llm_without_search = base_llm.bind_tools(tools) if self.search_allowed else None

        def call_model(state: AgentState):
            messages = list(state.messages)
            if self.search_failed:
                messages[0] = SystemMessage(content=self.build_prompt(search_failed=True))

            photo_taken = any(isinstance(m, ToolMessage) and m.name == "generate_selfie" for m in messages)
            if llm_must_take_photo and not photo_taken:
                llm = llm_must_take_photo
            elif self.search_failed:
                llm = llm_without_search
            else:
                llm = llm_with_tools

            try:
                response = llm.invoke(messages)
            except Exception as e:
                error = classify_gemini_error(e)
                search_unavailable = (
                    llm is llm_with_tools and self.search_allowed
                    and error and error.code in ('gemini_quota_exceeded', 'gemini_paid_required')
                )
                if not search_unavailable:
                    raise
                logger.warning("🌐 [联网搜索不可用] %s，改为不联网回答", error.code)
                self.search_failed = True
                messages[0] = SystemMessage(content=self.build_prompt(search_failed=True))
                response = llm_without_search.invoke(messages)
            if self.search_allowed and not self.search_failed:
                self._record_search_suggestions(response)
            return {"messages": [response]}

        workflow = StateGraph(AgentState)
        workflow.add_node("agent", call_model)
        workflow.add_node("tools", run_tools)
        workflow.add_edge(START, "agent")
        workflow.add_conditional_edges("agent", tools_condition)
        workflow.add_edge("tools", "agent")

        return workflow.compile()
