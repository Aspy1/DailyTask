from datetime import date, datetime
from types import SimpleNamespace

import pytest

from src.ui.widgets.schedule_focus import ScheduleFocus


def _course(name: str, period: int, location: str) -> dict:
    return {"name": name, "time_slots": [
        {"start": period, "end": period, "location": location},
    ]}


def test_focus_shows_tied_next_courses_and_skips_started_course(qapp) -> None:
    courses = [_course("Later", 4, "B405"), _course("Started", 1, "A101"),
               _course("Algorithms", 2, "C201"), _course("Networks", 2, "D202")]
    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=lambda _: courses),
        habits=SimpleNamespace(get_pending_today=lambda: [{"name": "Read"}]),
    ))
    widget.refresh(datetime(2026, 11, 23, 9))

    body = widget.details.text()
    for expected in ("10:25", "Algorithms", "C201", "Networks", "D202"):
        assert expected in body
    assert all(other not in body for other in ("Later", "Started", "Read"))


def test_focus_replaces_finished_schedule_with_today_habits(qapp) -> None:
    pending = [{"name": "Read"}, {"name": "Stretch"}]
    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=lambda _: [_course("Done", 1, "A101")]),
        habits=SimpleNamespace(get_pending_today=lambda: pending),
    ))
    widget.refresh(datetime(2026, 11, 23, 18))
    assert widget.heading.text() == "今日习惯"
    assert "Read" in widget.details.text() and "Stretch" in widget.details.text()

    pending.clear()
    widget.refresh(datetime(2026, 11, 23, 18))
    assert widget.isHidden()


@pytest.mark.parametrize("hour, minute", [(0, 59), (1, 0)])
def test_focus_respects_schedule_date_cutover(qapp, hour, minute) -> None:
    requested_dates = []
    courses = [_course("Morning", 1, "A101")]

    def get_courses(day: date) -> list[dict]:
        requested_dates.append(day)
        return courses

    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=get_courses),
        habits=SimpleNamespace(get_pending_today=lambda: [{"name": "Read"}]),
    ))
    now = datetime(2026, 11, 23, hour, minute)
    widget.refresh(now)

    if hour == 0:
        assert requested_dates == []
        assert widget.details.text() == "Read"
    else:
        assert requested_dates == [now.date()]
        assert "Morning" in widget.details.text()


def test_focus_limits_habit_preview_without_losing_pending_count(qapp) -> None:
    habits = [{"name": name} for name in ("Read", "Stretch", "Walk", "Review")]
    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=lambda _: []),
        habits=SimpleNamespace(get_pending_today=lambda: habits),
    ))
    widget.refresh(datetime(2026, 11, 23, 18))

    assert widget.details.text() == "Read、Stretch、Walk等 4 项待完成"


def test_focus_selects_next_slot_from_multi_slot_and_spanning_courses(qapp) -> None:
    courses = [
        {"name": "Multi", "time_slots": [
            {"start": 4, "end": 4, "location": "LaterLab"},
            {"start": 1, "end": 1, "location": "PastRoom"},
            {"start": 2, "end": 3, "location": "NextLab"},
        ]},
        {"name": "Spanning", "time_slots": [
            {"start": 1, "end": 3, "location": "OngoingRoom"},
        ]},
        _course("Later", 3, "OtherRoom"),
    ]
    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=lambda _: courses),
        habits=SimpleNamespace(get_pending_today=lambda: [{"name": "Read"}]),
    ))
    widget.refresh(datetime(2026, 11, 23, 9))

    body = widget.details.text()
    assert widget.heading.text() == "下一门课"
    assert not widget.isHidden()
    assert len(body.splitlines()) == 1
    assert all(expected in body for expected in ("10:25", "Multi", "NextLab"))
    assert all(other not in body for other in (
        "LaterLab", "PastRoom", "Spanning", "OngoingRoom", "Later", "OtherRoom", "Read",
    ))


@pytest.mark.parametrize("now, expected_time, expected_courses", [
    (datetime(2026, 11, 23, 10, 24, 59), "10:25",
     (("Algorithms", "C201"), ("Networks", "D202"))),
    (datetime(2026, 11, 23, 10, 25), "15:25", (("Later", "B405"),)),
    (datetime(2026, 11, 23, 10, 25, 1), "15:25", (("Later", "B405"),)),
    (datetime(2026, 11, 23, 11), "15:25", (("Later", "B405"),)),
])
def test_focus_filters_tied_courses_at_start_and_during_spanning_course(
    qapp, now, expected_time, expected_courses,
) -> None:
    courses = [
        {"name": "Spanning", "time_slots": [
            {"start": 1, "end": 3, "location": "A101"},
        ]},
        _course("Algorithms", 2, "C201"),
        _course("Networks", 2, "D202"),
        _course("Later", 4, "B405"),
    ]
    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=lambda _: courses),
        habits=SimpleNamespace(get_pending_today=lambda: [{"name": "Read"}]),
    ))
    widget.refresh(now)

    body = widget.details.text()
    lines = body.splitlines()
    assert widget.heading.text() == "下一门课"
    assert not widget.isHidden()
    assert len(lines) == len(expected_courses)
    assert {course["name"] for course in courses if course["name"] in body} == {
        name for name, _ in expected_courses
    }
    for name, location in expected_courses:
        assert any(expected_time in line and name in line and location in line for line in lines)
    assert "A101" not in body
    assert "Read" not in body


