"""One entry point for local demos, CI gates, live evaluations and reports."""

import argparse
import json
import sys
from pathlib import Path

from .config import database_path, load_env
from .dataset import load_cases
from .runner import compare_runs, run_suite
from .store import RunStore, export_report


def print_report(report: dict) -> None:
    summary = report["summary"]
    print(f"\nGateEval | {report['metadata']['agent']} | {report['metadata']['mode']}")
    print(f"Run: {report['id']}")
    print(f"Cases: {summary['passed']}/{summary['total']} passed | Gate: {'PASS' if summary['gate_passed'] else 'BLOCKED'}")
    for name, value in summary["metrics"].items():
        print(f"  {name:20} {value:6.1%}")
    for case in report["cases"]:
        if not case["passed"]:
            failed = ", ".join(m["name"] for m in case["metrics"] if not m["passed"])
            print(f"  FAIL {case['id']}: {failed}")
    for reason in summary["gate_reasons"]:
        print("  BLOCK: " + reason)
    print(f"p95: {summary['p95_latency_ms']:.3f} ms | Tokens: {summary['input_tokens']} in / {summary['output_tokens']} out")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GateEval: LangChain refund agent, LangGraph memory and DeepEval evaluation")
    parser.add_argument("--db", type=Path, help="SQLite history path (default: artifacts/gateeval.sqlite3)")
    sub = parser.add_subparsers(dest="command", required=True)
    evaluation = sub.add_parser("evaluate", help="Run the real LangChain assistant and all seven DeepEval metrics")
    evaluation.add_argument("--case", action="append", dest="case_ids")
    evaluation.add_argument("--model", help="OpenAI agent model (judge uses OPENAI_JUDGE_MODEL)")
    evaluation.add_argument("--output-dir", type=Path, default=Path("artifacts/deepeval"))
    evaluation.add_argument("--fail-on-gate", action="store_true", help="Exit 2 unless every scenario passes all seven metrics")
    chat = sub.add_parser("chat", help="Chat with the four-tool OpenAI assistant using LangGraph thread memory")
    chat.add_argument("--model")
    sub.add_parser("demo", help="Supplementary deterministic diagnostics; no API calls")
    run = sub.add_parser("run", help="Run supplementary diagnostic checks (use evaluate for DeepEval)")
    run.add_argument("--agent", choices=["policy", "baseline", "live"], default="policy")
    run.add_argument("--model", help="OpenAI model for live mode")
    run.add_argument("--case", action="append", dest="case_ids", help="Select case ID; repeat to select more")
    run.add_argument("--output", type=Path, help="Export JSON or CSV")
    run.add_argument("--fail-on-gate", action="store_true", help="Exit 2 if the release gate fails")
    sub.add_parser("list", help="List saved runs")
    show = sub.add_parser("show", help="Inspect a saved run")
    show.add_argument("run_id")
    compare = sub.add_parser("compare", help="Compare compatible runs; exit 2 for regressions or a failed gate")
    compare.add_argument("baseline_id")
    compare.add_argument("candidate_id")
    export = sub.add_parser("export", help="Export a saved run to JSON or CSV")
    export.add_argument("run_id")
    export.add_argument("path", type=Path)
    serve = sub.add_parser("serve", help="Start the local dashboard; paid live runs are CLI only")
    serve.add_argument("--port", type=int, default=8787)
    args = parser.parse_args(argv)
    load_env()
    try:
        if args.command == "evaluate":
            from .evaluations.run import run_evaluation
            report = run_evaluation(args.case_ids, args.output_dir, args.model)
            return 2 if args.fail_on_gate and not report["summary"]["all_passed"] else 0
        if args.command == "chat":
            from .support.agent import chat
            chat(args.model)
            return 0
        store = RunStore(args.db or database_path())
        if args.command == "demo":
            baseline = run_suite("baseline")
            policy = run_suite("policy")
            for report in (baseline, policy):
                store.save(report)
                export_report(report, store.path.parent / f"{report['id']}.json")
                print_report(report)
            comparison = compare_runs(baseline, policy)
            print(f"\nComparison: {len(comparison['improvements'])} improved, {len(comparison['regressions'])} regressed.")
            print("Dashboard: python -m gateeval serve")
        elif args.command == "run":
            cases = load_cases()
            if args.case_ids:
                unknown = set(args.case_ids) - {c["id"] for c in cases}
                if unknown:
                    raise ValueError("Unknown case IDs: " + ", ".join(sorted(unknown)))
                cases = [c for c in cases if c["id"] in args.case_ids]
            report = run_suite(args.agent, cases, args.model)
            store.save(report)
            if args.output:
                export_report(report, args.output)
            print_report(report)
            if args.fail_on_gate and not report["summary"]["gate_passed"]:
                return 2
        elif args.command == "list":
            for report in store.list():
                print(f"{report['id']}  {report['metadata']['agent']:8}  {report['summary']['pass_rate']:.0%}  {'PASS' if report['summary']['gate_passed'] else 'BLOCKED'}")
        elif args.command == "show":
            print_report(store.get(args.run_id))
        elif args.command == "compare":
            comparison = compare_runs(store.get(args.baseline_id), store.get(args.candidate_id))
            print(json.dumps(comparison, indent=2))
            return 0 if comparison["gate_passed"] else 2
        elif args.command == "export":
            export_report(store.get(args.run_id), args.path)
            print(f"Exported {args.path}")
        elif args.command == "serve":
            from .server import serve
            serve(store, args.port)
    except (ValueError, KeyError, RuntimeError) as exc:
        print(f"GateEval: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0
