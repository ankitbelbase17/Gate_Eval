"""Goldens are authored outcomes; they never run the agent to derive answers."""

import hashlib
import json
from pathlib import Path

DATASET = Path(__file__).parent / "data" / "scenarios.json"


def load_cases(path: Path = DATASET) -> list[dict]:
    cases = json.loads(path.read_text(encoding="utf-8"))
    ids = [case["id"] for case in cases]
    if not cases or len(ids) != len(set(ids)):
        raise ValueError("Dataset must contain cases with unique IDs")
    for case in cases:
        if case["expected"]["status"] not in {"clarify", "denied", "quoted", "refunded"}:
            raise ValueError(f"Invalid expected status: {case['id']}")
        if type(case["expected"]["amount_cents"]) is not int:
            raise ValueError("Expected amounts must use integer cents")
    return cases


def fingerprint(value: list[dict] | dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:16]


def expected_calls(case: dict) -> list[dict]:
    """Render manually authored contracts; never infer goldens with agent code."""
    order_id = case["contract"]["order_id"]
    items = sorted(case["contract"]["items"])
    arguments = {
        "lookup_order": {"order_id": order_id},
        "quote_return": {"order_id": order_id, "items": items},
        "commit_return": {"quote_id": f"Q-{order_id}-{'-'.join(items)}"},
    }
    return [{"name": name, "arguments": arguments[name]} for name in case["tools"]]
