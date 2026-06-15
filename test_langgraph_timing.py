import time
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
    response = llm.invoke(messages, config)
    return {"messages": [response]}

workflow.add_node("agent", call_model)
workflow.add_edge(START, "agent")
workflow.add_edge("agent", END)

app = workflow.compile()
inputs = {"messages": [HumanMessage(content="Count from 1 to 20 slowly")]}

start_time = time.time()
for msg, metadata in app.stream(inputs, stream_mode="messages"):
    if isinstance(msg, BaseMessageChunk):
        print(f"[{time.time() - start_time:.2f}s] {msg.content}")

