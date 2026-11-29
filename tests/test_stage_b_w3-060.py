# ruff: noqa: ANN201
"""w3-060 regressions; behavioral tests await host verification."""

import logging
from datetime import date
from math import isfinite
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.models import course, semester_paths, semester_registry
from src.models.base import DataCorrupted, Unreadable
from src.services import budget, finance, hints

TODAY = date(2026, 10, 15)
INVALID_AMOUNTS = [
    None, "", "bad", [], {}, True, False,
    "nan", "inf", "-inf", float("nan"), float("inf"), float("-inf"), 10 ** 400,
]


@pytest.mark.parametrize("amount", INVALID_AMOUNTS)
def test_budget_skips_invalid_amounts_without_losing_valid_records(amount):
    records = [
        {"date": "2026-10-01", "amount": 10},
        {"date": "2026-10-15", "amount": amount},
        {"date": "2026-10-31", "amount": "20.5"},
        {"date": "2026-10-15", "amount": -2.5},
        {"date": "2026-11-01", "amount": 999},
    ]
    assert budget._spent_between(records, "2026-10-01", "2026-10-31") == 28


@pytest.mark.parametrize("day", ["2026-02-29", "2026-02-30", "2026-02-2x", "bad", None])
def test_budget_validates_dates_before_interval_comparison(day):
    records = [{"date": "2026-02-28", "amount": 5}, {"date": day, "amount": 999}]
    assert budget._spent_between(records, "2026-02-01", "2026-03-01") == 5


def test_budget_preserves_timestamp_records_zero_and_refunds():
    records = [
        {"date": "2026-10-15T09:00:00", "amount": "12.5"},
        {"date": TODAY, "amount": -2.5},
        {"date": "2026-10-15", "amount": 0},
    ]
    assert budget._spent_between(records, "2026-10-15", "2026-10-15") == 10


def test_budget_history_and_totals_use_the_same_valid_records():
    records = [
        {"date": "2026-10-10", "amount": 10},
        {"date": "2026-10-15", "amount": 20},
        {"date": "2026-00-01", "amount": 999},
        {"date": "2026-09-01", "amount": "bad"},
        {"date": "2026-09-02", "amount": float("nan")},
    ]
    result = budget.forecast(records, today=TODAY)
    assert result["spent"] == 30
    assert result["history_days"] == 6
    assert result["daily"] == 5
    assert result["projected"] == 115


@pytest.mark.parametrize("value, expected", [(None, 0), (0, 0), ("0", 0), (-12.5, -12.5), ("3.5", 3.5)])
def test_finance_defaults_and_valid_numbers_need_no_warning(caplog, value, expected):
    with caplog.at_level(logging.WARNING, logger=finance.__name__):
        assert finance._number(value) == expected
    assert not caplog.records


@pytest.mark.parametrize("value", [value for value in INVALID_AMOUNTS if value is not None])
def test_finance_invalid_display_values_are_finite_and_diagnosed(caplog, value):
    with caplog.at_level(logging.WARNING, logger=finance.__name__):
        result = finance._number(value)
    assert result == 0
    assert isfinite(result)
    assert any(record.name == finance.__name__ and record.levelno == logging.WARNING
               for record in caplog.records)


@pytest.mark.parametrize("amount", INVALID_AMOUNTS)
def test_finance_invalid_expenses_do_not_become_zero_spend_basis_months(amount, caplog):
    records = [{"date": "2026-09-01", "amount": amount},
               {"date": "2026-10-01", "amount": 12.5}]
    with caplog.at_level(logging.WARNING, logger=finance.__name__):
        assert finance.monthly_totals(records) == {"2026-10": 12.5}
        result = finance.summary(records, today=TODAY)
    assert result["basis_months"] == 0
    assert result["projected"] == 12.5
    assert caplog.records


def test_finance_explicit_zero_month_and_refunds_remain_valid():
    records = [{"date": "2026-09-01", "amount": 0},
               {"date": "2026-10-01", "amount": 10},
               {"date": "2026-10-02", "amount": -2.5}]
    assert finance.monthly_totals(records) == {"2026-09": 0, "2026-10": 7.5}
    assert finance.summary(records, today=TODAY)["basis_months"] == 1


@pytest.mark.parametrize("field", ["monthly_income", "fixed_expenses", "balance"])
@pytest.mark.parametrize("value", ["bad", "nan", "inf", "-inf", 10 ** 400])
def test_finance_summary_cannot_leak_invalid_setting_numbers(field, value, caplog):
    with caplog.at_level(logging.WARNING, logger=finance.__name__):
        result = finance.summary([], {field: value}, today=TODAY)
    assert all(isfinite(value) for value in result.values())
    assert caplog.records


@pytest.fixture
def course_doubles(monkeypatch):
    registry = Mock(return_value=object())
    query = Mock(return_value=[{"id": "course-1"}])
    factory = Mock(return_value=SimpleNamespace(get_courses_for_date=query))
    monkeypatch.setattr(semester_registry, "SemesterRegistry", registry)
    monkeypatch.setattr(course, "CourseModel", factory)
    monkeypatch.setattr(semester_paths, "resolve", lambda root, name: root / name)
    return {"registry": registry, "model": factory, "query": query}


@pytest.mark.parametrize("stage", ["registry", "model", "query"])
@pytest.mark.parametrize("error_type", [OSError, DataCorrupted, Unreadable])
def test_course_read_errors_return_empty_with_visible_diagnostics(
    sandbox, course_doubles, caplog, stage, error_type,
):
    failure = error_type("unavailable")
    course_doubles[stage].side_effect = failure
    with caplog.at_level(logging.WARNING, logger=hints.__name__):
        assert hints._courses_today(sandbox, TODAY) == []
    record = next(record for record in caplog.records if record.name == hints.__name__)
    assert record.levelno == logging.WARNING
    assert record.exc_info[1] is failure


@pytest.mark.parametrize("stage", ["registry", "model", "query"])
@pytest.mark.parametrize("error_type", [TypeError, RuntimeError])
def test_course_implementation_errors_propagate(sandbox, course_doubles, stage, error_type):
    failure = error_type("implementation defect")
    course_doubles[stage].side_effect = failure
    with pytest.raises(error_type) as caught:
        hints._courses_today(sandbox, TODAY)
    assert caught.value is failure


def test_course_lookup_preserves_query_and_sandbox_paths(sandbox, course_doubles):
    assert hints._courses_today(sandbox, TODAY) == [{"id": "course-1"}]
    course_doubles["registry"].assert_called_once_with(sandbox / "semesters.json")
    course_doubles["model"].assert_called_once_with(
        sandbox / "courses.json", course_doubles["registry"].return_value,
    )
    course_doubles["query"].assert_called_once_with(TODAY)
