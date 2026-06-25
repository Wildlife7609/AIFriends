import os
import json
import uuid
import urllib.parse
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
from web.views.friend.message.memory.update import update_memory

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

    def get_initial_messages(self, prompt_text: str) -> list[BaseMessage]:
        initial_messages: list[BaseMessage] = []
        initial_messages.append(SystemMessage(content=prompt_text))
        
        # Load up to 6 latest messages for context
        from web.models.friend import Message
        message_raw = list(Message.objects.filter(friend=self.friend).order_by('-id')[:6])
        message_raw.reverse()
        for msg in message_raw:
            initial_messages.append(HumanMessage(content=msg.user_message))
            initial_messages.append(AIMessage(content=msg.output))

        # Add the new user message
        initial_messages.append(HumanMessage(content=self.user_message_text))
        return initial_messages

    def build_prompt(self) -> str:
        # Load prompt from CharacterDetail (large text, separate table)
        character_detail = getattr(self.character, 'detail', None)
        prompt_text = character_detail.prompt if character_detail else ''
        
        # Retrieve relevant character lore from LanceDB if indexed successfully
        if self.character.lore_status == 'success':
            # Skip RAG query for short greetings/casual talk
            skip_rag = False
            clean_msg = self.user_message_text.lower().strip("?,.，。！？")
            if len(clean_msg) <= 4 or clean_msg in {"你好", "在吗", "早上好", "中午好", "下午好", "晚上好", "hi", "hello", "hey", "haha", "哈哈", "呵呵", "拜拜", "再见", "嗯", "哦", "拉倒", "好吧"}:
                skip_rag = True
            
            if not skip_rag:
                from web.utils.vector_db import query_character_lore
                lore_chunks = query_character_lore(self.character.id, self.user_message_text, top_k=3)
                if lore_chunks:
                    prompt_text += "\n【相关背景设定】\n"
                    for idx, chunk in enumerate(lore_chunks, 1):
                        prompt_text += f"{idx}. {chunk}\n"

        prompt_text += f'\n【长期记忆】\n{self.friend.memory or ""}\n'
        
        tool_instructions = (
            "\n\n[Tools]\n"
            "- `update_emotion(emotion)`: Call immediately if emotion changes (happy, shy, sad, love, angry, surprised, default).\n"
            "- `get_current_time()`: Call if user asks date/time.\n"
            "- `generate_selfie(scene_description)`: Call to show/send photos/selfies.\n"
            "- `save_key_memory(fact)`: Call immediately to save user personal facts (e.g. names, hobbies, schedule)."
        )
        
        chat_rules = (
            "\n\n[Chat Rules]\n"
            "- 保持像真实人类在社交软件上聊天一样自然、简短，避免冗长段落或连珠炮式的发言。\n"
            "- 每次回复建议字数在 30 ~ 80 字之间，最长严格控制在 120 字以内。\n"
            "- 优先以互动性的方式、反问或简短的情感回应来引导对话，不要单方向向用户输出大段背景设定或剧情。"
        )
        
        prompt_text += tool_instructions + chat_rules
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
            """Generate and send a visual photo/selfie of yourself to the user.
            Call this tool when the user asks to see a photo, selfie, picture, what you look like, or what you are doing.
            Describe the visual scene in detail for drawing (e.g. 'standing in front of Eiffel Tower, smiling, close-up shot').
            """
            print(f"\n📸 [照片生成] 角色 '{self.character.name}' 正在生成照片, 场景描述: '{scene_description}'\n")
            
            # 1. Nano Banana (Google Imagen-3)
            try:
                from google import genai
                from google.genai import types as google_types
                api_key = os.environ.get("GEMINI_API_KEY")
                if api_key:
                    client = genai.Client(api_key=api_key)
                    # Construct specific description prompt
                    gender_str = "female" if (self.character.gender or "female") == "female" else "male"
                    detailed_prompt = f"A photo of a 20-year-old {gender_str} named {self.character.name}. {scene_description}. Photorealistic, ultra-detailed, 8k resolution, natural lighting."
                    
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
                    if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
                        for part in response.candidates[0].content.parts:
                            if part.inline_data:
                                image_bytes = part.inline_data.data
                                break

                    if image_bytes:
                        unique_filename = f"{uuid.uuid4().hex}.jpg"
                        filepath = os.path.join(settings.MEDIA_ROOT, "selfies", unique_filename)
                        os.makedirs(os.path.dirname(filepath), exist_ok=True)
                        with open(filepath, 'wb') as f:
                            f.write(image_bytes)
                        
                        db_image_url = f"/media/selfies/{unique_filename}"
                        self.generated_images.append(db_image_url)
                        return db_image_url
            except Exception as e:
                print(f"Nano Banana image generation failed: {e}")
            
            # 2. Fallback channel: Pollinations.ai
            encoded_prompt = urllib.parse.quote(scene_description)
            image_url = f"https://image.pollinations.ai/p/{encoded_prompt}?width=512&height=512&nologo=true"
            self.generated_images.append(image_url)
            return image_url

        tools = [get_current_time, update_emotion, save_key_memory, generate_selfie]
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
