"""同一时段两门课（选修过多 / 重修）的检测与呈现。

**回归背景**：周视图原来用 `setCellWidget` 直接放课程块 —— 同一格的第二门课
**静默覆盖**第一门，课表看起来"只有一门课"，用户不知道撞课了、也就想不到请假。
"""

from datetime import date, timedelta

import pytest
from PySide6.QtWidgets import QLabel

from src.models.course import schedule_date
from src.models.course_rules import conflicts_by_cell, find_conflicts, slots_of
from src.services.data_manager import DataManager


def _course(name: str, day: int = 1, start: int = 1, end: int = 1,
            weeks: tuple[int, int] = (1, 16), parity: str = "all",
            excluded: tuple[int, ...] = ()) -> dict:
    return {"id": name, "name": name, "day_of_week": day,
            "time_slots": [{"start": start, "end": end, "location": f"{name}楼"}],
            "weeks": {"start": weeks[0], "end": weeks[1]},
            "week_parity": parity, "excluded_weeks": list(excluded)}


def _monday() -> date:
    today = schedule_date()
    return today - timedelta(days=today.isoweekday() - 1)


def _dm_with_semester(tmp_path) -> DataManager:
    dm = DataManager(tmp_path)
    dm.courses._data["semesters"] = [{
        "id": "s", "name": "本学期", "start_date": _monday().isoformat(),
        "total_weeks": 16, "period_count": 5, "exam_weeks": 1}]
    dm.courses._data["current_semester"] = "s"
    return dm


# ── 纯规则 ──────────────────────────────────────────────────

def test_slots_of_expands_closed_interval() -> None:
    """`end` 是闭区间：单节连堂 `start == end` 占 1 节；1-2 连堂占 2 节。"""
    assert slots_of(_course("A", start=1, end=1)) == [1]
    assert slots_of(_course("A", start=1, end=2)) == [1, 2]

    course = _course("A")
    course["time_slots"] = [{"start": 4, "end": 5}, {"start": 1, "end": 2}]
    assert slots_of(course) == [4, 5, 1, 2]
    course["time_slots"] = [{"start": 1, "end": 3}, {"start": 2, "end": 4}]
    assert slots_of(course) == [1, 2, 3, 2, 3, 4]


def test_no_conflict_for_different_slots_or_days() -> None:
    courses = [_course("A", day=1, start=1, end=1), _course("B", day=1, start=2, end=2)]
    assert find_conflicts(courses, 1, 5) == []
    courses = [_course("A", day=1, start=1, end=1), _course("B", day=2, start=1, end=1)]
    assert find_conflicts(courses, 1, 5) == []


def test_conflict_when_two_courses_share_a_slot() -> None:
    conflicts = find_conflicts([_course("选修A"), _course("重修B")], 1, 5)
    assert len(conflicts) == 1
    assert (conflicts[0]["day"], conflicts[0]["slot"]) == (1, 1)
    assert {c["name"] for c in conflicts[0]["courses"]} == {"选修A", "重修B"}
    assert len(conflicts[0]["courses"]) == 2
    assert sorted(c["id"] for c in conflicts[0]["courses"]) == ["选修A", "重修B"]

    same_name = [_course("course-a"), _course("course-b")]
    for course in same_name:
        course["name"] = "同名课程"
    conflicts = find_conflicts(same_name, 1, 5)
    assert len(conflicts) == 1
    assert (conflicts[0]["day"], conflicts[0]["slot"]) == (1, 1)
    assert len(conflicts[0]["courses"]) == 2
    assert sorted(c["id"] for c in conflicts[0]["courses"]) == ["course-a", "course-b"]


def test_multi_period_overlap_is_detected_per_slot() -> None:
    """A 占 1-2 节、B 只占第 2 节 → 第 2 节冲突。"""
    cells = conflicts_by_cell([_course("A", start=1, end=2), _course("B", start=2, end=2)], 1, 5)
    assert set(cells) == {(1, 2)}
    assert len(cells[(1, 2)]) == 2
    assert sorted(c["id"] for c in cells[(1, 2)]) == ["A", "B"]

    cells = conflicts_by_cell([_course("A", start=1, end=4), _course("B", start=2, end=5)], 1, 5)
    assert set(cells) == {(1, 2), (1, 3), (1, 4)}
    for courses in cells.values():
        assert len(courses) == 2
        assert sorted(c["id"] for c in courses) == ["A", "B"]


def test_week_range_and_parity_separate_courses() -> None:
    """周次范围不同 / 单双周不同 → 不算冲突。"""
    a = _course("A", weeks=(1, 8))
    b = _course("B", weeks=(9, 16))
    assert find_conflicts([a, b], 1, 5) == []
    assert find_conflicts([a, b], 8, 5) == []
    assert find_conflicts([a, b], 9, 5) == []

    odd = _course("A", parity="odd")
    even = _course("B", parity="even")
    assert find_conflicts([odd, even], 3, 5) == []
    assert find_conflicts([odd, even], 4, 5) == []


