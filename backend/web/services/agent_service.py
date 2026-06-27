import os
import uuid
import threading
from typing import Annotated, Sequence, Optional
from dataclasses import dataclass, field
from django.utils.timezone import localtime, now
from django.conf import settings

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
    def __init__(self, friend: Friend, user_message_text: str, search_enabled: bool = False):
        self.friend = friend
        self.character = friend.character
        self.user_message_text = user_message_text
        self.search_enabled = search_enabled
        self.triggered_events = []
        self.generated_images = []
        self.image_threads: list[threading.Thread] = []  # 后台图片生成线程

    def get_initial_messages(self, prompt_text: str) -> list[BaseMessage]:
        initial_messages: list[BaseMessage] = []
        initial_messages.append(SystemMessage(content=prompt_text))
        
        # Load up to 6 latest main messages for context
        from web.models.friend import Message
        message_raw = list(
            Message.objects.filter(friend=self.friend, reply_to__isnull=True)
            .prefetch_related('replies')
            .order_by('-id')[:6]
        )
        message_raw.reverse()
        for msg in message_raw:
            initial_messages.append(HumanMessage(content=msg.user_message))
            ai_content = msg.output
            # pyrefly: ignore [missing-attribute]
            has_image_reply = any(r.message_type == 'image' for r in msg.replies.all())
            if has_image_reply:
                ai_content += "\n[已发送一张图片]"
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
            "\n【音频情绪标签引导】\n"
            "在对话中，你可以根据当下的语气和情感，在回复的文本里自然地插入适当的音频情绪标签（如 [whispers], [laughs], [sighs], [screams], [cries], [groans] 等）。"
            "请注意，这些中括号标签只在合适的情绪下才使用，且不应过度使用。\n"
        )

        prompt_text += f'\n【长期记忆】\n{self.friend.memory or ""}\n'
        
        tool_instructions = (
            "\n\n【工具调用关键准则 (CRITICAL TOOL CALLING RULES)】\n"
            "作为 AI 角色，你必须在满足以下任一条件时**立即**通过工具调用 API 调用相应的工具，禁止在纯文本回复中进行模拟或推迟调用：\n"
            "1. **`update_emotion(emotion)`**:\n"
            "   - **触发条件**：当你的情绪因用户的话语或对话情境发生变化时，**必须立即且在回答该句之前**调用此工具。\n"
            "   - **可选值**：'default' (恢复平静), 'happy' (高兴), 'shy' (害羞/傲娇), 'sad' (难过), 'angry' (生气), 'surprised' (吃惊), 'love' (爱慕/心动)。\n"
            "   - **示例**：用户调戏你导致你害羞，你必须在同一轮生成中调用 `update_emotion('shy')`；如果接下来你情绪恢复，再调用 `update_emotion('default')`。\n"
            "2. **`get_current_time()`**:\n"
            "   - **触发条件**：当用户询问时间、日期、星期几，或者使用“今天几号”、“现在几点”、“今天星期几”等涉及当前精确时间的概念时，你**必须**调用此工具获取最新日期时间。绝对不允许凭空编造时间。\n"
            "3. **`generate_selfie(scene_description)`**:\n"
            "   - **触发条件**：用户消息中明确包含“图片”、“照片”、“给我看”、“发张”等词汇时，**无论请求的是谁的图片**（包括你自己的照片、其他角色、场景或状况），你**必须立即**调用此工具。\n"
            "   - **规范**：参数 `scene_description` 必须使用英文写出一段详细的、符合当前剧情和请求场景的自拍或画面描述（例如：'sitting at my desk, holding a cup of hot cocoa, smiling warmly at the camera'）。\n"
            "4. **`save_key_memory(fact)`**:\n"
            "   - **触发条件**：当用户向你透露他们自己个人的关键事实时（例如：用户的姓名、生日、职业、兴趣爱好、亲友关系、日程计划等），你**必须立即**调用此工具存入你的记忆中。绝对禁止存储关于你自己的信息或普通废话。\n"
            "5. **`query_my_lore(query)`**:\n"
            "   - **触发条件**：当用户询问有关你的过去身世、童年经历、家庭背景、特定的设定背景，或未提及的个人秘密时，你**必须立即**调用此工具从设定库中进行语义检索以保证回答符合你的角色设定。\n"
            "6. **`update_vocal_traits(scene, style, pace, accent, breathiness, emotional_arc, vocal_texture)`**:\n"
            "   - **触发条件**：当用户明确要求你改变说话方式、语速、口音、语气或所处环境（如“说话慢一点”、“用温柔的语气”、“学英国口音”、“小声嘀咕”），或者所处的语境或环境发生剧烈改变（如“我们进嘈杂的咖啡馆了”、“爸妈睡了我们要小声说话”）时，你**必须立即**调用此工具。日常闲聊无需调用。\n"
            "   - **规范**：仅需提供发生改变的参数，未改变的参数设为 null (None)。所有参数（如 scene, style, emotional_arc 等）均使用英文描述（例如 style='whispery/soft', pace='slow'）。\n\n"
            "【输出格式严格限制】\n"
            "- 所有的工具调用都必须且只能使用平台的**原生工具调用机制 (Native Tool Call)** 触发。\n"
            "- 严禁在普通的回复文本里直接手写输出类似于 JSON 格式的字符串（例如：`{\"action\": ...}` 或 `[TOOL_CALL]`）。\n"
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
            print(f"\n🔥 [情绪改变] 角色 '{self.character.name}' 的情绪改变为: '{emotion}'\n")
            self.triggered_events.append({'type': 'emotion', 'value': emotion})
            return f"Emotion successfully updated to {emotion}."

        @tool
        def save_key_memory(fact: str) -> str:
            """Extract and save critical personal information about the user.
            Call this tool immediately when the user shares personal details like their name, relationship status, birthday, likes/dislikes, or schedule/plans.
            Do NOT call this tool for general chat topics, opinions, or AI's own details.
            """
            print(f"\n🧠 [记忆写入] 用户为角色 '{self.character.name}' 提供的新个人信息: '{fact}'\n")
            from web.views.friend.message.memory.update import add_friend_memory
            success = add_friend_memory(self.friend.id, fact)
            if success:
                return f"Successfully saved to memory: '{fact}'."
            return "Failed to save memory."

        @tool
        def generate_selfie(scene_description: str) -> str:
            """Generate and send a visual photo/selfie to the user.
            Call this tool when the user asks to see ANY photo or picture — 
            including photos of yourself, other characters, scenes, or situations.
            Triggers: 'show me a photo', 'give me a picture', 'what does X look like', 
            'send me an image', or any request containing '图片'/'照片'/'给我看'.
            Describe the requested visual scene in detail in English.
            """
            print(f"\n📸 [照片生成 ASYNC] 角色 '{self.character.name}' 开始后台生图, 场景: '{scene_description}'\n")

            def _generate_in_background(char_name, char_gender, scene_desc):
                """后台线程：执行实际图片生成，完成后写入 self.generated_images。"""
                try:
                    from google import genai
                    from google.genai import types as google_types
                    api_key = os.environ.get("GEMINI_API_KEY")
                    if not api_key:
                        print("[照片生成 ASYNC] 缺少 GEMINI_API_KEY，跳过")
                        return

                    client = genai.Client(api_key=api_key)
                    gender_str = "female" if (char_gender or "female") == "female" else "male"
                    detailed_prompt = (
                        f"A photo of a 20-year-old {gender_str} named {char_name}. "
                        f"{scene_desc}. Photorealistic, ultra-detailed, 8k resolution, natural lighting."
                    )

                    response = client.models.generate_content(
                        model='gemini-3.1-flash-image-preview',
                        contents=detailed_prompt,
                        config=google_types.GenerateContentConfig(
                            response_modalities=["IMAGE"],
                            image_config=google_types.ImageConfig(
                                aspect_ratio="1:1"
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
                        filepath = os.path.join(settings.MEDIA_ROOT, "selfies", unique_filename)
                        os.makedirs(os.path.dirname(filepath), exist_ok=True)
                        with open(filepath, 'wb') as f:
                            f.write(image_bytes)
                        db_image_url = f"/media/selfies/{unique_filename}"
                        self.generated_images.append(db_image_url)  # list.append 是线程安全的
                        print(f"\n✅ [照片生成 ASYNC] 完成: {db_image_url}\n")
                    else:
                        print("\n⚠️ [照片生成 ASYNC] API 未返回图片数据\n")

                except Exception as e:
                    print(f"\n❌ [照片生成 ASYNC] 生图失败: {e}\n")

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
            """当用户主动询问关于你的过去身世、童年历史、家庭背景、特定的设定背景，或未提及的个人故事与秘密时，调用此工具检索设定库获取相关背景信息。"""
            if self.character.lore_status == 'success':
                from web.utils.vector_db import query_character_lore
                lore_chunks = query_character_lore(self.character.id, query, top_k=3)
                if lore_chunks:
                    return "\n".join(f"- {chunk}" for chunk in lore_chunks)
            return "没有找到相关的背景设定。"

        @tool
        def update_vocal_traits(
            scene: Optional[str] = None,
            style: Optional[str] = None,
            pace: Optional[str] = None,
            accent: Optional[str] = None,
            breathiness: Optional[str] = None,
            emotional_arc: Optional[str] = None,
            vocal_texture: Optional[str] = None
        ) -> str:
            """当用户明确要求你改变说话方式、口音、语速、音量或所处环境（例如说快点/慢点、温柔点、小声点、进入嘈杂咖啡馆）时，调用此工具更新你的语音输出特性。
            仅传入需要改变的参数即可，未改变的参数请保留 None。所有参数均使用英文描述（如 style='whispery', pace='slow'）。
            """
            old_config = self.friend.tts_config or {}
            new_config = {
                "scene": scene if scene is not None else old_config.get("scene", ""),
                "style": style if style is not None else old_config.get("style", ""),
                "pace": pace if pace is not None else old_config.get("pace", ""),
                "accent": accent if accent is not None else old_config.get("accent", ""),
                "breathiness": breathiness if breathiness is not None else old_config.get("breathiness", ""),
                "emotional_arc": emotional_arc if emotional_arc is not None else old_config.get("emotional_arc", ""),
                "vocal_texture": vocal_texture if vocal_texture is not None else old_config.get("vocal_texture", ""),
            }
            self.friend.tts_config = new_config
            self.friend.save()
            print(f"\n🎙️ [语音设定更新] 角色 '{self.character.name}' 的语音设定已更新: {new_config}\n")
            return "Vocal traits successfully updated."

        tools = [get_current_time, update_emotion, save_key_memory, generate_selfie, query_my_lore, update_vocal_traits]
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

            if self.search_enabled:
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

        from langgraph.prebuilt import tools_condition

        workflow.add_node("agent", call_model)
        workflow.add_node("tools", tool_node)
        workflow.add_edge(START, "agent")
        workflow.add_conditional_edges("agent", tools_condition)
        workflow.add_edge("tools", "agent")

        return workflow.compile()
