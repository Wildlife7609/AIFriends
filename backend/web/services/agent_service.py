import uuid
import threading
import logging
from typing import Annotated, Sequence, Any
from dataclasses import dataclass, field

from django.utils.timezone import localtime, now
from django.core.cache import caches
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import close_old_connections

from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START
from langgraph.graph.message import add_messages
from langchain_core.tools import tool
from langgraph.prebuilt import ToolNode, tools_condition

from web.models.friend import Friend, Message
from web.services.chat_history_service import ChatHistoryService
from web.utils.vector_db import query_character_lore
from web.utils.tts import VALID_AUDIO_TAGS
from web.utils.gemini_key import gemini_client, classify_gemini_error, GEMINI_TIMEOUT_SECONDS, GEMINI_MAX_RETRIES
from web.utils.image_models import image_request

logger = logging.getLogger('chat')


def image_failure_cache_key(parent_message_id) -> str:
    """后台生图失败原因在共享缓存中的键，CheckImageView 用同一个键读取。"""
    return f"image_failed:{parent_message_id}"


def _create_base_llm(api_key: str) -> ChatGoogleGenerativeAI:
    # 每个请求使用当前聊天用户自己的 Gemini Key，因此不能再共用全局单例
    return ChatGoogleGenerativeAI(
        model="gemini-3.6-flash",
        google_api_key=api_key,
        thinking_level="minimal",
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
    except Exception as e:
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
        self.character_detail = getattr(friend.character, 'detail', None)
        self.user_message_text = user_message_text
        self.voice_enabled = voice_enabled
        self.image_threads: list[threading.Thread] = []  # 后台图片生成线程
        # 生图失败的原因 {'code', 'msg'}。文字回复结束前就失败了（如免费 Key）的话，直接随回复告诉前端，不用再轮询
        self.image_failure: dict | None = None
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

    def build_prompt(self, search_failed: bool = False) -> str:
        parts = []

        # 1. 角色人设 (Load prompt from CharacterDetail)
        if self.character_detail and self.character_detail.prompt:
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
                "your own story and world. Answer in character."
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

    def _async_generate_and_save_image(self, scene_desc: str):
        """后台线程方法：执行实际图片生成，并在主消息保存后存入数据库。"""
        try:
            client = gemini_client(self.api_key)
            # Load the character's pre-configured stable image prompt
            stable_visual_prompt = self.character_detail.image_prompt.strip() if self.character_detail else ""

            if stable_visual_prompt:
                detailed_prompt = f"{stable_visual_prompt}, {scene_desc}."
            else:
                detailed_prompt = f"{scene_desc}, high quality, detailed."

            model, config = image_request()
            response = client.models.generate_content(model=model, contents=detailed_prompt, config=config)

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
                self._record_image_failure(
                    'image_not_generated',
                    "I couldn't take that photo this time. Try describing a different scene.",
                )

        except Exception as e:
            logger.error("❌ [照片生成 ASYNC] 生图失败: %s", e, exc_info=True)
            key_error = classify_gemini_error(e)
            if key_error:
                self._record_image_failure(key_error.code, key_error.msg)
            else:
                self._record_image_failure('image_failed', "Something went wrong while taking the photo. Please try again.")

    def _record_image_failure(self, code: str, msg: str):
        """记录生图失败的原因，前端轮询 check_image 时据此停止等待并显示原因。"""
        self.image_failure = {'code': code, 'msg': msg}
        # 失败原因按主消息 ID 记录，需要等主消息存入数据库
        if not self.parent_msg_ready.wait(timeout=30.0) or not self.parent_message:
            logger.warning("⚠️ [照片生成 ASYNC] 主消息未保存，无法记录失败原因")
            return
        # 轮询请求可能落在另一个 gunicorn 进程，所以存在共享的文件缓存里
        caches['shared'].set(image_failure_cache_key(self.parent_message.id), {'code': code, 'msg': msg})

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
        """Look up facts from your own story and world: your past, family, relationships, places, events, missions, quests, dungeons, the rules of your world, and your secrets. Call this tool whenever the user asks about any of these, instead of guessing."""
        try:
            if self.character.lore_status == 'success':
                lore_chunks = query_character_lore(self.character.id, query, top_k=3, api_key=self.api_key)
                if lore_chunks:
                    # 只给资料的话，模型可能按人设（如"懒得说"）拒答；紧挨着资料提醒它用这些回答
                    return ("Facts from your own story. Answer the user's question with them, in your own voice:\n"
                            + "\n".join(f"- {chunk}" for chunk in lore_chunks))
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

        # 只有用户为这一条消息点了 📷 才挂载发图工具
        if self.photo_requested:
            tools.append(tool(self.generate_selfie))
            logger.info("📸 [工具挂载] 用户点了照片按钮，挂载并强制调用 generate_selfie")

        tool_node = ToolNode(tools)

        # 只有用户为这一条消息点了 🌐 才挂载 google_search
        bound_tools: list[Any] = list(tools)
        if self.search_allowed:
            bound_tools.append({"google_search": {}})
            logger.info("🌐 [工具挂载] 用户点了联网按钮，挂载 google_search")

        base_llm = _create_base_llm(self.api_key)
        llm_with_tools = base_llm.bind_tools(
            bound_tools,
            tool_config={"include_server_side_tool_invocations": True}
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
        workflow.add_node("tools", tool_node)
        workflow.add_edge(START, "agent")
        workflow.add_conditional_edges("agent", tools_condition)
        workflow.add_edge("tools", "agent")

        return workflow.compile()
