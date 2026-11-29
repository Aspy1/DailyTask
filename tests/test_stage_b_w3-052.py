# ruff: noqa: ANN003, ANN201, ANN202
"""Pure billing regressions for w3-052; no Qt or persistent data."""

import math
import unittest
from datetime import date
from unittest.mock import patch

from src.models import billing

TODAY = date(2026, 11, 29)
INVALID_AMOUNTS = (-1, -0.01, "nan", "Infinity", float("nan"), float("inf"),
                   float("-inf"), 10**400, "invalid", {"bad": 1})
INVALID_COUNTS = (True, False, 2.8, 2.0, -1, "invalid", "2", "", None,
                  float("nan"), float("inf"))


def _item(**extra):
    return {"billing_type": "installment", "amount": 15.0, "due_day": 5,
            "installments": 6, "paid_count": 2, "billing_active": True, **extra}


class TestBillingValidation(unittest.TestCase):
    def test_valid_amounts_keep_their_value(self):
        for raw, expected in ((0, 0.0), (12, 12.0), (1.25, 1.25), ("12.50", 12.5)):
            with self.subTest(raw=raw):
                self.assertEqual(billing.monthly_amount({"amount": raw}), expected)

    def test_invalid_amounts_are_finite_zero(self):
        for raw in INVALID_AMOUNTS:
            with self.subTest(raw=raw):
                amount = billing.monthly_amount({"amount": raw})
                self.assertTrue(math.isfinite(amount))
                self.assertEqual(amount, 0.0)

    def test_bad_amount_is_diagnosed_but_missing_and_zero_are_not(self):
        with self.assertLogs(billing.__name__, level="WARNING"):
            self.assertEqual(billing.monthly_amount({"amount": "nan"}), 0.0)
        with patch.object(billing.logger, "warning") as warning:
            self.assertEqual(billing.monthly_amount({}), 0.0)
            self.assertEqual(billing.monthly_amount({"amount": 0}), 0.0)
            warning.assert_not_called()

    def test_invalid_and_zero_amounts_never_become_due(self):
        for raw in (*INVALID_AMOUNTS, 0):
            with self.subTest(raw=raw):
                item = _item(amount=raw)
                before = dict(item)
                self.assertFalse(billing.due_today(item, TODAY))
                self.assertEqual(item, before)

    def test_direct_charge_rejects_bad_amount_without_mutation(self):
        for raw in (*INVALID_AMOUNTS, 0):
            with self.subTest(raw=raw):
                item = _item(amount=raw)
                before = dict(item)
                with self.assertRaises(ValueError):
                    billing.apply_charge(item, TODAY)
                self.assertEqual(item, before)

    def test_valid_and_missing_paid_count(self):
        self.assertEqual(billing.paid_count({}), 0)
        for count in (0, 2, 10**100):
            with self.subTest(count=count):
                self.assertEqual(billing.paid_count({"paid_count": count}), count)

    def test_corrupt_count_is_not_normalized_to_valid_progress(self):
        for raw in INVALID_COUNTS:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                billing.paid_count({"paid_count": raw})

    def test_corrupt_count_blocks_monthly_and_installment_charges(self):
        for kind, total in (("monthly", 0), ("installment", 6)):
            for raw in INVALID_COUNTS:
                with self.subTest(kind=kind, raw=raw):
                    item = _item(billing_type=kind, installments=total, paid_count=raw)
                    before = dict(item)
                    self.assertFalse(billing.is_active(item))
                    self.assertFalse(billing.due_today(item, TODAY))
                    with self.assertRaises(ValueError):
                        billing.apply_charge(item, TODAY)
                    self.assertEqual(item, before)

    def test_corrupt_count_is_diagnosed(self):
        with self.assertLogs(billing.__name__, level="WARNING"):
            self.assertFalse(billing.is_active(_item(paid_count=True)))

    def test_valid_installment_finishes_and_stays_stopped(self):
        item = _item(paid_count=5)
        self.assertTrue(billing.due_today(item, TODAY))
        summary = billing.apply_charge(item, TODAY)
        self.assertEqual(summary["amount"], 15.0)
        self.assertEqual(summary["nth"], 6)
        self.assertEqual(item["last_charged_on"], TODAY.isoformat())
        self.assertFalse(item["billing_active"])
        self.assertEqual(billing.remaining(item), 0)
        self.assertFalse(billing.due_today(item, date(2026, 12, 29)))

    def test_missing_monthly_count_starts_from_zero(self):
        item = _item(billing_type="monthly", installments=0)
        del item["paid_count"]
        self.assertTrue(billing.due_today(item, TODAY))
        self.assertEqual(billing.apply_charge(item, TODAY)["nth"], 1)
        self.assertTrue(billing.is_active(item))
        self.assertIsNone(billing.remaining(item))

