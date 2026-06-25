import os
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage
from web.models.friend import Message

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
    
    llm = ChatOpenAI(
        model="gemini-3.5-flash",
        api_key=api_key,
        base_url=base_url,
    )
    
    prompt = (
        f"You are an assistant responsible for updating the long-term memory of a character named {friend.character.name}.\n"
        f"Current Long-term Memory:\n{friend.memory or 'None'}\n\n"
        f"Recent user messages:\n{conversation_text}\n"
        "Based on what the user said, extract any new facts, preferences, habits, or personal details about the user. "
        "Merge them into the Long-term Memory. Keep it concise, organized, and write in the same language as the conversation."
    )
    
    try:
        from langchain_core.messages import HumanMessage
        response = llm.invoke([HumanMessage(content=prompt)])
        new_memory = str(response.content).strip()
        if new_memory:
            friend.memory = new_memory
            friend.save()
    except Exception as e:
        pass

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

