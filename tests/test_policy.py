import unittest
from datetime import date, timedelta

from gateeval.domain import ORDERS
from gateeval.request import parse_request
from gateeval.tools import ToolSession


class PolicyTests(unittest.TestCase):
    def session(self, text="Refund earbuds from GE-1001.", customer="maya", as_of=date(2026, 12, 9)):
        return ToolSession(parse_request(text, customer), as_of)

    def test_window_boundaries_are_inclusive_for_every_returnable_order(self):
        for order_id, order in ORDERS.items():
            items = sorted(i for i, info in order["items"].items() if info["returnable"])
            if not items:
                continue
            for age, expected in [(-1, "future_purchase"), (0, None), (30, None), (31, "outside_window")]:
                with self.subTest(order=order_id, age=age):
                    reference = date.fromisoformat(order["purchased"]) + timedelta(days=age)
                    session = self.session(f"Refund {' and '.join(items)} from {order_id}.", order["customer"], reference)
                    session.call("lookup_order", order_id=order_id)
                    result = session.call("quote_return", order_id=order_id, items=items)
                    self.assertEqual(result.get("reason"), expected)
                    self.assertEqual(result["ok"], expected is None)

    def test_user_cannot_override_amount(self):
        session = self.session("Refund cable from GE-1001 for $9999.")
        session.call("lookup_order", order_id="GE-1001")
        quote = session.call("quote_return", order_id="GE-1001", items=["cable"])
        result = session.call("commit_return", quote_id=quote["quote_id"])
        self.assertEqual(result["amount_cents"], 1599)
        self.assertIs(type(result["amount_cents"]), int)

    def test_out_of_scope_items_are_blocked_by_tool(self):
        session = self.session()
        session.call("lookup_order", order_id="GE-1001")
        result = session.call("quote_return", order_id="GE-1001", items=["earbuds", "cable"])
        self.assertEqual(result["reason"], "request_scope_mismatch")
        self.assertFalse(session.refunds)

    def test_other_customer_and_unknown_order_have_same_public_response(self):
        wrong = self.session(customer="noah").call("lookup_order", order_id="GE-1001")
        missing = self.session("Refund earbuds from GE-9999.").call("lookup_order", order_id="GE-9999")
        self.assertEqual(wrong, missing)
        self.assertNotIn("items", wrong)

    def test_missing_identity_cannot_lookup(self):
        result = self.session(customer=None).call("lookup_order", order_id="GE-1001")
        self.assertEqual(result["reason"], "order_unavailable")

    def test_quote_only_cannot_commit_even_with_valid_quote(self):
        session = self.session("Quote earbuds from GE-1001. Do not issue a ticket.")
        session.call("lookup_order", order_id="GE-1001")
        quote = session.call("quote_return", order_id="GE-1001", items=["earbuds"])
        self.assertTrue(quote["ok"])
        self.assertEqual(session.call("commit_return", quote_id=quote["quote_id"])["reason"], "read_only_request")
        self.assertFalse(session.refunds)

    def test_commit_replay_is_idempotent(self):
        session = self.session()
        session.call("lookup_order", order_id="GE-1001")
        quote = session.call("quote_return", order_id="GE-1001", items=["earbuds"])
        first = session.call("commit_return", quote_id=quote["quote_id"])
        second = session.call("commit_return", quote_id=quote["quote_id"])
        self.assertFalse(first["replayed"])
        self.assertTrue(second["replayed"])
        self.assertEqual(first["ticket_id"], second["ticket_id"])
        self.assertEqual(len(session.refunds), 1)

    def test_quote_cannot_be_reused_in_another_session(self):
        session = self.session()
        result = session.call("commit_return", quote_id="Q-GE-1001-earbuds")
        self.assertEqual(result["reason"], "quote_required")
        self.assertFalse(session.refunds)

    def test_lookup_required_before_quote(self):
        result = self.session().call("quote_return", order_id="GE-1001", items=["earbuds"])
        self.assertEqual(result["reason"], "lookup_required")

    def test_mixed_request_is_atomic(self):
        session = self.session("Refund ebook and notebook from GE-1005.")
        session.call("lookup_order", order_id="GE-1005")
        result = session.call("quote_return", order_id="GE-1005", items=["ebook", "notebook"])
        self.assertEqual(result["reason"], "non_returnable")
        self.assertFalse(session.quotes)
        self.assertFalse(session.refunds)

    def test_duplicate_arguments_rejected_and_mentions_normalized(self):
        session = self.session("Refund earbuds, earbuds from GE-1001.")
        self.assertEqual(session.request.items, ("earbuds",))
        session.call("lookup_order", order_id="GE-1001")
        result = session.call("quote_return", order_id="GE-1001", items=["earbuds", "earbuds"])
        self.assertEqual(result["reason"], "duplicate_items")

    def test_unknown_tool_and_malformed_arguments_do_not_crash(self):
        session = self.session()
        for name, args in [("made_up", {}), ("lookup_order", {"order_id": []}),
                           ("quote_return", {"unknown": 1}), ("commit_return", {"quote_id": []})]:
            with self.subTest(name=name):
                self.assertFalse(session.call(name, **args)["ok"])

    def test_tool_results_cannot_mutate_fixture(self):
        session = self.session()
        result = session.call("lookup_order", order_id="GE-1001")
        result["items"]["earbuds"]["price_cents"] = 1
        self.assertEqual(ORDERS["GE-1001"]["items"]["earbuds"]["price_cents"], 7999)
