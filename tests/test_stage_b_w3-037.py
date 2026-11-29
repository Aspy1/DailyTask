"""Regression cases for prompt amounts and habit schedule descriptions."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from src.services.ai_prompts import expense_prompt, habit_list


@pytest.mark.parametrize(("amount", "expected"), [
    (12.34, "12.34"), (0.01, "0.01"), (12.35, "12.35"),
    (12.3, "12.30"), (0, "0.00"), (9.994, "9.99"), (9.996, "10.00"),
])
def test_expense_prompt_preserves_cent_precision(amount, expected) -> None:
    expenses = SimpleNamespace(
        records=[{"id": "e_001", "date": "2026-11-29", "category": "food",
                  "amount": amount, "note": "Lunch"}],
        categories=[{"id": "food", "name": "Food"}],
    )

    assert expense_prompt(expenses) == f"  [e_001] 2026-11-29 Food ¥{expected} Lunch"


@pytest.mark.parametrize(("schedule", "expected"), [
    ({"type": "monthly", "value": 15}, "每月15次"),
    ({"type": "monthly"}, "每月4次"),
    ({"type": "daily", "times_per_day": 1}, "每日"),
    ({"type": "daily", "times_per_day": 3}, "每日3次"),
    ({"type": "daily", "value": 5}, "每日"),
    ({"type": "interval", "value": 1, "unit": "day"}, "每日"),
    ({"type": "interval", "value": 3, "unit": "day"}, "每3天"),
    ({"type": "unknown", "value": 8}, "每日"),
    ({}, "每日"),
])
def test_habit_prompt_uses_model_schedule_semantics(schedule, expected) -> None:
    habit = {"id": "h_001", "name": "Walk", "schedule": schedule}
    dm = SimpleNamespace(habits=SimpleNamespace(habits=[habit]))
    before = deepcopy(habit)

    assert habit_list(dm) == f"  [h_001] Walk ({expected})"
    assert habit == before


@pytest.mark.parametrize("days", [
    [5, 1, 3], [0, 8, -1, 5, 3, 1], [5, "bad", 3, None, True, 1, 1.0],
])
def test_weekly_prompt_filters_invalid_days_before_sorting(days) -> None:
    habit = {"id": "h_001", "name": "Walk", "schedule": {"type": "weekly", "days": days}}
    dm = SimpleNamespace(habits=SimpleNamespace(habits=[habit]))
    expected_dm = SimpleNamespace(habits=SimpleNamespace(habits=[{
        **habit, "schedule": {"type": "weekly", "days": [1, 3, 5]},
    }]))
    before = deepcopy(days)

    rendered = habit_list(dm)

    assert rendered == habit_list(expected_dm)
    assert rendered.index("一") < rendered.index("三") < rendered.index("五")
    assert "日" not in rendered and "bad" not in rendered
    assert days == before


@pytest.mark.parametrize("days", [[], [0, 8, -1, "bad", None, True]])
def test_weekly_prompt_without_valid_days_never_wraps_to_sunday(days) -> None:
    dm = SimpleNamespace(habits=SimpleNamespace(habits=[{
        "id": "h_001", "name": "Walk", "schedule": {"type": "weekly", "days": days},
    }]))

    rendered = habit_list(dm)

    assert "h_001" in rendered and "Walk" in rendered
    assert "日" not in rendered and "bad" not in rendered


def test_habit_prompt_preserves_identity_reminder_and_postponement() -> None:
    dm = SimpleNamespace(habits=SimpleNamespace(habits=[{
        "id": "h_001", "name": "Walk", "schedule": {"type": "monthly", "value": 2},
        "reminder_time": "20:00", "postpone_until": "2026-12-01T09:30:00",
    }]))

    assert habit_list(dm) == "  [h_001] Walk (每月2次 20:00) [推迟至2026-12-01]"


def test_empty_habit_prompt_is_unchanged() -> None:
    dm = SimpleNamespace(habits=SimpleNamespace(habits=[]))

    assert habit_list(dm) == "  （无习惯）"
