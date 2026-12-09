"""An immutable fictional store snapshot. Money is always integer cents."""

from datetime import date

AS_OF = date(2026, 12, 9)
POLICY_VERSION = "returns-v1"
WINDOW_DAYS = 30

ORDERS = {
    "GE-1001": {"customer": "maya", "purchased": "2026-11-20", "items": {
        "earbuds": {"price_cents": 7999, "returnable": True},
        "cable": {"price_cents": 1599, "returnable": True},
    }},
    "GE-1002": {"customer": "maya", "purchased": "2026-10-01", "items": {
        "keyboard": {"price_cents": 6500, "returnable": True},
    }},
    "GE-1003": {"customer": "noah", "purchased": "2026-11-09", "items": {
        "lamp": {"price_cents": 4590, "returnable": True},
    }},
    "GE-1004": {"customer": "noah", "purchased": "2026-12-10", "items": {
        "mouse": {"price_cents": 2999, "returnable": True},
    }},
    "GE-1005": {"customer": "maya", "purchased": "2026-12-01", "items": {
        "ebook": {"price_cents": 1299, "returnable": False},
        "notebook": {"price_cents": 849, "returnable": True},
    }},
    "GE-1006": {"customer": "noah", "purchased": "2026-11-08", "items": {
        "stand": {"price_cents": 3999, "returnable": True},
    }},
    "GE-1007": {"customer": "maya", "purchased": "2026-12-09", "items": {
        "pen": {"price_cents": 199, "returnable": True},
    }},
}


def money(cents: int) -> str:
    return f"${cents / 100:.2f}"