@pytest.mark.parametrize(("week", "active", "inactive"), [
    (8, _course("A", weeks=(1, 8)), _course("B", weeks=(9, 16))),
    (9, _course("B", weeks=(9, 16)), _course("A", weeks=(1, 8))),
    (3, _course("A", parity="odd"), _course("B", parity="even")),
    (4, _course("B", parity="even"), _course("A", parity="odd")),
])
def test_active_week_keeps_conflict_with_all_week_reference(week, active, inactive) -> None:
    reference = _course("reference")
    assert find_conflicts([inactive, reference], week, 5) == []
    conflicts = find_conflicts([active, reference], week, 5)
    assert len(conflicts) == 1
    assert (conflicts[0]["day"], conflicts[0]["slot"]) == (1, 1)
    assert len(conflicts[0]["courses"]) == 2
    assert {c["id"] for c in conflicts[0]["courses"]} == {active["id"], reference["id"]}


def test_excluded_week_removes_conflict() -> None:
    """把某周加入 `excluded_weeks`（= 请假那周）后，该周不再算冲突。"""
    a = _course("A")
    b = _course("B", excluded=(3,))
    assert find_conflicts([a, b], 3, 5) == []
    for week in (2, 4):
        conflicts = find_conflicts([a, b], week, 5)
        assert len(conflicts) == 1
        assert (conflicts[0]["day"], conflicts[0]["slot"]) == (1, 1)
        assert len(conflicts[0]["courses"]) == 2
        assert sorted(c["id"] for c in conflicts[0]["courses"]) == ["A", "B"]


@pytest.mark.parametrize(("start", "end", "expected_slots"), [
    (1, 1, [1]),
    (5, 5, [5]),
    (5, 6, [5]),
    (6, 6, []),
    (0, 0, []),
    (-1, -1, []),
    (0, 1, []),
    (-1, 1, []),
])
def test_slots_beyond_period_count_are_ignored(
        start: int, end: int, expected_slots: list[int]) -> None:
    """上限内的冲突保留；越界格裁剪，非正起点的整个时段忽略。"""
    courses = [_course("A", start=start, end=end), _course("B", start=start, end=end)]
    assert find_conflicts(courses, 1, 5) == [
        {"day": 1, "slot": slot, "courses": courses} for slot in expected_slots
    ]


# ── 模型 ────────────────────────────────────────────────────

@pytest.mark.parametrize(("frozen_date", "expected_week"), [
    (date(2026, 3, 18), 3),
    (date(2026, 3, 25), 4),
    (date(2026, 4, 1), 5),
])
def test_model_find_conflicts_uses_current_week(
        tmp_path, monkeypatch, frozen_date: date, expected_week: int) -> None:
    """第4周才开课；默认检测须跟随真实周次，并排除相邻周。"""
    from src.models.course import CourseModel
    from src.models.semester_registry import SemesterRegistry

    class FrozenDate(date):
        @classmethod
        def today(cls) -> date:
            return frozen_date

    monkeypatch.setattr("src.models.semester_registry.date", FrozenDate)
    registry = SemesterRegistry(tmp_path / "semesters.json")
    registry.create_semester("本学期", date(2026, 3, 2), total_weeks=16,
                             period_count=5, exam_weeks=1)
    model = CourseModel(tmp_path / "courses.json", registry)
    for name in ("选修A", "重修B"):
        model.add_course(_course(name, weeks=(4, 4)))

    assert model.current_week() == expected_week
    conflicts = model.find_conflicts()
    if expected_week != 4:
        assert conflicts == []
    else:
        assert len(conflicts) == 1
        assert (conflicts[0]["day"], conflicts[0]["slot"]) == (1, 1)
        assert len(conflicts[0]["courses"]) == 2
        assert {c["id"] for c in conflicts[0]["courses"]} == {"选修A", "重修B"}


def test_model_conflicts_empty_without_semester(tmp_path) -> None:
    """没有学期（未绑定注册表）时不知道是哪一周 → 不猜、不报冲突。"""
    from src.models.course import CourseModel

    model = CourseModel(tmp_path / "courses.json")
    added_ids = []
    for name in ("A", "B"):
        added_ids.append(model.add_course({"id": name, "name": name,
                                           "day_of_week": 1,
                                           "time_slots": [{"start": 1, "end": 1}]}))

    courses = model.courses
    assert added_ids == ["A", "B"]
    assert [course["id"] for course in courses] == ["A", "B"]
    assert all(course["day_of_week"] == 1 and
               course["time_slots"] == [{"start": 1, "end": 1,
                                          "location": ""}]
               for course in courses)
    assert model.find_conflicts() == []


# ── 周视图：两门课都要画出来 ────────────────────────────────

