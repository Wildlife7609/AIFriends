import asyncio
from typing import Annotated, Sequence
from dataclasses import dataclass, field
from langchain_core.messages import BaseMessage, HumanMessage, BaseMessageChunk
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_core.runnables import RunnableConfig
from dotenv import load_dotenv
import os

load_dotenv("backend/.env")

@dataclass
class AgentState:
    messages: Annotated[Sequence[BaseMessage], add_messages] = field(default_factory=list)

llm = ChatOpenAI(
    model="gemini-3.5-flash",
    api_key=os.environ.get("GEMINI_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
    streaming=True
)

workflow = StateGraph(AgentState)

def call_model(state: AgentState, config: RunnableConfig):
    messages = state.messages
    # Use llm directly vs llm.bind
    response = llm.invoke(messages, config)
    return {"messages": [response]}

workflow.add_node("agent", call_model)
workflow.add_edge(START, "agent")
workflow.add_edge("agent", END)

app = workflow.compile()
inputs = {"messages": [HumanMessage(content="Count from 1 to 10")]}

chunks = 0
for msg, metadata in app.stream(inputs, stream_mode="messages"):
    if isinstance(msg, BaseMessageChunk):
        print(msg.content, end='', flush=True)
        chunks += 1
print(f"\nTotal chunks with llm: {chunks}")

def call_model_with_bind(state: AgentState, config: RunnableConfig):
    messages = state.messages
    llm_with_search = llm.bind(tools=[{"type": "function", "function": {"name": "google_search", "description": "search"}}])
    response = llm_with_search.invoke(messages, config)
    return {"messages": [response]}

workflow2 = StateGraph(AgentState)
workflow2.add_node("agent", call_model_with_bind)
workflow2.add_edge(START, "agent")
workflow2.add_edge("agent", END)
app2 = workflow2.compile()

chunks2 = 0
for msg, metadata in app2.stream(inputs, stream_mode="messages"):
    if isinstance(msg, BaseMessageChunk):
        chunks2 += 1
print(f"\nTotal chunks with llm.bind: {chunks2}")
