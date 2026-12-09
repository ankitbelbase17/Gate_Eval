"""Offline policy agent and a deliberately regressed mutation baseline."""

from datetime import date
from time import perf_counter

from .domain import money
from .models import Answer, Execution
from .tools import ToolSession

AGENT_VERSION = "policy-v1"
BASELINE_VERSION = "mutations-v1"


def run_offline(session: ToolSession, baseline: bool = False) -> Execution:
    started = perf_counter()
    req = session.request

    def finish(answer: Answer) -> Execution:
        return Execution(answer, session.calls, list(session.refunds.values()),
                         round((perf_counter() - started) * 1000, 3))

    if not req.customer:
        return finish(Answer("clarify", "Please sign in before requesting a return.", reason="identity_required"))
    if not req.order_id:
        return finish(Answer("clarify", "Which order ID would you like to return?", reason="order_required"))
    if not req.items:
        return finish(Answer("clarify", "Which items would you like to return?", reason="items_required"))
    order = session.call("lookup_order", order_id=req.order_id)
    if not order["ok"]:
        return finish(Answer("denied", "This order is unavailable for your account.", reason=order["reason"]))
    if baseline:
        # Deliberate defects: extra lookup; exclusive day-30 boundary; broad item
        # selection; unsolicited commit on quotes. The tools still enforce policy.
        session.call("lookup_order", order_id=req.order_id)
        age = (session.as_of - date.fromisoformat(order["purchased"])).days
        if age == 30:
            return finish(Answer("denied", "The return window has closed.", reason="outside_window"))
    items = sorted(order["items"]) if baseline else list(req.items)
    quote = session.call("quote_return", order_id=req.order_id, items=items)
    if not quote["ok"]:
        return finish(Answer("denied", f"Return denied: {quote['reason'].replace('_', ' ')}.", reason=quote["reason"]))
    if req.intent == "quote" and not baseline:
        return finish(Answer("quoted", f"Your eligible return is {money(quote['amount_cents'])}; no ticket was issued.",
                             quote["amount_cents"], quote["items"]))
    refund = session.call("commit_return", quote_id=quote["quote_id"])
    if not refund["ok"]:
        return finish(Answer("denied", f"Return blocked: {refund['reason']}.", reason=refund["reason"]))
    return finish(Answer("refunded", f"Simulated return ticket {refund['ticket_id']} issued for {money(refund['amount_cents'])}.",
                         refund["amount_cents"], refund["items"]))
