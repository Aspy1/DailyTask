# ruff: noqa: ANN201
"""同一时段两门课（选修过多 / 重修）的检测与呈现。

**回归背景**：周视图原来用 `setCellWidget` 直接放课程块 —— 同一格的第二门课
**静默覆盖**第一门，课表看起来"只有一门课"，用户不知道撞课了、也就想不到请假。
"""

from datetime import date, datetime, timedelta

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


@pytest.fixture
def freeze_clock(monkeypatch):
    """夹具、模型和视图使用同一次固定取时，并保留凌晨业务日语义。"""
    def freeze(frozen_now: datetime) -> date:
        business_day = schedule_date(frozen_now)

        class FrozenDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return frozen_now if tz is None else frozen_now.astimezone(tz)

        class FrozenDate(date):
            @classmethod
            def today(cls) -> date:
                return business_day

        monkeypatch.setattr("src.models.course.datetime", FrozenDateTime)
        monkeypatch.setattr("src.models.semester_registry.date", FrozenDate)
        monkeypatch.setattr("src.ui.panels.course_panel.date", FrozenDate)
        monkeypatch.setattr("src.ui.widgets.schedule_view.datetime", FrozenDateTime)
        return schedule_date()

    return freeze


@pytest.fixture
def business_day(freeze_clock) -> date:
    # 凌晨仍属于前一业务日，播种、初始化和刷新都不能再次读取真实时钟。
    return freeze_clock(datetime(2026, 3, 19, 0, 30))


def _monday(today: date) -> date:
    return today - timedelta(days=today.isoweekday() - 1)


def _dm_with_semester(tmp_path, business_day: date) -> DataManager:
    dm = DataManager(tmp_path)
    dm.create_semester("本学期", _monday(business_day), total_weeks=16,
                       period_count=5, exam_weeks=1)
    return dm


@pytest.mark.parametrize(
    ("frozen_now", "expected_day", "expected_monday", "expected_week"), [
        (datetime(2026, 3, 22, 23, 59), date(2026, 3, 22), date(2026, 3, 16), 1),
        (datetime(2026, 3, 23, 0, 0), date(2026, 3, 22), date(2026, 3, 16), 1),
        (datetime(2026, 3, 23, 0, 59), date(2026, 3, 22), date(2026, 3, 16), 1),
        (datetime(2026, 3, 23, 1, 0), date(2026, 3, 23), date(2026, 3, 23), 2),
    ])
def test_frozen_business_date_and_monday_at_boundaries(
        qapp, tmp_path, freeze_clock, frozen_now, expected_day, expected_monday,
        expected_week) -> None:
    from src.ui.panels.course_panel import CoursePanel
    from src.ui.widgets.schedule_view import ScheduleView

    business_day = freeze_clock(frozen_now)
    assert business_day == expected_day
    assert schedule_date() == expected_day
    assert _monday(business_day) == expected_monday

    dm = DataManager(tmp_path)
    dm.create_semester("本学期", date(2026, 3, 16), total_weeks=16,
                       period_count=5, exam_weeks=1)
    assert dm.courses.current_week() == expected_week
    panel = CoursePanel(dm)
    panel._refresh()
    assert panel._week_number == expected_week
    assert panel._week_monday(panel._week_number) == expected_monday
    view = ScheduleView(dm)
    view._refresh()
    assert view._target_date == expected_day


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
        tmp_path, freeze_clock, frozen_date: date, expected_week: int) -> None:
    """第4周才开课；默认检测须跟随固定业务日的周次，并排除相邻周。"""
    from src.models.course import CourseModel
    from src.models.semester_registry import SemesterRegistry

    frozen_now = datetime(frozen_date.year, frozen_date.month, frozen_date.day, 12)
    assert freeze_clock(frozen_now) == frozen_date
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

def test_week_table_renders_both_courses(qapp, tmp_path, business_day) -> None:
    """回归：第二门课曾被静默覆盖，现在必须两门都在。"""
    from src.ui.panels.course_panel import CoursePanel

    dm = _dm_with_semester(tmp_path, business_day)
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


def test_week_table_plain_course_without_conflict(qapp, tmp_path, business_day) -> None:
    from src.ui.panels.course_panel import CoursePanel

    dm = _dm_with_semester(tmp_path, business_day)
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

def test_day_view_warns_about_conflict(qapp, tmp_path, business_day) -> None:
    from src.ui.widgets.schedule_view import ScheduleView

    assert schedule_date() == business_day
    dm = _dm_with_semester(tmp_path, business_day)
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


def test_day_view_no_warning_without_conflict(qapp, tmp_path, business_day) -> None:
    from src.ui.widgets.schedule_view import ScheduleView

    assert schedule_date() == business_day
    dm = _dm_with_semester(tmp_path, business_day)
    dm.courses.add_course(_course("独占", day=business_day.isoweekday()))
    view = ScheduleView(dm)
    view._refresh()
    assert view._target_date == business_day
    texts = [label.text() for label in view._slot_cards[1].findChildren(QLabel)]
    assert "📖 独占" in texts, texts
    assert not any("记得请假" in text for text in texts), texts
