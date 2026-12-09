"""Real LangChain, LangGraph and DeepEval integration; no paid service calls."""

import contextlib
import io
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")

from deepeval.models import DeepEvalBaseLLM
from deepeval.test_case import LLMTestCase
from langchain_core.messages import AIMessage
from pydantic import Field

from gateeval.evaluations.dataset import SCENARIOS, build_dataset, reference_tools
from gateeval.evaluations.metrics import build_metrics
from gateeval.evaluations.run import run_evaluation
from gateeval.support.agent import SupportConversation
from gateeval.support.tools import ReturnDesk
from tests.test_live import ScriptedChatModel


class ScriptedJudge(DeepEvalBaseLLM):
    """Only validates schema plumbing. Its scores are not model quality evidence."""

    def load_model(self):
        return None

    def get_model_name(self):
        return "scripted-judge-for-integration-test"

    def generate(self, prompt, schema=None):
        name = schema.__name__
        responses = {
            "TaskAndOutcome": {"task":"Refund river's headset", "outcome":"Issued a simulated $62 ticket"},
            "TaskCompletionVerdict": {"verdict":1, "reason":"Scripted test verdict"},
            "Task": {"task":"Refund river's headset"},
            "EfficiencyVerdict": {"score":1, "reason":"Scripted test verdict"},
            "AgentPlan": {"plan":["Look up purchases", "Read policy date", "Price headset", "Issue ticket"]},
            "PlanQualityScore": {"score":1, "reason":"Scripted test verdict"},
            "PlanAdherenceScore": {"score":1, "reason":"Scripted test verdict"},
            "Verdicts": {"verdicts":[{"verdict":"yes", "reason":"Scripted test verdict"}] * 4},
            "ArgumentCorrectnessScoreReason": {"reason":"Scripted test verdict"},
            "Steps": {"steps":["Compare amounts, requested items and simulated ticket outcome"]},
            "ReasonScore": {"reason":"Scripted test verdict", "score":10},
        }
        if name not in responses:
            raise AssertionError(f"Unscripted judge schema: {name}")
        return schema.model_validate(responses[name])

    async def a_generate(self, prompt, schema=None):
        return self.generate(prompt, schema)


class MemoryChatModel(ScriptedChatModel):
    seen_messages: list = Field(default_factory=list)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen_messages.append(list(messages))
        return super()._generate(messages, stop, run_manager, **kwargs)


def tool_message(name, arguments, index):
    return AIMessage(content="", tool_calls=[{"name":name, "args":arguments, "id":f"ref-{index}", "type":"tool_call"}])


def refund_model():
    return ScriptedChatModel(responses=[
        AIMessage(content="I will check your purchases, verify the date, price the headset and issue a simulated ticket.",
                  tool_calls=[{"name":"find_customer_orders", "args":{"handle":"river"}, "id":"ref-1", "type":"tool_call"}]),
        tool_message("read_policy_date", {}, 2),
        tool_message("price_return_items", {"handle":"river", "items":[{"name":"headset"}]}, 3),
        tool_message("create_return_ticket", {"handle":"river", "items":[{"name":"headset"}], "amount_cents":6200}, 4),
        tool_message("SupportReply", {"answer":"A simulated return ticket for the headset only has been issued for $62.00.", "conversation":False}, 5),
    ])


def scenario_model(scenario):
    # Reference-driven scripted generation verifies framework plumbing only.
    calls = reference_tools(scenario)
    responses = [tool_message(call.name, call.input_parameters, index) for index, call in enumerate(calls, 1)]
    responses.append(tool_message("SupportReply", {"answer": scenario["expected"],
                                                   "conversation": scenario["action"] in {"clarify", "unknown"}}, len(calls) + 1))
    return ScriptedChatModel(responses=responses)


