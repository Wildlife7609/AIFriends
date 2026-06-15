import time
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from dotenv import load_dotenv
import os

load_dotenv("backend/.env")
llm = ChatOpenAI(
    model="gemini-3.5-flash",
    api_key=os.environ.get("GEMINI_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
    streaming=True
)

msgs = [HumanMessage(content="Write a 100 word story.")]

print("--- WITHOUT TOOLS ---")
t0 = time.time()
chunks = 0
for c in llm.stream(msgs):
    print(c.content, end="", flush=True)
    chunks += 1
print(f"\n[Finished in {time.time()-t0:.2f}s, {chunks} chunks]")

print("\n--- WITH TOOLS ---")
llm_tools = llm.bind(tools=[{"type": "function", "function": {"name": "google_search", "description": "search"}}])
t0 = time.time()
chunks = 0
for c in llm_tools.stream(msgs):
    print(c.content, end="", flush=True)
    chunks += 1
print(f"\n[Finished in {time.time()-t0:.2f}s, {chunks} chunks]")

