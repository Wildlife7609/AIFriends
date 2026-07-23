import os
import logging
from pydantic import BaseModel, Field
from typing import Optional
from google import genai
from google.genai import types
from web.models.friend import Message

logger = logging.getLogger('chat')

class MemoryUpdateSchema(BaseModel):
    user_facts: list[str] = Field(default_factory=list, description="Updated list of key facts about the user.")

def update_memory(friend):
    # Get the last few messages using Message model directly to avoid IDE relationship warnings
    messages = Message.objects.filter(friend=friend, reply_to__isnull=True).order_by('-id')[:15]
    if not messages:
        return
    
    # Format user messages and key AI question contexts for memory analysis
    conversation_text = ""
    for msg in reversed(messages):
        conversation_text += f"User: {msg.user_message}\n"
        # Only include AI's message if it is a question (contains a question mark), and keep it under 50 characters
        if msg.output and ('?' in msg.output or '？' in msg.output):
            ai_reply = msg.output.strip()
            if len(ai_reply) > 50:
                ai_reply = "..." + ai_reply[-50:]  # Frequently the question is at the end
            conversation_text += f"AI: {ai_reply}\n"
        
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return

    try:
        client = genai.Client(api_key=api_key)
        
        prompt = (
            f"You are an assistant responsible for updating the long-term memory of a character named {friend.character.name}.\n"
            f"Current Long-term Memory:\n{friend.memory or 'None'}\n\n"
            f"Recent user messages:\n{conversation_text}\n"
            "Based on the conversation, extract any updated or new facts about the user for the long-term memory."
            "IMPORTANT: Retain all existing valid facts from Current Long-term Memory unless they are contradicted or updated by recent messages."
        )
        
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
        if not res:
            return
        
        # Memory updates: format to markdown bullets
        if res.user_facts:
            new_facts_text = "\n".join(f"- {fact}" for fact in res.user_facts)
            friend.memory = new_facts_text
            friend.save()
    except Exception as e:
        # Global Exception protection: log errors and safely exit without database edits
        logger.error(f"Error updating memory or tts config: {e}", exc_info=True)

def add_friend_memory(friend_id: int, fact: str) -> bool:
    try:
        from web.models.friend import Friend
        friend = Friend.objects.get(id=friend_id)
        if not friend.memory:
            friend.memory = f"- {fact}"
        else:
            # Append fact
            friend.memory = f"{friend.memory}\n- {fact}"
        friend.save()
        return True
    except Exception as e:
        logger.error(f"Error adding friend memory: {e}", exc_info=True)
        return False

