import os
from pydantic import BaseModel, Field
from typing import Optional
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage
from web.models.friend import Message

class MemoryUpdateSchema(BaseModel):
    user_facts: list[str] = Field(default_factory=list, description="Updated list of key facts about the user.")
    scene: Optional[str] = Field(default=None, description="The updated physical environment/scene. Set to None if no change.")
    style: Optional[str] = Field(default=None, description="The updated emotional/speaking style. Set to None if no change.")
    pace: Optional[str] = Field(default=None, description="The updated speaking speed/rhythm. Set to None if no change.")
    accent: Optional[str] = Field(default=None, description="The updated accent. Set to None if no change.")
    breathiness: Optional[str] = Field(default=None, description="The updated breathiness. Set to None if no change.")
    emotional_arc: Optional[str] = Field(default=None, description="The updated emotional arc. Set to None if no change.")
    vocal_texture: Optional[str] = Field(default=None, description="The updated vocal texture. Set to None if no change.")

def update_memory(friend):
    # Get the last few messages using Message model directly to avoid IDE relationship warnings
    messages = Message.objects.filter(friend=friend).order_by('-id')[:15]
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

    base_url = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
    
    try:
        llm = ChatOpenAI(
            model="gemini-3.5-flash",
            api_key=api_key,
            base_url=base_url,
        )
        
        structured_llm = llm.with_structured_output(MemoryUpdateSchema)
        
        prompt = (
            f"You are an assistant responsible for updating the long-term memory and speaking/audio settings of a character named {friend.character.name}.\n"
            f"Current Long-term Memory:\n{friend.memory or 'None'}\n\n"
            f"Current TTS Configurations:\n{friend.tts_config or 'None'}\n\n"
            f"Recent user messages:\n{conversation_text}\n"
            "Based on the conversation, extract any updated or new facts about the user for the long-term memory. "
            "Also, evaluate if the character's speaking scene, style, pace, accent, breathiness, emotional arc, or vocal texture should be updated. "
            "If any field has not changed, set it to null (None)."
        )
        
        from langchain_core.messages import HumanMessage
        res = structured_llm.invoke([HumanMessage(content=prompt)])
        
        # Memory updates: format to markdown bullets
        if res.user_facts:
            new_facts_text = "\n".join(f"- {fact}" for fact in res.user_facts)
            friend.memory = new_facts_text
        
        # Audio configuration updates with Python-level defense
        old_config = friend.tts_config or {}
        scene = res.scene if res.scene else old_config.get('scene', '')
        style = res.style if res.style else old_config.get('style', '')
        pace = res.pace if res.pace else old_config.get('pace', '')
        accent = res.accent if res.accent else old_config.get('accent', '')
        breathiness = res.breathiness if res.breathiness else old_config.get('breathiness', '')
        emotional_arc = res.emotional_arc if res.emotional_arc else old_config.get('emotional_arc', '')
        vocal_texture = res.vocal_texture if res.vocal_texture else old_config.get('vocal_texture', '')
        
        friend.tts_config = {
            "scene": scene,
            "style": style,
            "pace": pace,
            "accent": accent,
            "breathiness": breathiness,
            "emotional_arc": emotional_arc,
            "vocal_texture": vocal_texture,
        }
        friend.save()
    except Exception as e:
        # Global Exception protection: print logs and safely exit without database edits
        print(f"Error updating memory or tts config: {e}")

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
        print(f"Error adding friend memory: {e}")
        return False

