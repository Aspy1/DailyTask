"""考研备考模型：学习统计 / 错题间隔复习 / 模考 / 目标倒计时。

全部用固定日期，避免测试依赖真实时钟。
"""

from datetime import date, timedelta

import pytest

from src.models.study import StudyModel


def _model(tmp_path) -> StudyModel:
    return StudyModel(tmp_path / "study.json")


def test_defaults_and_subjects(tmp_path, monkeypatch) -> None:
    class FixedDate(date):
        @classmethod
        def today(cls) -> date:
            return cls(2027, 6, 1)

    monkeypatch.setattr("src.models.study.date", FixedDate)
    model = _model(tmp_path)
    subject_ids = [s["id"] for s in model.subjects]
    assert len(subject_ids) == 4
    assert len(subject_ids) == len(set(subject_ids))
    assert set(subject_ids) == {"math", "english", "politics", "cs408"}

    target = date.fromisoformat(model.target_date)
    assert target == date(2027, 12, 25)
    day = date(2027, 6, 1)
    assert model.countdown(day) == (target - day).days


@pytest.mark.parametrize(
    "monday", [date(2027, 6, 7), date(2027, 5, 31)],
    ids=["within-month", "across-month"],
)
def test_sessions_today_and_week(tmp_path, monday: date) -> None:
    model = _model(tmp_path)
    model.add_session("数学一", 90, day=monday)
    model.add_session("math", 30, day=monday)
    model.add_session("408", 60, day=monday + timedelta(days=1))
    # 相邻周记录不能串入本周；本周日记录必须计入。
    model.add_session("math", 45, day=monday - timedelta(days=1))
    model.add_session("408", 75, day=monday + timedelta(days=7))
    model.add_session("english", 40, day=monday + timedelta(days=6))

    assert model.minutes_on(monday) == 120
    assert model.minutes_on(monday, "math") == 120
    for offset in range(7):
        day = monday + timedelta(days=offset)
        assert model.week_minutes(day) == 220
        assert model.week_by_subject(day) == {
            "math": 120, "english": 40, "politics": 0, "cs408": 60}

    # 滚动七日窗口跨周时应保留前周日，而不是强制按自然周截断。
    series = model.daily_minutes(7, monday + timedelta(days=1))
    assert list(series.items()) == [
        ((monday + timedelta(days=offset)).isoformat(), minutes)
        for offset, minutes in enumerate((0, 0, 0, 0, 45, 120, 60), start=-5)
    ]
    series = model.daily_minutes(7, monday + timedelta(days=6))
    assert list(series.items()) == [
        ((monday + timedelta(days=offset)).isoformat(), minutes)
        for offset, minutes in enumerate((120, 60, 0, 0, 0, 0, 40))
    ]


@pytest.mark.parametrize("break_minutes", [0, 59], ids=["missing-day", "below-goal"])
def test_streak_counts_consecutive_goal_days(tmp_path, break_minutes: int) -> None:
    model = _model(tmp_path)
    model.set_daily_goal(60)
    day = date(2027, 6, 1)
    for offset in range(3):
        model.add_session("math", 60, day=day + timedelta(days=offset))
    assert model.study_streak(day + timedelta(days=2)) == 3

    break_day = day + timedelta(days=3)
    if break_minutes:
        model.add_session("math", break_minutes, day=break_day)
    # 今天无记录或只有 59 分钟，均从昨天往前数。
    assert model.study_streak(break_day) == 3
    # 连续两天未达标后，不能跳过断点累计更早的达标记录。
    assert model.study_streak(break_day + timedelta(days=1)) == 0

    model.add_session("math", 60, day=break_day + timedelta(days=1))
    assert model.study_streak(break_day + timedelta(days=1)) == 1
    model.add_session("math", 60, day=break_day + timedelta(days=2))
    assert model.study_streak(break_day + timedelta(days=2)) == 2
    assert model.study_streak(break_day + timedelta(days=3)) == 2


def test_mistake_review_ladder_reaches_mastered(tmp_path) -> None:
    model = _model(tmp_path)
    start = date(2027, 6, 1)
    mid = model.add_mistake("408", "页面置换", day=start)
    # 独立于生产常量的契约阶梯；后续复习日期只由这些期望间隔推进。
    expected_intervals = (1, 2, 4, 7, 15, 30)
    mistake = next(m for m in model.mistakes if m["id"] == mid)
    assert mistake["next_review"] == (start + timedelta(days=1)).isoformat()
    assert mistake["stage"] == 0
    assert mistake["interval_days"] == 1
    assert mistake["reviewed_count"] == 0
    assert mistake["mastered"] is False

    cursor = start
    for expected_stage, interval_days in enumerate(expected_intervals, start=1):
        cursor += timedelta(days=interval_days)  # 恰好在期望到期日复习
        assert model.due_reviews(cursor - timedelta(days=1)) == []
        assert [m["id"] for m in model.due_reviews(cursor)] == [mid]
        model.review_mistake(mid, cursor)
        # 每次按 ID 重取，不依赖模型原地更新同一个字典。
        mistake = next(m for m in model.mistakes if m["id"] == mid)
        assert mistake["stage"] == expected_stage
        assert mistake["reviewed_count"] == expected_stage
        if expected_stage < len(expected_intervals):
            next_interval = expected_intervals[expected_stage]
            assert mistake["interval_days"] == next_interval
            assert mistake["next_review"] == (
                cursor + timedelta(days=next_interval)
            ).isoformat()
            assert mistake["mastered"] is False
        else:
            assert mistake["interval_days"] == 30
            assert mistake["mastered"] is True
            assert mistake["next_review"] is None

    assert model.due_reviews(cursor) == []


