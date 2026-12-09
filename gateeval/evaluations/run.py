"""Trace-based evaluation followed by three checks on those same agent runs."""

import hashlib
import json
import os
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from deepeval import evaluate
from deepeval.evaluate.configs import AsyncConfig, CacheConfig, DisplayConfig, ErrorConfig
from deepeval.integrations.langchain import CallbackHandler
from deepeval.test_case import LLMTestCase, ToolCall

from ..config import require_openai_key
from ..support.agent import SupportConversation
from ..support.fixtures import PURCHASES, REFERENCE_DATE
from ..support.prompts import SYSTEM_PROMPT
from .dataset import SCENARIOS, build_dataset
from .metrics import build_metrics

BUSINESS_TOOLS = {"find_customer_orders", "read_policy_date", "price_return_items", "create_return_ticket"}


def extract_tool_calls(messages) -> list[ToolCall]:
    """Read actual model-selected arguments, excluding the structured-answer tool."""
    outputs = {}
    for message in messages:
        call_id = getattr(message, "tool_call_id", None)
        if call_id:
            content = message.content
            try:
                outputs[call_id] = json.loads(content) if isinstance(content, str) else content
            except json.JSONDecodeError:
                outputs[call_id] = content
    return [ToolCall(name=call["name"], input_parameters=call["args"], output=outputs.get(call["id"]))
            for message in messages for call in getattr(message, "tool_calls", [])
            if call["name"] in BUSINESS_TOOLS]


def _write(path: Path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:16]


def run_evaluation(case_ids: list[str] | None = None, output_root: Path = Path("artifacts/deepeval"),
                   model_name: str | None = None, judge=None, conversation_factory=None,
                   require_key: bool = True, quiet: bool = False) -> dict:
    if require_key:
        require_openai_key()
    dataset = build_dataset(case_ids)
    trace_metrics, answer_metrics = build_metrics(judge)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:8]
    folder = output_root / run_id
    folder.mkdir(parents=True, exist_ok=False)
    display = DisplayConfig(show_indicator=not quiet, print_results=not quiet, inspect_after_run=False,
                            results_folder=str(folder / "framework"))
    cache = CacheConfig(use_cache=False, write_cache=False)
    asynchronous = AsyncConfig(run_async=False)
    errors = ErrorConfig(ignore_errors=False, skip_on_missing_params=False)
    records, test_cases = [], []
    iterator = dataset.evals_iterator(metrics=trace_metrics, identifier="GateEval / trajectory",
                                      display_config=display, cache_config=cache, error_config=errors,
                                      async_config=asynchronous)
    # DeepEval's iterator returns its EvaluationResult through StopIteration.
    # Capturing that public generator result avoids reading private global state.
    while True:
        try:
            golden = next(iterator)
        except StopIteration as completed:
            trajectory_result = completed.value
            break
        case_id = golden.additional_metadata["case_id"]
        conversation = conversation_factory() if conversation_factory else SupportConversation(model_name=model_name)
        response = conversation.invoke(golden.input, callbacks=[CallbackHandler(name="GateEval returns assistant",
                                                                                thread_id=conversation.thread_id,
                                                                                metadata={"case_id": case_id})])
        reply = response["structured_response"]
        tools = extract_tool_calls(response["messages"])
        test_cases.append(LLMTestCase(name=case_id, input=golden.input, actual_output=reply.answer,
                                     expected_output=golden.expected_output, tools_called=tools,
                                     expected_tools=golden.expected_tools, additional_metadata={"case_id": case_id}))
        records.append({"case_id": case_id, "input": golden.input, "expected_output": golden.expected_output,
                        "thread_id": conversation.thread_id, "reply": reply.model_dump(),
                        "tools_called": [t.model_dump(mode="json") for t in tools],
                        "expected_tools": [t.model_dump(mode="json") for t in golden.expected_tools],
                        "messages": [m.model_dump(mode="json") for m in response["messages"]],
                        "simulated_tickets": list(conversation.desk.tickets.values())})
        # Persist completed agent evidence even if a later judge call fails.
        _write(folder / "agent-evidence.json", records)
    if trajectory_result is None:
        raise RuntimeError("DeepEval did not return trajectory results; inspect the pinned framework version.")
    _write(folder / "trajectory-results.json", trajectory_result.model_dump(mode="json"))
    answer_result = evaluate(test_cases=test_cases, metrics=answer_metrics, identifier="GateEval / answers and tools",
                             async_config=asynchronous, display_config=display, cache_config=cache, error_config=errors)
    _write(folder / "answer-results.json", answer_result.model_dump(mode="json"))
    trace_by_input = {r.input: r for r in trajectory_result.test_results}
    answer_by_id = {r.name: r for r in answer_result.test_results}
    combined = []
    for record in records:
        trace_case = trace_by_input.get(record["input"])
        answer_case = answer_by_id.get(record["case_id"])
        if trace_case is None or answer_case is None:
            raise RuntimeError("DeepEval results could not be paired to agent evidence.")
        metrics = [m.model_dump(mode="json") for m in (trace_case.metrics_data or []) + (answer_case.metrics_data or [])]
        if len(metrics) != 7:
            raise RuntimeError(f"Expected seven DeepEval results for {record['case_id']}; received {len(metrics)}.")
        combined.append({**record, "metrics": metrics,
                         "passed": all(m.get("success") is True and not m.get("error") for m in metrics)})
    report = {"schema_version": 2, "id": run_id,
              "created_at": datetime.now(timezone.utc).isoformat(),
              "metadata": {"engine": "DeepEval", "mode": "OpenAI" if require_key else "scripted integration test",
                           "agent_model": model_name or os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
                           "judge_model": judge.get_model_name() if judge is not None else os.getenv("OPENAI_JUDGE_MODEL", "gpt-4.1-mini"),
                           "reference_date": REFERENCE_DATE.isoformat(), "dataset_hash": _fingerprint(SCENARIOS),
                           "fixture_hash": _fingerprint(PURCHASES), "prompt_hash": _fingerprint(SYSTEM_PROMPT),
                           "dependencies": {p: version(p) for p in ("langchain", "langgraph", "langchain-openai", "openai", "deepeval", "pydantic", "python-dotenv")}},
              "summary": {"total": len(combined), "passed": sum(c["passed"] for c in combined),
                          "metrics_per_case": 7, "all_passed": all(c["passed"] for c in combined)},
              "cases": combined}
    _write(folder / "report.json", report)
    print(f"\nDeepEval: {report['summary']['passed']}/{len(combined)} scenarios passed all seven metrics.")
    print(f"Reports: {folder.resolve()}")
    return report


if __name__ == "__main__":
    run_evaluation()
