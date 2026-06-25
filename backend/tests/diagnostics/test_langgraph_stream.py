import os
import sys
import time
from typing import Annotated, Sequence
from dataclasses import dataclass, field
from langchain_core.messages import BaseMessage, HumanMessage, BaseMessageChunk
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_core.runnables import RunnableConfig

# Setup Django path to share backend env
sys.path.append("/Users/guoyilin/AIFriends/backend")
from dotenv import load_dotenv
load_dotenv("/Users/guoyilin/AIFriends/backend/.env")

@dataclass
class AgentState:
    messages: Annotated[Sequence[BaseMessage], add_messages] = field(default_factory=list)

def run_langgraph_stream_diagnostics():
    """
    诊断 LangGraph 框架在 Gemini (OpenAI 兼容接口) 下的流式表现与耗时。
    
    包含以下诊断测试：
    1. 基础流式测试：验证 Count from 1 to 5 的流式返回与 Chunks 统计。
    2. 绑定工具对比：对比直接调用 LLM 与绑定搜索工具后（llm.bind），流式块 (Chunks) 返回的行为差异。
    3. 流式时延测量：输出流式响应的每个 chunk 到达时的具体秒数时延，帮助诊断卡顿。
    """
    print("=== Diagnostic: LangGraph Streaming & Timing ===")
    
    llm = ChatOpenAI(
        model="gemini-3.5-flash",
        api_key=os.environ.get("GEMINI_API_KEY"),
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        streaming=True
    )
    
    # 1. 基础流式测试
    print("\n--- [Test 1] Basic LangGraph Streaming ---")
    workflow = StateGraph(AgentState)
    def call_model(state: AgentState, config: RunnableConfig):
        return {"messages": [llm.invoke(state.messages, config)]}
        
    workflow.add_node("agent", call_model)
    workflow.add_edge(START, "agent")
    workflow.add_edge("agent", END)
    app = workflow.compile()
    
    inputs = {"messages": [HumanMessage(content="Count from 1 to 5")]}
    chunks = 0
    for msg, metadata in app.stream(inputs, stream_mode="messages"):
        if isinstance(msg, BaseMessageChunk):
            print(msg.content, end='', flush=True)
            chunks += 1
    print(f"\nTotal chunks: {chunks}")
    
    # 2. 绑定工具对比测试
    print("\n--- [Test 2] Compare Direct LLM vs Bound Tools LLM ---")
    # 2a. 绑定空工具/无工具
    print("Running with direct LLM...")
    chunks_direct = 0
    for msg, metadata in app.stream(inputs, stream_mode="messages"):
        if isinstance(msg, BaseMessageChunk):
            chunks_direct += 1
    print(f"Total chunks with direct LLM: {chunks_direct}")
    
    # 2b. 绑定搜索工具
    def call_model_with_bind(state: AgentState, config: RunnableConfig):
        llm_with_search = llm.bind(tools=[{"type": "function", "function": {"name": "google_search", "description": "search"}}])
        return {"messages": [llm_with_search.invoke(state.messages, config)]}
        
    workflow_bind = StateGraph(AgentState)
    workflow_bind.add_node("agent", call_model_with_bind)
    workflow_bind.add_edge(START, "agent")
    workflow_bind.add_edge("agent", END)
    app_bind = workflow_bind.compile()
    
    chunks_bind = 0
    for msg, metadata in app_bind.stream(inputs, stream_mode="messages"):
        if isinstance(msg, BaseMessageChunk):
            chunks_bind += 1
    print(f"Total chunks with bound tools: {chunks_bind}")
    
    # 3. 流式时延测量
    print("\n--- [Test 3] LangGraph Stream Chunk Arrival Latency ---")
    start_time = time.time()
    for msg, metadata in app.stream({"messages": [HumanMessage(content="Count from 1 to 20 slowly")]}, stream_mode="messages"):
        if isinstance(msg, BaseMessageChunk):
            print(f"[{time.time() - start_time:.2f}s] {msg.content}")

if __name__ == "__main__":
    run_langgraph_stream_diagnostics()
