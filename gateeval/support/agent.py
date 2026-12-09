"""LangChain create_agent + OpenAI + Pydantic + real LangGraph thread memory."""

import os
from uuid import uuid4

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from ..config import require_openai_key
from .prompts import SYSTEM_PROMPT
from .schemas import SupportReply
from .tools import ReturnDesk


class SupportConversation:
    def __init__(self, model=None, model_name: str | None = None, thread_id: str | None = None):
        if model is None:
            require_openai_key()
            model = ChatOpenAI(model=model_name or os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
                               timeout=45, max_retries=1, max_completion_tokens=1500)
        self.thread_id = thread_id or str(uuid4())
        self.desk = ReturnDesk()
        self.memory = InMemorySaver(serde=JsonPlusSerializer(
            allowed_msgpack_modules=[("gateeval.support.schemas", "SupportReply")]))
        self.agent = create_agent(model=model, tools=self.desk.tools, system_prompt=SYSTEM_PROMPT,
                                  response_format=ToolStrategy(SupportReply), checkpointer=self.memory)

    def invoke(self, text: str, callbacks: list | None = None) -> dict:
        return self.agent.invoke({"messages": [{"role": "user", "content": text}]},
                                 config={"configurable": {"thread_id": self.thread_id},
                                         "recursion_limit": 24, "callbacks": callbacks or []})

    def reply(self, text: str) -> SupportReply:
        return self.invoke(text)["structured_response"]


def chat(model_name: str | None = None):
    conversation = SupportConversation(model_name=model_name)
    print("GateEval Returns Desk | fictional purchases and simulated tickets")
    print("Try: I am river. Please refund my headset. Type /quit to end.")
    while True:
        text = input("You: ").strip()
        if text.lower() in {"/quit", "/exit"}:
            break
        if text:
            reply = conversation.reply(text)
            print("Agent:", reply.answer)
