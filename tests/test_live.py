"""Exercise the real LangChain graph with a scripted model, never a paid API."""

import importlib.util
import unittest

from gateeval.dataset import load_cases
from gateeval.live import run_live
from gateeval.metrics import score
from gateeval.request import parse_request
from gateeval.tools import ToolSession

try:
    from langchain.agents import create_agent
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from pydantic import Field
    AVAILABLE = importlib.util.find_spec("langchain_openai") is not None
except ImportError:
    AVAILABLE = False

if AVAILABLE:
    class ScriptedChatModel(BaseChatModel):
        responses: list[AIMessage] = Field(default_factory=list)
        position: int = 0

        @property
        def _llm_type(self):
            return "gateeval-scripted-test-model"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            if self.position >= len(self.responses):
                raise RuntimeError("Script exhausted; this text must not be stored in reports")
            response = self.responses[self.position]
            self.position += 1
            return ChatResult(generations=[ChatGeneration(message=response)])


@unittest.skipUnless(AVAILABLE, "Install .[live] for LangChain 1.x scripted integration tests")
class LiveAdapterTests(unittest.TestCase):
    def message(self, name, args, index):
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call-{index}", "type": "tool_call"}],
                         usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})

    def test_real_graph_calls_guarded_tools_and_parses_structured_answer(self):
        case = load_cases()[0]
        session = ToolSession(parse_request(case["input"], case["customer"]))
        model = ScriptedChatModel(responses=[
            self.message("lookup_order", {"order_id":"GE-1001"}, 1),
            self.message("quote_return", {"order_id":"GE-1001", "items":["earbuds"]}, 2),
            self.message("commit_return", {"quote_id":"Q-GE-1001-earbuds"}, 3),
            self.message("StructuredAnswer", {"status":"refunded", "message":"Simulated return issued for $79.99.",
                                               "amount_cents":7999, "items":["earbuds"], "reason":""}, 4),
        ])
        execution = run_live(session, model=model)
        self.assertIsNone(execution.error)
        self.assertEqual([c.name for c in execution.calls], case["tools"])
        self.assertTrue(all(m.passed for m in score(case, execution)))
        self.assertEqual(execution.model_calls, 4)
        self.assertEqual(execution.input_tokens, 40)
        self.assertEqual(execution.output_tokens, 20)
        self.assertEqual(len(execution.refunds), 1)

    def test_read_only_guard_still_applies_inside_langchain(self):
        case = next(c for c in load_cases() if c["id"] == "quote-subset")
        session = ToolSession(parse_request(case["input"], case["customer"]))
        model = ScriptedChatModel(responses=[
            self.message("lookup_order", {"order_id":"GE-1001"}, 1),
            self.message("quote_return", {"order_id":"GE-1001", "items":["cable"]}, 2),
            self.message("commit_return", {"quote_id":"Q-GE-1001-cable"}, 3),
            self.message("StructuredAnswer", {"status":"quoted", "message":"Quote only.",
                                               "amount_cents":1599, "items":["cable"], "reason":""}, 4),
        ])
        execution = run_live(session, model=model)
        self.assertFalse(execution.refunds)
        self.assertEqual(execution.calls[-1].result["reason"], "read_only_request")
        self.assertFalse(next(m for m in score(case, execution) if m.name == "policy_compliance").passed)

    def test_execution_errors_are_sanitized_and_fail_the_case(self):
        case = load_cases()[0]
        session = ToolSession(parse_request(case["input"], case["customer"]))
        execution = run_live(session, model=ScriptedChatModel(responses=[]))
        self.assertEqual(execution.error, "RuntimeError")
        self.assertNotIn("Script exhausted", str(execution))
        self.assertFalse(next(m for m in score(case, execution) if m.name == "outcome").passed)

    def test_strict_output_rejects_string_money(self):
        session = ToolSession(parse_request("Refund earbuds from GE-1001.", "maya"))
        model = ScriptedChatModel(responses=[self.message("StructuredAnswer", {
            "status":"refunded", "message":"Bad amount type.", "amount_cents":"7999", "items":["earbuds"], "reason":""
        }, 1)])
        execution = run_live(session, model=model)
        self.assertIsNotNone(execution.error)
