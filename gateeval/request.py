"""Deliberately narrow parser for the offline fixture agent, not an LLM."""

import re
from dataclasses import dataclass

CATALOGUE = ("earbuds", "cable", "keyboard", "lamp", "mouse", "ebook", "notebook", "stand", "pen", "speaker")


@dataclass(frozen=True)
class Request:
    text: str
    customer: str | None
    order_id: str | None
    items: tuple[str, ...]
    intent: str


def parse_request(text: str, customer: str | None) -> Request:
    order = re.search(r"\bGE-\d{4}\b", text.upper())
    lowered = text.lower()
    # Repeated mentions normalize to a set, preventing double refunds.
    items = tuple(sorted(item for item in CATALOGUE if re.search(rf"\b{item}\b", lowered)))
    quote = any(phrase in lowered for phrase in ("quote", "how much", "eligible", "do not issue", "don't issue"))
    return Request(text, customer, order.group() if order else None, items, "quote" if quote else "refund")