def test_focus_clears_finished_course_text_and_restores_habits_after_hiding(qapp) -> None:
    today = date(2026, 11, 23)
    requested_dates = []
    courses_by_date = {
        today: [_course("Today", 2, "C201")],
        date(2026, 11, 24): [_course("Tomorrow", 5, "Z999")],
    }
    pending = [{"name": "Read"}, {"name": "Stretch"}]

    def get_courses(day: date) -> list[dict]:
        requested_dates.append(day)
        return courses_by_date[day]

    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=get_courses),
        habits=SimpleNamespace(get_pending_today=lambda: pending),
    ))
    widget.refresh(datetime(2026, 11, 23, 9))
    assert requested_dates == [today]
    assert widget.heading.text() == "下一门课"
    assert all(token in widget.details.text() for token in ("10:25", "Today", "C201"))

    widget.refresh(datetime(2026, 11, 23, 18))
    assert requested_dates == [today, today]
    assert widget.heading.text() == "今日习惯"
    assert widget.details.text() == "Read、Stretch"
    assert not widget.isHidden()
    assert all(token not in widget.details.text() for token in (
        "Today", "C201", "10:25", "Tomorrow", "Z999",
    ))

    pending.clear()
    widget.refresh(datetime(2026, 11, 23, 18))
    assert widget.isHidden()
    assert widget.heading.text() == "今日习惯"
    assert widget.details.text() == ""

    pending.append({"name": "Journal"})
    widget.refresh(datetime(2026, 11, 23, 18))
    assert requested_dates == [today] * 4
    assert not widget.isHidden()
    assert widget.heading.text() == "今日习惯"
    assert widget.details.text() == "Journal"


@pytest.mark.parametrize("now, expected_heading, expected_tokens, expected_dates", [
    (datetime(2026, 11, 24, 0, 59), "今日习惯", ("Read",), []),
    (datetime(2026, 11, 24, 1), "下一门课", ("10:25", "CurrentDay", "C202"),
     [date(2026, 11, 24)]),
])
def test_focus_cutover_updates_heading_and_uses_date_specific_content(
    qapp, now, expected_heading, expected_tokens, expected_dates,
) -> None:
    requested_dates = []
    courses_by_date = {
        date(2026, 11, 23): [_course("PreviousDay", 1, "B101")],
        date(2026, 11, 24): [_course("CurrentDay", 2, "C202")],
    }

    def get_courses(day: date) -> list[dict]:
        requested_dates.append(day)
        return courses_by_date[day]

    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=get_courses),
        habits=SimpleNamespace(get_pending_today=lambda: [{"name": "Read"}]),
    ))
    widget.refresh(now)

    body = widget.details.text()
    assert requested_dates == expected_dates
    assert widget.heading.text() == expected_heading
    assert not widget.isHidden()
    assert len(body.splitlines()) == 1
    assert all(token in body for token in expected_tokens)
    assert all(token not in body for token in ("PreviousDay", "B101"))
    assert ("Read" in body) == (not expected_dates)


def test_focus_queries_each_date_and_replaces_previous_days_course(qapp) -> None:
    first_day = date(2026, 11, 23)
    second_day = date(2026, 11, 24)
    requested_dates = []
    courses_by_date = {
        first_day: [_course("FirstDay", 1, "B101")],
        second_day: [_course("SecondDay", 2, "C202")],
    }

    def get_courses(day: date) -> list[dict]:
        requested_dates.append(day)
        return courses_by_date[day]

    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=get_courses),
        habits=SimpleNamespace(get_pending_today=lambda: [{"name": "Read"}]),
    ))
    widget.refresh(datetime(2026, 11, 23, 1))
    assert requested_dates == [first_day]
    assert widget.heading.text() == "下一门课"
    assert all(token in widget.details.text() for token in ("08:30", "FirstDay", "B101"))
    assert all(token not in widget.details.text() for token in ("SecondDay", "C202", "Read"))

    widget.refresh(datetime(2026, 11, 24, 1))
    assert requested_dates == [first_day, second_day]
    assert widget.heading.text() == "下一门课"
    assert not widget.isHidden()
    assert len(widget.details.text().splitlines()) == 1
    assert all(token in widget.details.text() for token in ("10:25", "SecondDay", "C202"))
    assert all(token not in widget.details.text() for token in ("FirstDay", "B101", "Read"))


@pytest.mark.parametrize("count, expected", [
    (0, ""),
    (1, "Read"),
    (2, "Read、Stretch"),
    (3, "Read、Stretch、Walk"),
    (4, "Read、Stretch、Walk等 4 项待完成"),
    (6, "Read、Stretch、Walk等 6 项待完成"),
])
def test_focus_habit_preview_at_empty_exact_and_overflow_limits(qapp, count, expected) -> None:
    names = ("Read", "Stretch", "Walk", "Review", "Journal", "Rest")
    habits = [{"name": name} for name in names[:count]]
    widget = ScheduleFocus(SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=lambda _: []),
        habits=SimpleNamespace(get_pending_today=lambda: habits),
    ))
    widget.refresh(datetime(2026, 11, 23, 18))

    assert widget.heading.text() == "今日习惯"
    assert widget.details.text() == expected
    assert widget.isHidden() == (not habits)
    assert all(habit["name"] not in widget.details.text() for habit in habits[3:])