def test_due_reviews_includes_overdue(tmp_path) -> None:
    model = _model(tmp_path)
    day = date(2027, 6, 1)
    overdue_mid = model.add_mistake("math", "极限", day=day)
    due_mid = model.add_mistake("english", "长难句", day=day + timedelta(days=1))
    future_mid = model.add_mistake("408", "页面置换", day=day + timedelta(days=2))
    assert len({overdue_mid, due_mid, future_mid}) == 3
    assert model.due_reviews(day) == []
    # 6 月 3 日同时查询：6 月 2 日已逾期、当天恰到期、6 月 4 日未到期。
    due = model.due_reviews(day + timedelta(days=2))
    assert {m["id"] for m in due} == {overdue_mid, due_mid}


def test_master_mistake_and_open_list(tmp_path) -> None:
    model = _model(tmp_path)
    day = date(2027, 6, 1)
    due_day = day + timedelta(days=1)
    mid = model.add_mistake("english", "长难句", day=day)
    other_mid = model.add_mistake("math", "极限", day=day)
    expected_ids = {mid, other_mid}
    assert len(expected_ids) == 2
    assert {m["id"] for m in model.open_mistakes()} == expected_ids
    assert {m["id"] for m in model.due_reviews(due_day)} == expected_ids
    before = {m["id"]: m.copy() for m in model.mistakes}
    for mistake in before.values():
        assert mistake["mastered"] is False
        assert mistake["next_review"] == due_day.isoformat()

    assert model.master_mistake("missing-mistake") is False
    assert {m["id"]: m for m in model.mistakes} == before
    assert model.master_mistake(mid) is True
    # 按 ID 重取，防止删除记录或依赖同一个字典引用的实现漏检。
    records = {m["id"]: m for m in model.mistakes}
    assert set(records) == expected_ids
    assert records[mid]["mastered"] is True
    assert records[mid]["next_review"] is None
    assert records[other_mid] == before[other_mid]
    assert {m["id"] for m in model.open_mistakes()} == {other_mid}
    assert {m["id"] for m in model.due_reviews(due_day)} == {other_mid}

    assert model.save() is True
    reloaded = _model(tmp_path)
    assert reloaded.mistakes == model.mistakes
    persisted = {m["id"]: m for m in reloaded.mistakes}
    assert set(persisted) == expected_ids
    assert persisted[mid]["mastered"] is True
    assert persisted[mid]["next_review"] is None
    assert persisted[other_mid] == before[other_mid]
    assert {m["id"] for m in reloaded.open_mistakes()} == {other_mid}
    assert {m["id"] for m in reloaded.due_reviews(due_day)} == {other_mid}


def test_mocks_latest_and_history(tmp_path) -> None:
    model = _model(tmp_path)
    # 同科倒序录入，最后加入跨科的中间日期，避免查询依赖录入顺序。
    model.add_mock("math", 120, day=date(2027, 6, 21))
    model.add_mock("math", 95, day=date(2027, 6, 7))
    model.add_mock("408", 100, full_score=150, day=date(2027, 6, 14))

    latest = model.latest_mock("math")
    assert latest is not None
    assert (latest["date"], latest["score"]) == ("2027-06-21", 120)
    assert [(m["date"], m["score"]) for m in model.mock_history("math")] == [
        ("2027-06-07", 95),
        ("2027-06-21", 120),
    ]
    latest_overall = model.latest_mock()
    assert latest_overall is not None
    assert (
        latest_overall["subject"], latest_overall["date"], latest_overall["score"]
    ) == ("math", "2027-06-21", 120)
    cs_mock = model.latest_mock("408")
    assert cs_mock is not None
    assert cs_mock["full_score"] == 150


def test_summary_and_countdown(sandbox) -> None:
    model = _model(sandbox)
    model.set_target("2027-12-25")
    model.set_daily_goal(200)
    day = date(2027, 6, 1)
    # 同周前一天的记录只计入周汇总，且不影响当天连续达标断言。
    model.add_session("english", 60, day=day - timedelta(days=1))
    model.add_session("math", 100, day=day)
    model.add_session("cs408", 100, day=day)
    mid = model.add_mistake("math", "极限", day=day)
    model.add_mock("math", 110, day=day)

    summary = model.summary(day)
    assert summary["days_left"] == (date(2027, 12, 25) - day).days
    assert summary["today_minutes"] == 200
    assert summary["week_minutes"] == 260
    assert summary["due_count"] == 0
    assert summary["due_reviews"] == []
    assert summary["latest_mock"]["score"] == 110
    assert summary["streak"] == 1

    next_day = model.summary(day + timedelta(days=1))
    assert next_day["today_minutes"] == 0
    assert next_day["week_minutes"] == 260
    assert next_day["due_count"] == 1
    assert [m["id"] for m in next_day["due_reviews"]] == [mid]
