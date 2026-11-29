"""Regression coverage for the w3-055 metric identity fix."""

import unittest

from scripts import perf_sqlite_decision as decision


class MetricIdentityTests(unittest.TestCase):
    """A canonical operation key must identify at most one measurement."""

    def test_repeated_measurement_is_rejected(self) -> None:
        key = decision.BUDGETS[0][1]
        row = {"label": f"{key}·JSON", "p95_improvement_pct": 100.0}

        with self.assertRaisesRegex(ValueError, "Duplicate metric"):
            decision.decide([row, dict(row)])

    def test_conflicting_suffixes_are_rejected_in_either_order(self) -> None:
        key = decision.BUDGETS[0][1]
        passing = {"label": f"{key}·JSON", "p95_improvement_pct": 100.0}
        failing = {"label": f"{key}·SQLite", "p95_improvement_pct": -100.0}

        for rows in ([passing, failing], [failing, passing]):
            with self.subTest(first=rows[0]["label"]):  # noqa: SIM117
                with self.assertRaisesRegex(ValueError, "Duplicate metric"):
                    decision.decide(rows)

    def test_unique_metrics_keep_existing_verdict_contract(self) -> None:
        rows = [{"label": f"{key}·JSON", "p95_improvement_pct": minimum}
                for _label, key, minimum, _note in decision.BUDGETS]

        verdict = decision.decide(rows)

        self.assertTrue(verdict["full_switch_approved"])
        self.assertTrue(verdict["write_only_approved"])
        self.assertEqual(verdict["passed"], verdict["total"])
        missing = decision.decide(rows[:-1])
        self.assertFalse(missing["full_switch_approved"])
        self.assertFalse(missing["results"][-1]["pass"])
        self.assertIn("budget_pct", missing["results"][-1])
        self.assertIsNone(missing["results"][-1]["improvement_pct"])
