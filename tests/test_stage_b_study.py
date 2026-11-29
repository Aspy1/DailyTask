# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Study boundary regressions; behavior tests await host verification."""

import copy
from datetime import date, timedelta

import pytest

from src.models.study import MAX_MOCK_HISTORY, MAX_TREND_DAYS, REVIEW_INTERVALS, StudyModel


@pytest.fixture
def model(sandbox) -> StudyModel:
    return StudyModel(sandbox / "study.json")


@pytest.mark.parametrize("days", [0, -1, MAX_TREND_DAYS + 1, "2", 2.5, None, True])
def test_daily_minutes_rejects_invalid_days(model, days) -> None:
    with pytest.raises(ValueError, match="days"):
        model.daily_minutes(days, date(2027, 6, 1))


def test_daily_minutes_rejects_range_before_date_min(model) -> None:
    with pytest.raises(ValueError, match="days"):
        model.daily_minutes(2, date.min)


def test_daily_minutes_keeps_chronology_and_zero_days(model) -> None:
    start = date(2027, 6, 1)
    end = start + timedelta(days=2)
    model.add_session("math", 60, day=start)
    model.add_session("math", 30, day=end)
    assert model.daily_minutes(3, end) == {
        start.isoformat(): 60,
        (start + timedelta(days=1)).isoformat(): 0,
        end.isoformat(): 30,
    }


def test_daily_minutes_accepts_maximum_at_date_min_boundary(model) -> None:
    end = date.min + timedelta(days=MAX_TREND_DAYS - 1)
    result = model.daily_minutes(MAX_TREND_DAYS, end)
    assert len(result) == MAX_TREND_DAYS
    assert next(iter(result)) == date.min.isoformat()
    assert list(result)[-1] == end.isoformat()


@pytest.mark.parametrize("offsets,query_offset,expected", [
    ([], 0, 0), ([0], 0, 1), ([0], 1, 1), ([0, 1], 1, 2),
])
def test_study_streak_stops_at_date_min(model, offsets, query_offset, expected) -> None:
    model.set_daily_goal(60)
    for offset in offsets:
        model.add_session("math", 60, day=date.min + timedelta(days=offset))
    assert model.study_streak(date.min + timedelta(days=query_offset)) == expected


@pytest.mark.parametrize("field,value", [
    ("stage", -100), ("stage", -1), ("stage", len(REVIEW_INTERVALS)),
    ("stage", 100), ("stage", "bad"), ("stage", 1.5), ("stage", True),
    ("reviewed_count", "bad"), ("reviewed_count", -1),
    ("reviewed_count", 1.5), ("reviewed_count", False), ("reviewed_count", None),
])
def test_review_rejects_invalid_progress_without_mutating(model, field, value) -> None:
    mid = model.add_mistake("math", "limits", day=date(2027, 6, 1))
    model.mistakes[0][field] = value
    before = copy.deepcopy(model.data)
    with pytest.raises(ValueError, match=field):
        model.review_mistake(mid, date(2027, 6, 2))
    assert model.data == before


def test_review_date_overflow_does_not_partially_update(model) -> None:
    mid = model.add_mistake("math", "limits", day=date(2027, 6, 1))
    before = copy.deepcopy(model.data)
    with pytest.raises(OverflowError):
        model.review_mistake(mid, date.max)
    assert model.data == before


def test_review_last_stage_can_complete_at_date_max(model) -> None:
    mid = model.add_mistake("math", "limits", day=date(2027, 6, 1))
    mistake = model.mistakes[0]
    mistake.update(stage=len(REVIEW_INTERVALS) - 1, reviewed_count=5)
    assert model.review_mistake(mid, date.max) is mistake
    assert mistake["mastered"] is True
    assert mistake["next_review"] is None
    assert mistake["stage"] == len(REVIEW_INTERVALS)
    assert mistake["reviewed_count"] == 6
    assert mistake["interval_days"] == REVIEW_INTERVALS[-1]


@pytest.mark.parametrize("field,value", [
    ("score", float("nan")), ("score", float("inf")), ("score", float("-inf")),
    ("score", -1), ("score", 151), ("score", "bad"),
    ("full_score", float("nan")), ("full_score", float("inf")),
    ("full_score", float("-inf")), ("full_score", -1), ("full_score", 0),
    ("duration_minutes", -1), ("duration_minutes", 1441),
    ("duration_minutes", 1.5), ("duration_minutes", float("nan")),
    ("duration_minutes", float("inf")), ("duration_minutes", "bad"),
    ("duration_minutes", True),
])
@pytest.mark.parametrize("missing_mocks", [False, True])
def test_add_mock_rejects_invalid_values_without_mutating(model, field, value, missing_mocks) -> None:
    if missing_mocks:
        model.data.pop("mocks")
    before = copy.deepcopy(model.data)
    values = {"score": 100, "full_score": 150, "duration_minutes": 180, field: value}
    with pytest.raises(ValueError):
        model.add_mock("math", day=date(2027, 6, 1), **values)
    assert model.data == before


@pytest.mark.parametrize("score,duration", [(0, 0), (150, 1440)])
def test_add_mock_accepts_score_and_duration_boundaries(model, score, duration) -> None:
    kid = model.add_mock("math", score, duration_minutes=duration, day=date(2027, 6, 1))
    record = model.mocks[-1]
    assert record["id"] == kid
    assert record["score"] == score
    assert record["full_score"] == 150
    assert record["duration_minutes"] == duration


def test_add_mock_invalid_date_does_not_create_missing_collection(model) -> None:
    model.data.pop("mocks")
    before = copy.deepcopy(model.data)
    with pytest.raises(ValueError):
        model.add_mock("math", 100, day="2027-02-30")
    assert model.data == before


@pytest.mark.parametrize("limit", [-1, MAX_MOCK_HISTORY + 1, "1", 1.0, None, True, False])
def test_mock_history_rejects_invalid_limits(model, limit) -> None:
    with pytest.raises(ValueError, match="limit"):
        model.mock_history(limit=limit)


@pytest.mark.parametrize("limit,expected", [
    (0, []), (1, [120]), (2, [95, 120]), (10, [95, 120]),
    (MAX_MOCK_HISTORY, [95, 120]),
])
def test_mock_history_limits_sorted_subject_records(model, limit, expected) -> None:
    model.add_mock("math", 120, day=date(2027, 6, 21))
    model.add_mock("english", 100, day=date(2027, 6, 14))
    model.add_mock("math", 95, day=date(2027, 6, 7))
    before = copy.deepcopy(model.data)
    assert [record["score"] for record in model.mock_history("math", limit)] == expected
    assert model.data == before
