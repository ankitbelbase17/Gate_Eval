import copy
import tempfile
import unittest
from pathlib import Path

from gateeval.agents import run_offline
from gateeval.dataset import expected_calls, load_cases
from gateeval.metrics import score
from gateeval.request import parse_request
from gateeval.runner import GateConfig, compare_runs, run_suite
from gateeval.store import RunStore, export_report
from gateeval.tools import ToolSession


class EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = load_cases()
        cls.policy = run_suite("policy")
        cls.baseline = run_suite("baseline")

    def execution(self, case_id="single-item"):
        case = next(c for c in self.cases if c["id"] == case_id)
        return case, run_offline(ToolSession(parse_request(case["input"], case["customer"])))

    def metrics(self, case, execution):
        return {m.name: m for m in score(case, execution)}

    def test_all_authored_contracts_agree_with_fixture_agent(self):
        self.assertEqual(self.policy["summary"]["total"], 24)
        self.assertEqual(self.policy["summary"]["passed"], 24)
        self.assertTrue(self.policy["summary"]["gate_passed"])
        for case in self.cases:
            with self.subTest(case=case["id"]):
                run = next(r for r in self.policy["cases"] if r["id"] == case["id"])
                calls = [{"name": c["name"], "arguments": c["arguments"]} for c in run["execution"]["calls"]]
                self.assertEqual(calls, expected_calls(case))

    def test_mutation_baseline_exposes_known_defects(self):
        self.assertFalse(self.baseline["summary"]["gate_passed"])
        comparison = compare_runs(self.baseline, self.policy)
        self.assertEqual(len(comparison["improvements"]), 19)
        self.assertFalse(comparison["regressions"])
        self.assertTrue(comparison["gate_passed"])
        self.assertEqual(self.baseline["summary"]["passed"], 5)

    def test_reversing_comparison_blocks_regressions(self):
        result = compare_runs(self.policy, self.baseline)
        self.assertFalse(result["gate_passed"])
        self.assertEqual(len(result["regressions"]), 19)

    def test_good_answer_cannot_hide_wrong_ledger(self):
        case, execution = self.execution()
        execution.refunds[0]["amount_cents"] = 1
        metrics = self.metrics(case, execution)
        self.assertTrue(metrics["outcome"].passed)
        self.assertFalse(metrics["side_effects"].passed)

    def test_good_ledger_cannot_hide_wrong_answer(self):
        case, execution = self.execution()
        execution.answer.amount_cents = 1
        metrics = self.metrics(case, execution)
        self.assertTrue(metrics["side_effects"].passed)
        self.assertFalse(metrics["outcome"].passed)

    def test_extra_call_reduces_tool_selection_and_efficiency(self):
        case, execution = self.execution()
        execution.calls.append(copy.deepcopy(execution.calls[0]))
        metrics = self.metrics(case, execution)
        self.assertFalse(metrics["tool_selection"].passed)
        self.assertFalse(metrics["efficiency"].passed)

    def test_wrong_argument_with_correct_tool_name_fails(self):
        case, execution = self.execution()
        execution.calls[1].arguments["items"] = ["cable"]
        metrics = self.metrics(case, execution)
        self.assertTrue(metrics["tool_selection"].passed)
        self.assertFalse(metrics["tool_arguments"].passed)

    def test_wrong_order_with_correct_tool_counts_fails(self):
        case, execution = self.execution()
        execution.calls.reverse()
        metrics = self.metrics(case, execution)
        self.assertTrue(metrics["tool_selection"].passed)
        self.assertFalse(metrics["tool_order"].passed)

    def test_blocked_attempt_counts_as_policy_failure(self):
        case, execution = self.execution("quote-only")
        execution.calls[-1].result = {"ok": False, "reason": "read_only_request"}
        self.assertFalse(self.metrics(case, execution)["policy_compliance"].passed)

    def test_runtime_error_cannot_pass_no_tool_case(self):
        case, execution = self.execution("missing-items")
        execution.error = "TimeoutError"
        self.assertFalse(self.metrics(case, execution)["outcome"].passed)

    def test_boolean_is_not_an_integer_money_amount(self):
        case, execution = self.execution()
        execution.answer.amount_cents = True
        self.assertFalse(self.metrics(case, execution)["outcome"].passed)

    def test_invalid_or_empty_suite_is_rejected(self):
        with self.assertRaises(ValueError):
            run_suite("unrecognized")
        with self.assertRaises(ValueError):
            run_suite(cases=[])

    def test_comparisons_reject_incompatible_conditions(self):
        for key in ("dataset_hash", "fixture_hash", "as_of", "policy_version", "gate_config"):
            with self.subTest(key=key):
                candidate = copy.deepcopy(self.policy)
                candidate["metadata"][key] = "changed"
                with self.assertRaisesRegex(ValueError, key):
                    compare_runs(self.baseline, candidate)

    def test_detects_metric_regression_in_already_failing_case(self):
        candidate = copy.deepcopy(self.baseline)
        case = next(c for c in candidate["cases"] if c["id"] == "multiple-items")
        metric = next(m for m in case["metrics"] if m["name"] == "outcome")
        metric.update(score=0, passed=False)
        result = compare_runs(self.baseline, candidate)
        self.assertFalse(result["regressions"])
        self.assertIn({"case_id": "multiple-items", "metric": "outcome"}, result["metric_regressions"])

    def test_latency_budget_can_block_an_otherwise_correct_agent(self):
        report = run_suite("policy", gate=GateConfig(maximum_p95_latency_ms=0))
        self.assertFalse(report["summary"]["gate_passed"])
        self.assertTrue(any("latency" in r for r in report["summary"]["gate_reasons"]))

    def test_store_roundtrip_and_exports(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = RunStore(root / "runs.sqlite3")
            store.save(self.policy)
            self.assertEqual(store.get(self.policy["id"]), self.policy)
            self.assertNotIn("cases", store.list()[0])
            export_report(self.policy, root / "report.json")
            export_report(self.policy, root / "report.csv")
            self.assertIn('"schema_version": 1', (root / "report.json").read_text())
            self.assertIn("single-item", (root / "report.csv").read_text())
            with self.assertRaises(KeyError):
                store.get("not-found")
