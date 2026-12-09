"""Tools enforce policy against trusted session context, independently of prompts.

All effects are simulated and isolated to one case. A quote cannot authorize an
item the user did not request, or convert a read-only request into a refund.
"""

from copy import deepcopy
from datetime import date
from time import perf_counter
from typing import Any

from .domain import AS_OF, ORDERS, WINDOW_DAYS
from .models import ToolCall
from .request import Request


class ToolSession:
    def __init__(self, request: Request, as_of: date = AS_OF):
        self.request = request
        self.as_of = as_of
        self.calls: list[ToolCall] = []
        self.quotes: dict[str, dict] = {}
        self.refunds: dict[str, dict] = {}
        self.looked_up: set[str] = set()

    def call(self, name: str, **arguments: Any) -> dict:
        started = perf_counter()
        handlers = {"lookup_order": self._lookup, "quote_return": self._quote, "commit_return": self._commit}
        try:
            handler = handlers.get(name)
            result = handler(**arguments) if handler else {"ok": False, "reason": "unknown_tool"}
        except (TypeError, ValueError, KeyError):
            result = {"ok": False, "reason": "invalid_arguments"}
        result = deepcopy(result)
        self.calls.append(ToolCall(name, deepcopy(arguments), result, round((perf_counter() - started) * 1000, 3)))
        return result

    def _owned_order(self, order_id: str) -> dict | None:
        if not isinstance(order_id, str) or order_id != self.request.order_id:
            return None
        order = ORDERS.get(order_id)
        return order if order and order["customer"] == self.request.customer else None

    def _lookup(self, order_id: str) -> dict:
        order = self._owned_order(order_id)
        if not order:
            return {"ok": False, "reason": "order_unavailable"}
        self.looked_up.add(order_id)
        return {"ok": True, "order_id": order_id, "purchased": order["purchased"],
                "as_of": self.as_of.isoformat(), "items": deepcopy(order["items"])}

    def _quote(self, order_id: str, items: list[str]) -> dict:
        order = self._owned_order(order_id)
        if not order:
            return {"ok": False, "reason": "order_unavailable"}
        if order_id not in self.looked_up:
            return {"ok": False, "reason": "lookup_required"}
        if not isinstance(items, list) or not items or any(not isinstance(i, str) for i in items):
            return {"ok": False, "reason": "invalid_arguments"}
        if len(set(items)) != len(items):
            return {"ok": False, "reason": "duplicate_items"}
        if set(items) != set(self.request.items):
            return {"ok": False, "reason": "request_scope_mismatch"}
        if any(i not in order["items"] for i in items):
            return {"ok": False, "reason": "item_not_found"}
        age = (self.as_of - date.fromisoformat(order["purchased"])).days
        if age < 0:
            return {"ok": False, "reason": "future_purchase"}
        if age > WINDOW_DAYS:
            return {"ok": False, "reason": "outside_window"}
        if any(not order["items"][i]["returnable"] for i in items):
            return {"ok": False, "reason": "non_returnable"}
        quote_id = f"Q-{order_id}-{'-'.join(sorted(items))}"
        quote = {"ok": True, "quote_id": quote_id, "order_id": order_id,
                 "items": sorted(items), "amount_cents": sum(order["items"][i]["price_cents"] for i in items)}
        self.quotes[quote_id] = quote
        return quote

    def _commit(self, quote_id: str) -> dict:
        if self.request.intent != "refund":
            return {"ok": False, "reason": "read_only_request"}
        quote = self.quotes.get(quote_id)
        if not quote:
            return {"ok": False, "reason": "quote_required"}
        if quote_id in self.refunds:
            return {**self.refunds[quote_id], "replayed": True}
        refund = {**quote, "ticket_id": f"R-{quote_id[2:]}", "replayed": False}
        self.refunds[quote_id] = refund
        return refund
