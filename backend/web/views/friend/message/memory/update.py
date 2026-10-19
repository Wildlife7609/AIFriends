import logging
from typing import Optional
from pydantic import BaseModel, Field
from django.db import close_old_connections
from google.genai import types
from web.models.friend import Message
from web.utils.gemini_key import gemini_client

logger = logging.getLogger('chat')

class MemoryUpdateSchema(BaseModel):
    user_facts: list[str] = Field(default_factory=list, description="Updated list of key facts about the user.")

def update_memory(friend, api_key: str):
    """Refresh the friend's long-term memory using the chatting user's Gemini key."""
    close_old_connections()
    try:
        # 1. 获取最近消息
        messages = Message.objects.filter(friend=friend, reply_to__isnull=True).order_by('-id')[:15]
        if not messages:
            return

        # 2. 格式化对话历史（列表收集，提高效率）
        lines = []
        for msg in reversed(messages):
            lines.append(f"User: {msg.user_message}")
            # 如果 AI 回复包含问句，截取最后 50 字符作为提问语境
            if msg.output and ('?' in msg.output or '？' in msg.output):
                ai_reply = msg.output.strip()
                if len(ai_reply) > 50:
                    ai_reply = "..." + ai_reply[-50:]
                lines.append(f"AI: {ai_reply}")

        conversation_text = "\n".join(lines)

        # 3. 构造 Prompt
        prompt = (
            f"You are an assistant responsible for updating the long-term memory of a character named {friend.character.name}.\n"
            f"Current Long-term Memory:\n{friend.memory or 'None'}\n\n"
            f"Recent user messages:\n{conversation_text}\n"
            "Based on the conversation, extract any updated or new facts about the user for the long-term memory.\n"
            "IMPORTANT: Retain all existing valid facts from Current Long-term Memory unless they are contradicted or updated by recent messages."
        )

        # 4. 调用 Gemini 进行结构化事实提取
        client = gemini_client(api_key)
        response = client.models.generate_content(
            model="gemini-3.6-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=MemoryUpdateSchema,
            )
        )

        # pyrefly: ignore [bad-assignment]
        res: Optional[MemoryUpdateSchema] = response.parsed
        if not res or not res.user_facts:
            return

        # 5. 更新记忆到数据库（Markdown 列表格式）
        friend.memory = "\n".join(f"- {fact}" for fact in res.user_facts)
        friend.save(update_fields=['memory'])

    except Exception as e:
        logger.error(f"Error updating memory for friend {getattr(friend, 'id', None)}: {e}", exc_info=True)
    finally:
        close_old_connections()