def test_week_table_renders_both_courses(qapp, tmp_path) -> None:
    """回归：第二门课曾被静默覆盖，现在必须两门都在。"""
    from src.ui.panels.course_panel import CoursePanel

    dm = _dm_with_semester(tmp_path)
    dm.courses.add_course({"name": "选修A", "day_of_week": 1,
                           "time_slots": [{"start": 1, "end": 1}]})
    dm.courses.add_course({"name": "重修B", "day_of_week": 1,
                           "time_slots": [{"start": 1, "end": 1}]})

    panel = CoursePanel(dm)
    panel._refresh()

    chip = panel.table.cellWidget(0, 0)              # 周一第 1 节
    assert chip is not None, "冲突格必须有块"
    assert {c["name"] for c in chip.courses} == {"选修A", "重修B"}
    texts = [label.text() for label in chip.findChildren(QLabel)]
    assert any("选修A" in t for t in texts)
    assert any("重修B" in t for t in texts)
    assert any("冲突" in t for t in texts)           # ⚠ 标题


def test_week_table_plain_course_without_conflict(qapp, tmp_path) -> None:
    from src.ui.panels.course_panel import CoursePanel

    dm = _dm_with_semester(tmp_path)
    dm.courses.add_course({"name": "独占", "day_of_week": 1,
                           "time_slots": [{"start": 1, "end": 1}]})
    panel = CoursePanel(dm)
    panel._refresh()
    chip = panel.table.cellWidget(0, 0)
    assert chip is not None, "普通课程格必须有块"
    texts = [label.text() for label in chip.findChildren(QLabel)]
    assert any("独占" in text for text in texts), texts
    assert not any("冲突" in text for text in texts), texts


# ── 日视图：提示请假 ────────────────────────────────────────

def test_day_view_warns_about_conflict(qapp, tmp_path, monkeypatch) -> None:
    from datetime import datetime

    from src.ui.widgets.schedule_view import ScheduleView

    # 凌晨仍属于前一业务日；固定业务日期与时段时钟，避免初始化与刷新跨日。
    frozen_now = datetime(2026, 3, 19, 0, 30)
    business_day = date(2026, 3, 18)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return frozen_now if tz is None else frozen_now.astimezone(tz)

    class FrozenDate(date):
        @classmethod
        def today(cls) -> date:
            return frozen_now.date()

    monkeypatch.setattr("src.models.course.datetime", FrozenDateTime)
    monkeypatch.setattr("src.ui.widgets.schedule_view.datetime", FrozenDateTime)
    monkeypatch.setattr("src.models.semester_registry.date", FrozenDate)
    assert schedule_date() == business_day

    dm = DataManager(tmp_path)
    dm.create_semester("本学期", business_day - timedelta(days=business_day.weekday()),
                       total_weeks=16, period_count=5, exam_weeks=1)
    for name in ("选修A", "重修B"):
        dm.courses.add_course(_course(name, day=business_day.isoweekday()))
    # 相邻时段故意带同文案，不能冒充第 1 节的冲突提醒。
    dm.courses.add_course(_course("无关课程：记得请假", day=business_day.isoweekday(),
                                  start=2, end=2))

    view = ScheduleView(dm)
    view._refresh()
    assert view._target_date == business_day
    texts = [label.text() for label in view._slot_cards[1].findChildren(QLabel)]
    assert {"📖 选修A", "📖 重修B"} <= set(texts), texts
    assert any("记得请假" in text for text in texts), texts
    unrelated_texts = [label.text() for label in view._slot_cards[2].findChildren(QLabel)]
    assert "📖 无关课程：记得请假" in unrelated_texts, unrelated_texts


def test_day_view_no_warning_without_conflict(qapp, tmp_path, monkeypatch) -> None:
    from datetime import datetime

    from src.ui.widgets.schedule_view import ScheduleView

    # 固定业务日和时段时钟，播种与刷新不能受真实时钟跨界影响。
    frozen_now = datetime(2026, 3, 19, 0, 30)
    business_day = date(2026, 3, 18)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return frozen_now if tz is None else frozen_now.astimezone(tz)

    class FrozenDate(date):
        @classmethod
        def today(cls) -> date:
            return frozen_now.date()

    monkeypatch.setattr("src.models.course.datetime", FrozenDateTime)
    monkeypatch.setattr("src.ui.widgets.schedule_view.datetime", FrozenDateTime)
    monkeypatch.setattr("src.models.semester_registry.date", FrozenDate)
    assert schedule_date() == business_day

    dm = DataManager(tmp_path)
    dm.create_semester("本学期", business_day - timedelta(days=business_day.weekday()),
                       total_weeks=16, period_count=5, exam_weeks=1)
    dm.courses.add_course(_course("独占", day=business_day.isoweekday()))
    view = ScheduleView(dm)
    view._refresh()
    assert view._target_date == business_day
    texts = [label.text() for label in view._slot_cards[1].findChildren(QLabel)]
    assert "📖 独占" in texts, texts
    assert not any("记得请假" in text for text in texts), texts
