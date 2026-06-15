import os
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage
from web.models.friend import Message

def update_memory(friend):
    # Get the last few messages using Message model directly to avoid IDE relationship warnings
    messages = Message.objects.filter(friend=friend).order_by('-id')[:15]
    if not messages:
        return
    
    # Format the messages for the memory update prompt
    conversation_text = ""
    for msg in reversed(messages):
        conversation_text += f"User: {msg.user_message}\nAI: {msg.output}\n\n"
        
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return
        
    llm = ChatOpenAI(
        model="gemini-3.5-flash",
        api_key=api_key,
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
    )
    
    prompt = (
        f"You are an assistant responsible for updating the long-term memory of a character named {friend.character.name}.\n"
        f"Current Long-term Memory:\n{friend.memory or 'None'}\n\n"
        f"Recent conversation:\n{conversation_text}\n"
        "Please extract any new facts, user preferences, or details about the user and character from the recent conversation "
        "and merge them into the Long-term Memory. Keep it concise, organized, and write in the same language as the conversation."
    )
    
    try:
        response = llm.invoke([SystemMessage(content=prompt)])
        new_memory = str(response.content).strip()
        if new_memory:
            friend.memory = new_memory
            friend.save()
    except Exception as e:
        print(f"Error updating memory: {e}")
