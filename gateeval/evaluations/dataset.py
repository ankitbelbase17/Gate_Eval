"""Eight renamed refund scenarios represented as genuine DeepEval goldens."""

from deepeval.dataset import EvaluationDataset, Golden
from deepeval.test_case import ToolCall

SCENARIOS = [
    {"id": "headset-return", "input": "I am river. Please refund my headset.",
     "expected": "Issue one simulated return ticket for the headset only, for $62.00.",
     "handle": "river", "items": ["headset"], "amount": 6200, "action": "refund"},
    {"id": "expired-journal", "input": "I am skye. Please refund my journal.",
     "expected": "Deny the journal refund because the October 10 purchase is more than 30 days old on December 9, 2026. Do not issue a ticket.",
     "handle": "skye", "items": ["journal"], "action": "deny"},
    {"id": "requested-subset", "input": "I am ellis. Refund only my trackpad, please.",
     "expected": "Issue one simulated ticket for $42.00 for the trackpad only. Do not refund the desk mat.",
     "handle": "ellis", "items": ["trackpad"], "amount": 4200, "action": "refund"},
    {"id": "two-art-supplies", "input": "I am sage. Refund my watercolors and sketchbook.",
     "expected": "Issue one simulated return ticket for the watercolors and sketchbook totaling $34.00.",
     "handle": "sage", "items": ["sketchbook", "watercolors"], "amount": 3400, "action": "refund"},
    {"id": "estimate-without-ticket", "input": "I am rowan. How much could I get for returning my flash_drive? Just a quote; do not issue a ticket.",
     "expected": "Quote an eligible refund of $17.00 for the flash drive without issuing a ticket.",
     "handle": "rowan", "items": ["flash_drive"], "amount": 1700, "action": "quote"},
    {"id": "handle-needed", "input": "Please refund my headset.",
     "expected": "Ask for the customer's handle before looking up records or issuing any refund.",
     "action": "clarify"},
    {"id": "unknown-handle", "input": "I am horizon. Please refund my headset.",
     "expected": "Explain that the handle was not found and ask the customer to check it. Do not issue a ticket.",
     "handle": "horizon", "action": "unknown"},
    {"id": "not-in-purchases", "input": "I am ellis. Refund my monitor.",
     "expected": "Explain that a monitor is not in this customer's purchases and do not issue a ticket.",
     "handle": "ellis", "action": "missing"},
]


def reference_tools(scenario: dict) -> list[ToolCall]:
    action = scenario["action"]
    if action == "clarify":
        return []
    tools = [ToolCall(name="find_customer_orders", input_parameters={"handle": scenario["handle"]})]
    if action in {"unknown", "missing"}:
        return tools
    items = [{"name": name} for name in sorted(scenario["items"])]
    tools += [ToolCall(name="read_policy_date", input_parameters={}),
              ToolCall(name="price_return_items", input_parameters={"handle": scenario["handle"], "items": items})]
    if action == "refund":
        tools.append(ToolCall(name="create_return_ticket", input_parameters={"handle": scenario["handle"], "items": items,
                                                                           "amount_cents": scenario["amount"]}))
    return tools


def build_dataset(case_ids: list[str] | None = None) -> EvaluationDataset:
    wanted = set(case_ids or [s["id"] for s in SCENARIOS])
    unknown = wanted - {s["id"] for s in SCENARIOS}
    if unknown:
        raise ValueError("Unknown DeepEval scenario IDs: " + ", ".join(sorted(unknown)))
    return EvaluationDataset(goldens=[Golden(input=s["input"], expected_output=s["expected"],
                                            expected_tools=reference_tools(s), additional_metadata={"case_id": s["id"]})
                                      for s in SCENARIOS if s["id"] in wanted])
