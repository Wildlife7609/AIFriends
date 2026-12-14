"""
长期记忆：每聊 10 轮，根据最近的对话更新"关于用户的事实"（Friend.memory）。
在后台任务里执行（web/tasks.py 的 update_friend_memory），用聊天用户自己的 Gemini Key。
"""
import logging
from typing import Optional

from google.genai import types
from pydantic import BaseModel, Field

from web.models.friend import Friend, Message
from web.utils.ai_models import MEMORY_MODEL
from web.utils.gemini_key import GeminiKeyError, gemini_client, get_user_gemini_key

logger = logging.getLogger('chat')


class MemoryUpdateSchema(BaseModel):
    user_facts: list[str] = Field(default_factory=list, description="Updated list of key facts about the user.")


def update_memory_for_friend(friend_id: int) -> None:
    """后台任务的入口：找到这段对话和聊天用户的 Key，再更新记忆。对话已删除或用户删掉了 Key 时跳过。"""
    friend = Friend.objects.select_related('character', 'me__user').filter(id=friend_id).first()
    if friend is None:
        return
    try:
        api_key = get_user_gemini_key(friend.me.user)
    except GeminiKeyError as e:
        logger.info("Memory update skipped for friend %s: %s", friend_id, e.code)
        return
    update_memory(friend, api_key)


def update_memory(friend: Friend, api_key: str) -> None:
    """根据最近 15 轮对话更新长期记忆。Gemini 出错时抛出异常（后台任务会记录为失败）。"""
    messages = Message.objects.filter(friend=friend, reply_to__isnull=True).order_by('-id')[:15]
    if not messages:
        return

    # 只给用户说的话；AI 的回复里有提问时，带上最后 50 个字作为语境
    lines = []
    for msg in reversed(messages):
        lines.append(f"User: {msg.user_message}")
        if msg.output and ('?' in msg.output or '？' in msg.output):
            ai_reply = msg.output.strip()
            if len(ai_reply) > 50:
                ai_reply = "..." + ai_reply[-50:]
            lines.append(f"AI: {ai_reply}")
    conversation_text = "\n".join(lines)

    prompt = (
        f"You are an assistant responsible for updating the long-term memory of a character named {friend.character.name}.\n"
        f"Current Long-term Memory:\n{friend.memory or 'None'}\n\n"
        f"Recent user messages:\n{conversation_text}\n"
        "Based on the conversation, extract any updated or new facts about the user for the long-term memory.\n"
        "IMPORTANT: Retain all existing valid facts from Current Long-term Memory unless they are contradicted or updated by recent messages."
    )

    client = gemini_client(api_key)
    response = client.models.generate_content(
        model=MEMORY_MODEL,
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

    # 存成 Markdown 列表，构建 prompt 时原样拼进去
    friend.memory = "\n".join(f"- {fact}" for fact in res.user_facts)
    friend.save(update_fields=['memory'])
