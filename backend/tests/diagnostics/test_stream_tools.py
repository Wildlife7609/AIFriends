import os
import sys
import time
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage

# Setup Django path to share backend env
sys.path.append("/Users/guoyilin/AIFriends/backend")
from dotenv import load_dotenv
load_dotenv("/Users/guoyilin/AIFriends/backend/.env")

def run_stream_tools_diagnostic():
    """
    诊断 LangChain 在绑定工具（Bind Tools）前后的流式输出（Streaming）行为差异与性能消耗。
    
    1. 测试不绑定工具时的纯文本流式输出，统计生成耗时和 Chunks 分块数量。
    2. 测试绑定 Google 搜索工具（即使实际上没有调用工具）时的流式输出，对比其耗时与分块数量的变化，诊断工具绑定是否对流式机制造成了负面延迟影响。
    """
    llm = ChatOpenAI(
        model="gemini-3.5-flash",
        api_key=os.environ.get("GEMINI_API_KEY"),
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        streaming=True
    )
    
    msgs = [HumanMessage(content="Write a 100 word story.")]
    
    print("--- Diagnostic: Stream Output WITHOUT BOUND TOOLS ---")
    t0 = time.time()
    chunks_without = 0
    for c in llm.stream(msgs):
        print(c.content, end="", flush=True)
        chunks_without += 1
    print(f"\n[Finished in {time.time()-t0:.2f}s, {chunks_without} chunks]")
    
    print("\n--- Diagnostic: Stream Output WITH BOUND TOOLS ---")
    llm_tools = llm.bind(tools=[{"type": "function", "function": {"name": "google_search", "description": "search"}}])
    t0 = time.time()
    chunks_with = 0
    for c in llm_tools.stream(msgs):
        print(c.content, end="", flush=True)
        chunks_with += 1
    print(f"\n[Finished in {time.time()-t0:.2f}s, {chunks_with} chunks]")

if __name__ == "__main__":
    run_stream_tools_diagnostic()
