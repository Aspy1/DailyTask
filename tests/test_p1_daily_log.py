"""P1：daily_log 的业务日、金额与提醒输入边界。"""

import math
from datetime import date, datetime, timedelta

import pytest

from src.models import daily_log
from src.models.daily_log import DailyLogModel


def _model(tmp_path) -> DailyLogModel:
    return DailyLogModel(tmp_path / "daily_logs.json")


def test_plan_and_saving_defaults_use_the_business_day(tmp_path, monkeypatch) -> None:
    model = _model(tmp_path)
    business_day = date(2026, 12, 1)
    monkeypatch.setattr(daily_log, "schedule_date", lambda: business_day)

    model.add_plan({"title": "夜间任务"})
    model.add_saving(10, "夜间存钱")

    assert "2026-12-01" in model._data["plans"]
    assert "2026-12-01" in model._data["savings"]
    assert model.get_plans() == model.get_plans("2026-12-01")
    assert model.today_savings_total() == 10


def test_repeated_completion_keeps_the_first_completed_at(tmp_path, monkeypatch) -> None:
    model = _model(tmp_path)
    model.add_plan({"title": "task"}, "2026-12-01")
    monkeypatch.setattr(daily_log, "schedule_date", lambda: date(2026, 12, 1))
    assert model.set_plan_done("2026-12-01", 0, True)

    monkeypatch.setattr(daily_log, "schedule_date", lambda: date(2026, 12, 2))
    assert model.set_plan_done("2026-12-01", 0, True)

    assert model.get_plans("2026-12-01")[0]["completed_at"] == "2026-12-01"


def test_add_saving_rejects_non_positive_and_non_finite(tmp_path) -> None:
    model = _model(tmp_path)

    for bad in (0, -1, float("nan"), float("inf"), True, "x"):
        with pytest.raises((TypeError, ValueError)):
            model.add_saving(bad)
    assert model.get_savings() == []


def test_add_reminder_validates_fields_and_future_time(tmp_path) -> None:
    model = _model(tmp_path)
    future = (datetime.now() + timedelta(days=1)).isoformat()
    past = (datetime.now() - timedelta(minutes=1)).isoformat()

    for args in (
        ("", "name", "2026-12-01", future),
        ("plan", " ", "2026-12-01", future),
        ("plan", "name", "not-a-date", future),
        ("plan", "name", "2026-12-01", "not-a-time"),
        ("plan", "name", "2026-12-01", past),
    ):
        with pytest.raises(ValueError):
            model.add_reminder(*args)
    assert model.get_reminders() == []

    assert model.add_reminder("plan", "name", "2026-12-01", future).startswith("rem_")


def test_delete_reminder_ignores_malformed_entries(tmp_path) -> None:
    model = _model(tmp_path)
    model._data["reminders"] = ["bad", {"id": "rem_0001"}, {"id": "rem_0002"}]

    assert model.delete_reminder("rem_0002") is True
    assert model._data["reminders"] == ["bad", {"id": "rem_0001"}]


def test_month_total_validates_month_and_skips_malformed_dates(tmp_path) -> None:
    model = _model(tmp_path)
    model._data["savings"] = {
        "2026-11-30": [{"amount": 5}],
        "2026-12-01": [{"amount": 7}],
        "2026-12-malformed": [{"amount": 100}],
    }

    assert model.month_savings_total(2026, 12) == 7
    with pytest.raises(ValueError):
        model.month_savings_total(2026, 0)
    with pytest.raises(ValueError):
        model.month_savings_total(2026, 13)


def test_month_total_uses_one_date_snapshot(tmp_path, monkeypatch) -> None:
    model = _model(tmp_path)
    model._data["savings"] = {"2026-12-01": [{"amount": 3}]}
    calls: list[int] = []

    class _FlakyDate(date):
        @classmethod
        def today(cls):
            calls.append(1)
            return date(2026, 12, 31) if len(calls) == 1 else date(2027, 1, 1)

    monkeypatch.setattr(daily_log, "date", _FlakyDate)

    assert model.month_savings_total() == 3


def test_saving_total_ignores_non_finite_values(tmp_path) -> None:
    model = _model(tmp_path)
    model._data["savings"] = {"2026-12-01": [
        {"amount": "2.5"}, {"amount": None}, {"amount": math.inf}, {"amount": 1},
    ]}

    assert model.month_savings_total(2026, 12) == 3.5
