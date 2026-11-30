# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Daily-log boundary regressions; execution awaits the host environment."""

from copy import deepcopy

import pytest

from src.models.daily_log import LIFE, STUDY, DailyLogModel, plan_category


@pytest.mark.parametrize("category", ["bogus", "", None, [], "STUDY"])
def test_invalid_plan_category_keeps_existing_override(sandbox, category) -> None:
    model = DailyLogModel(sandbox / "daily_logs.json")
    day = "2026-11-28"
    model.add_plan({"title": "synthetic plan", "category": LIFE}, day)
    before = deepcopy(model._data)

    assert model.set_plan_category(day, 0, category) is False
    assert model._data == before
    assert plan_category(model.get_plans(day)[0]) == LIFE


@pytest.mark.parametrize(
    ("plan", "category"),
    [({"title": "synthetic plan"}, STUDY),
     ({"title": "synthetic course", "type": "course"}, LIFE)],
)
def test_valid_plan_category_overrides_inference(sandbox, plan, category) -> None:
    model = DailyLogModel(sandbox / "daily_logs.json")
    day = "2026-11-28"
    model.add_plan(plan, day)

    assert model.set_plan_category(day, 0, category) is True
    assert plan_category(model.get_plans(day)[0]) == category


def test_get_log_defaults_to_logical_schedule_date(sandbox, monkeypatch) -> None:
    from datetime import date

    from src.models import daily_log as daily_log_module

    monkeypatch.setattr(daily_log_module, "schedule_date", lambda: date(2026, 11, 30))
    model = DailyLogModel(sandbox / "daily_logs.json")
    model.set_log("2026-11-30", {"note": "late night belongs to the logical day"})
    assert model.get_log()["note"].startswith("late night")
