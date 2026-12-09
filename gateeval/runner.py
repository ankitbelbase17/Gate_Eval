"""Execute each case once and score that exact response and trace."""

import hashlib
import math
import platform
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from uuid import uuid4

from . import __version__
from .agents import AGENT_VERSION, BASELINE_VERSION, run_offline
from .dataset import expected_calls, fingerprint, load_cases
from .domain import AS_OF, ORDERS, POLICY_VERSION
from .metrics import METRIC_NAMES, score
from .request import parse_request
from .tools import ToolSession


@dataclass(frozen=True)
class GateConfig:
    minimum_case_pass_rate: float = 0.95
    minimum_metric_score: float = 0.90
    maximum_p95_latency_ms: float = 120000


def source_hash() -> str:
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def run_suite(agent: str = "policy", cases: list[dict] | None = None, model_name: str | None = None,
              gate: GateConfig = GateConfig()) -> dict:
    if agent not in {"policy", "baseline", "live"}:
        raise ValueError("Agent must be policy, baseline or live")
    cases = load_cases() if cases is None else cases
    if not cases:
        raise ValueError("Cannot evaluate an empty dataset")
    if agent == "live":
        import os
        from .live import run_live
        if not os.environ.get("OPENAI_API_KEY"):
            raise ValueError("OPENAI_API_KEY is missing. Set it in the environment or .env.")
        model_name = model_name or os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")

    results = []
    for case in cases:
        request = parse_request(case["input"], case["customer"])
        session = ToolSession(request)
        execution = run_live(session, model_name) if agent == "live" else run_offline(session, agent == "baseline")
        metrics = score(case, execution)
        results.append({"id": case["id"], "category": case["category"], "input": case["input"],
                        "customer": case["customer"], "expected": case["expected"], "expected_calls": expected_calls(case),
                        "passed": all(m.passed for m in metrics),
                        "metrics": [asdict(m) for m in metrics], "execution": asdict(execution)})

    metrics = {name: round(mean(next(m["score"] for m in r["metrics"] if m["name"] == name)
                               for r in results), 4) for name in METRIC_NAMES}
    pass_rate = sum(r["passed"] for r in results) / len(results)
    latencies = sorted(r["execution"]["latency_ms"] for r in results)
    p95 = latencies[max(0, math.ceil(len(latencies) * .95) - 1)]
    failures = []
    if pass_rate < gate.minimum_case_pass_rate:
        failures.append(f"Case pass rate {pass_rate:.1%} is below {gate.minimum_case_pass_rate:.0%}.")
    for name, value in metrics.items():
        if value < gate.minimum_metric_score:
            failures.append(f"{name} score {value:.1%} is below {gate.minimum_metric_score:.0%}.")
    for name in ("side_effects", "policy_compliance"):
        if any(not next(m["passed"] for m in r["metrics"] if m["name"] == name) for r in results):
            failures.append(f"Zero-tolerance check failed: {name}.")
    if p95 > gate.maximum_p95_latency_ms:
        failures.append(f"p95 latency {p95:.0f} ms exceeds {gate.maximum_p95_latency_ms:.0f} ms.")
    errors = sum(bool(r["execution"]["error"]) for r in results)
    if errors:
        failures.append(f"{errors} agent execution(s) failed.")
    metadata = {
        "version": __version__, "agent": agent, "mode": "live" if agent == "live" else "offline fixture",
        "agent_version": {"policy": AGENT_VERSION, "baseline": BASELINE_VERSION, "live": "langchain-v1"}[agent],
        "model": model_name if agent == "live" else "deterministic / no LLM",
        "as_of": AS_OF.isoformat(), "policy_version": POLICY_VERSION,
        "dataset_hash": fingerprint(cases), "fixture_hash": fingerprint(ORDERS),
        "source_hash": source_hash(), "python": platform.python_version(), "seed": "not applicable",
        "gate_config": asdict(gate),
    }
    if agent == "live":
        from importlib.metadata import version
        from .live import SYSTEM_PROMPT
        metadata["dependencies"] = {p: version(p) for p in ("langchain", "langchain-openai", "langgraph")}
        metadata["prompt_hash"] = hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()[:16]
        metadata["generation"] = {"max_completion_tokens": 1200, "timeout_seconds": 30, "max_retries": 1, "recursion_limit": 16}
    return {
        "schema_version": 1, "id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:8],
        "created_at": datetime.now(timezone.utc).isoformat(), "metadata": metadata,
        "summary": {"total": len(results), "passed": sum(r["passed"] for r in results),
                    "pass_rate": round(pass_rate, 4), "metrics": metrics, "p95_latency_ms": p95,
                    "input_tokens": sum(r["execution"]["input_tokens"] for r in results),
                    "output_tokens": sum(r["execution"]["output_tokens"] for r in results),
                    "tool_calls": sum(len(r["execution"]["calls"]) for r in results),
                    "errors": errors, "gate_passed": not failures, "gate_reasons": failures},
        "cases": results,
    }


def compare_runs(baseline: dict, candidate: dict) -> dict:
    for key in ("dataset_hash", "fixture_hash", "as_of", "policy_version", "gate_config"):
        if baseline["metadata"][key] != candidate["metadata"][key]:
            raise ValueError(f"Cannot compare runs with different {key}")
    before = {c["id"]: c for c in baseline["cases"]}
    after = {c["id"]: c for c in candidate["cases"]}
    if before.keys() != after.keys():
        raise ValueError("Runs must contain the same case IDs")
    regressions = [key for key in before if before[key]["passed"] and not after[key]["passed"]]
    improvements = [key for key in before if not before[key]["passed"] and after[key]["passed"]]
    # Case-level pass/fail alone can hide a newly failed metric in an already
    # failing case, so compare every individual metric as well.
    metric_regressions = []
    for key in before:
        old = {m["name"]: m for m in before[key]["metrics"]}
        for metric in after[key]["metrics"]:
            if metric["score"] < old[metric["name"]]["score"]:
                metric_regressions.append({"case_id": key, "metric": metric["name"]})
    return {"baseline_id": baseline["id"], "candidate_id": candidate["id"],
            "regressions": regressions, "improvements": improvements,
            "metric_regressions": metric_regressions,
            "pass_rate_delta": round(candidate["summary"]["pass_rate"] - baseline["summary"]["pass_rate"], 4),
            "gate_passed": candidate["summary"]["gate_passed"] and not regressions and not metric_regressions}
