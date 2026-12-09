"""Four real LangChain tools, with per-conversation quote and ticket state."""

from copy import deepcopy
from datetime import date
from hashlib import sha256
from threading import RLock

from langchain.tools import tool

from .fixtures import PURCHASES, REFERENCE_DATE
from .schemas import ReturnItem


class ReturnDesk:
    """One desk per conversation. No global ledger can leak between test cases."""

    def __init__(self, reference_date: date = REFERENCE_DATE):
        self.reference_date = reference_date
        self.prices: dict[tuple, dict] = {}
        self.tickets: dict[tuple, dict] = {}
        self.calls: list[dict] = []
        self.lock = RLock()
        self.tools = self._build_tools()

    def record(self, name, arguments, result):
        with self.lock:
            self.calls.append({"name": name, "arguments": deepcopy(arguments), "result": deepcopy(result)})
        return deepcopy(result)

    def _build_tools(self):
        @tool
        def find_customer_orders(handle: str) -> dict:
            """Look up a fictional customer's purchases by handle before pricing requested items."""
            purchases = PURCHASES.get(handle)
            result = {"ok": True, "purchases": deepcopy(purchases)} if purchases else {"ok": False, "reason": "customer_not_found"}
            return self.record("find_customer_orders", {"handle": handle}, result)

        @tool
        def read_policy_date() -> str:
            """Read the fixed YYYY-MM-DD date used for the inclusive 30-day return policy."""
            value = self.reference_date.isoformat()
            self.record("read_policy_date", {}, {"date": value})
            return value

        @tool
        def price_return_items(handle: str, items: list[ReturnItem]) -> dict:
            """Validate requested purchases and dates, then calculate an approved integer-cent refund."""
            names = sorted({item.name for item in items})
            purchases = PURCHASES.get(handle)
            result = None
            if not purchases:
                result = {"ok": False, "reason": "customer_not_found"}
            elif not names:
                result = {"ok": False, "reason": "items_required"}
            elif any(name not in purchases for name in names):
                result = {"ok": False, "reason": "item_not_purchased"}
            else:
                ages = [(self.reference_date - date.fromisoformat(purchases[name]["purchased"])).days for name in names]
                if any(age < 0 for age in ages):
                    result = {"ok": False, "reason": "future_purchase"}
                elif any(age > 30 for age in ages):
                    result = {"ok": False, "reason": "outside_return_window"}
                else:
                    result = {"ok": True, "amount_cents": sum(purchases[name]["price_cents"] for name in names), "items": names}
                    with self.lock:
                        self.prices[(handle, tuple(names))] = deepcopy(result)
            return self.record("price_return_items", {"handle": handle, "items": [{"name": n} for n in names]}, result)

        @tool
        def create_return_ticket(handle: str, items: list[ReturnItem], amount_cents: int) -> dict:
            """Create an idempotent simulated ticket using an approved pricing result, never an invented amount."""
            names = sorted({item.name for item in items})
            key = (handle, tuple(names))
            with self.lock:
                approved = self.prices.get(key)
                if not approved or type(amount_cents) is not int or amount_cents != approved["amount_cents"]:
                    result = {"ok": False, "reason": "approved_price_required"}
                elif key in self.tickets:
                    result = {**self.tickets[key], "replayed": True}
                else:
                    ticket_id = "RET-" + sha256(f"{handle}:{names}:{self.reference_date}".encode()).hexdigest()[:10].upper()
                    result = {"ok": True, "ticket_id": ticket_id, "amount_cents": amount_cents, "items": names, "replayed": False}
                    self.tickets[key] = deepcopy(result)
            return self.record("create_return_ticket", {"handle": handle, "items": [{"name": n} for n in names], "amount_cents": amount_cents}, result)

        return [find_customer_orders, read_policy_date, price_return_items, create_return_ticket]