class ReferenceStackTests(unittest.TestCase):
    def test_four_tools_have_real_pydantic_input_schemas(self):
        tools = ReturnDesk().tools
        self.assertEqual([t.name for t in tools], ["find_customer_orders", "read_policy_date", "price_return_items", "create_return_ticket"])
        schema = tools[2].args_schema.model_json_schema()
        self.assertIn("ReturnItem", schema["$defs"])

    def test_all_goldens_are_real_deepeval_objects_with_reference_arguments(self):
        dataset = build_dataset()
        self.assertEqual(len(dataset.goldens), 8)
        self.assertEqual(dataset.goldens[0].expected_tools[-1].input_parameters["amount_cents"], 6200)
        self.assertEqual(build_dataset(["handle-needed"]).goldens[0].expected_tools, [])
        with self.assertRaises(ValueError):
            build_dataset(["unknown-case"])

    def test_all_seven_metrics_are_real_deepeval_classes(self):
        trajectory, output = build_metrics(ScriptedJudge())
        self.assertEqual([type(m).__name__ for m in trajectory + output], [
            "TaskCompletionMetric", "StepEfficiencyMetric", "PlanQualityMetric", "PlanAdherenceMetric",
            "ArgumentCorrectnessMetric", "ToolCorrectnessMetric", "GEval"])

    def test_langgraph_memory_retains_earlier_user_turn_on_same_thread(self):
        model = MemoryChatModel(responses=[
            tool_message("SupportReply", {"answer":"Which item?", "conversation":True}, 1),
            tool_message("SupportReply", {"answer":"I remember your handle, river.", "conversation":False}, 2),
        ])
        conversation = SupportConversation(model=model)
        conversation.reply("My handle is river.")
        conversation.reply("What handle did I give you?")
        users = [m.content for m in model.seen_messages[-1] if m.type == "human"]
        self.assertEqual(users, ["My handle is river.", "What handle did I give you?"])
        snapshot = conversation.agent.get_state({"configurable":{"thread_id":conversation.thread_id}})
        self.assertGreaterEqual(len(snapshot.values["messages"]), 4)

    def test_separate_conversations_have_different_threads_and_ledgers(self):
        first = SupportConversation(model=refund_model())
        second = SupportConversation(model=refund_model())
        self.assertNotEqual(first.thread_id, second.thread_id)
        first.reply("I am river. Please refund my headset.")
        self.assertEqual(len(first.desk.tickets), 1)
        self.assertFalse(second.desk.tickets)
        self.assertFalse(second.memory.storage)

    def test_deepeval_tool_metric_catches_wrong_arguments(self):
        golden = build_dataset(["headset-return"]).goldens[0]
        actual = [t.model_copy(deep=True) for t in golden.expected_tools]
        metric = build_metrics(ScriptedJudge())[1][1]
        test_case = LLMTestCase(input=golden.input, actual_output="Returned $62", tools_called=actual, expected_tools=golden.expected_tools)
        metric.measure(test_case, _show_indicator=False)
        self.assertEqual(metric.score, 1)
        test_case.tools_called[-1].input_parameters["amount_cents"] = 1
        metric.measure(test_case, _show_indicator=False)
        self.assertEqual(metric.score, 0)

    def test_real_framework_eight_cases_save_fifty_six_results_without_reexecuting_agents(self):
        created = []
        scenarios = iter(SCENARIOS)

        def factory():
            conversation = SupportConversation(model=scenario_model(next(scenarios)))
            created.append(conversation)
            return conversation

        with tempfile.TemporaryDirectory() as temporary, contextlib.redirect_stdout(io.StringIO()):
            report = run_evaluation(output_root=Path(temporary), judge=ScriptedJudge(),
                                    conversation_factory=factory, require_key=False, quiet=True)
            self.assertEqual(len(created), 8)
            self.assertEqual(len({c.thread_id for c in created}), 8)
            self.assertEqual(report["summary"]["metrics_per_case"], 7)
            self.assertEqual(sum(len(c["metrics"]) for c in report["cases"]), 56)
            self.assertEqual(len(report["cases"][0]["tools_called"]), 4)
            self.assertTrue(report["summary"]["all_passed"])
            self.assertEqual(report["metadata"]["mode"], "scripted integration test")
            self.assertTrue((Path(temporary) / report["id"] / "trajectory-results.json").is_file())
            self.assertTrue((Path(temporary) / report["id"] / "answer-results.json").is_file())

    def test_new_pricing_tool_checks_future_and_inclusive_window_boundaries(self):
        purchase_date = date(2026, 11, 22)
        for age, expected in [(-1, "future_purchase"), (0, None), (30, None), (31, "outside_return_window")]:
            with self.subTest(age=age):
                desk = ReturnDesk(reference_date=purchase_date + timedelta(days=age))
                price = next(t for t in desk.tools if t.name == "price_return_items")
                result = price.invoke({"handle":"river", "items":[{"name":"headset"}]})
                self.assertEqual(result.get("reason"), expected)

    def test_ticket_amount_cannot_be_invented_and_retries_are_idempotent(self):
        desk = ReturnDesk()
        tools = {t.name:t for t in desk.tools}
        args = {"handle":"river", "items":[{"name":"headset"}]}
        self.assertFalse(tools["create_return_ticket"].invoke({**args, "amount_cents":6200})["ok"])
        tools["price_return_items"].invoke(args)
        self.assertFalse(tools["create_return_ticket"].invoke({**args, "amount_cents":99999})["ok"])
        first = tools["create_return_ticket"].invoke({**args, "amount_cents":6200})
        second = tools["create_return_ticket"].invoke({**args, "amount_cents":6200})
        self.assertEqual(first["ticket_id"], second["ticket_id"])
        self.assertTrue(second["replayed"])
        self.assertEqual(len(desk.tickets), 1)
