"""某学期的课程表数据模型（含节假日）。

**文件**：`data/semesters/<学期id>/courses.json` —— 一个学期一份（切换学期就换文件）。

**与学期元信息的关系**：学期列表 / 当前学期 / 状态 / 周次 / 体检都在
`SemesterRegistry`（`data/semesters.json`）。本类保留**同名转发方法**，
这样调用方（界面 / AI / 脚本）不必区分"课程"与"学期"两个模型；
但**新建/切换学期**只能走 `DataManager`（它还要把模型重定向到新学期的文件）。
"""

import logging
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from src.models.base import BaseJsonModel, next_id
from src.models.course_rules import conflicts_by_cell, find_conflicts, is_active_week
from src.models.semester_registry import SemesterRegistry

logger = logging.getLogger(__name__)

DEFAULT_COURSES = {
    "_version": 1,
    "courses": [],
    "holidays": {"excluded": [], "makeup": {}},
}

# 一天 6 个大节的起止时间（课程块与提醒都按它换算"第几节 = 几点"）
PERIOD_TIMES = [
    ("08:30", "10:05"),
    ("10:25", "12:00"),
    ("13:30", "15:05"),
    ("15:25", "17:00"),
    ("18:30", "20:05"),
    ("20:10", "21:45"),
]

# 「会点名」的课：开课前多少分钟提醒（course["reminders"]["lead_minutes"] 可覆盖）。
# 放在模型层（而非提醒服务）：界面写数据、服务读数据，两边要同一个默认值。
ATTENDANCE_LEAD_MINUTES = 30

_ISO_WEEKDAYS = {str(day): day for day in range(1, 8)}


def _iso_weekday(value: object) -> int:
    """Accept ISO integers and their canonical legacy text; reject bools/floats."""
    if type(value) is int and value in _ISO_WEEKDAYS.values():
        return value
    if isinstance(value, str) and value in _ISO_WEEKDAYS:
        return _ISO_WEEKDAYS[value]
    raise ValueError("day_of_week must be an ISO weekday in 1..7")


def _course_weekday(course: dict) -> int | None:
    """Diagnose invalid stored values without discarding or rewriting the course."""
    try:
        return _iso_weekday(course.get("day_of_week"))
    except ValueError:
        logger.warning("Invalid day_of_week for course %r: %r",
                       course.get("id"), course.get("day_of_week"))
        return None


def _holiday_date(value: object) -> str:
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("holiday date must be YYYY-MM-DD")
    return value


def _validated_holidays(holidays: object) -> dict:
    """Build an owned candidate without modifying either stored or incoming data."""
    if not isinstance(holidays, dict):
        raise ValueError("holidays must be an object")
    excluded, makeup = holidays.get("excluded", []), holidays.get("makeup", {})
    if not isinstance(excluded, list) or not isinstance(makeup, dict):
        raise ValueError("holidays requires an excluded list and a makeup object")
    candidate = deepcopy(holidays)
    candidate["excluded"] = list(dict.fromkeys(_holiday_date(day) for day in excluded))
    candidate["makeup"] = {_holiday_date(day): _iso_weekday(weekday)
                           for day, weekday in makeup.items()}
    return candidate


class CourseModel(BaseJsonModel):
    def __init__(self, file_path: Path, registry: SemesterRegistry | None = None) -> None:
        super().__init__(file_path, DEFAULT_COURSES)
        self._registry = registry

    def load(self) -> dict[str, Any]:
        """Normalize legacy weekdays in memory after the disk fingerprint is recorded."""
        data = super().load()
        if self._loaded_future:
            return data
        for course in data.get("courses", []):
            if isinstance(course, dict):
                day = _course_weekday(course)
                if day is not None:
                    course["day_of_week"] = day
        return data

    # ── 学期元信息（转发给注册表；`registry` 缺省时退化为"无学期"）──

    @property
    def semesters(self) -> list[dict]:
        return self._registry.semesters if self._registry else []

    @property
    def current_semester(self) -> str:
        return self._registry.current_semester if self._registry else ""

    def get_semester(self, semester_id: str) -> dict | None:
        return self._registry.get_semester(semester_id) if self._registry else None

    def semester_status(self, semester_id: str | None = None,
                        today: date | None = None) -> dict:
        if self._registry is None:
            from src.models.semester import STATE_NONE

            return {"state": STATE_NONE, "week": None, "total_weeks": None,
                    "exam_weeks": None, "period_count": None, "start_date": None,
                    "teaching_end_date": None, "end_date": None, "days_left": None,
                    "issues": []}
        return self._registry.status(semester_id, today)

    def current_week(self) -> int | None:
        return self._registry.current_week() if self._registry else None

    def get_period_count(self) -> int:
        if self._registry is None:
            from src.models.semester import DEFAULT_PERIOD_COUNT

            return DEFAULT_PERIOD_COUNT
        return self._registry.period_count()

    def validate(self) -> dict:
        if self._registry is None:
            return {"semesters": {}, "model": [], "courses": []}
        return self._registry.validate(self.courses)

    # ── 课程 ────────────────────────────────────────────────

    @property
    def courses(self) -> list[dict]:
        return self._data.get("courses", [])

    def add_course(self, course: dict) -> str:
        course = deepcopy(course)
        slots = course.get("time_slots", [])
        if not isinstance(slots, list) or any(not isinstance(slot, dict) for slot in slots):
            raise ValueError("time_slots must be a list of objects")
        course["day_of_week"] = _iso_weekday(course.get("day_of_week", 1))
        courses = self._data.setdefault("courses", [])
        course["id"] = course.get("id") or next_id("c", (c.get("id", "") for c in courses))
        if any(c.get("id") == course["id"] for c in courses):
            raise ValueError(f"课程 id 已存在：{course['id']}")
        course.setdefault("weeks", {"start": 1, "end": 20})
        course.setdefault("week_parity", "all")

        global_location = course.get("location", "")
        for slot in slots:
            slot.setdefault("location", global_location)

        courses.append(course)
        return course["id"]

    @staticmethod
    def get_teacher(course: dict, week: int | None = None) -> str:
        schedules = course.get("teacher_schedule")
        if isinstance(schedules, list) and week is not None:
            for ts in schedules:
                if not isinstance(ts, dict):
                    continue
                weeks = ts.get("weeks", {})
                if not isinstance(weeks, dict):
                    continue
                try:
                    w_start = int(str(weeks.get("start", 1)).strip())
                    w_end = int(str(weeks.get("end", 20)).strip())
                except (TypeError, ValueError):
                    continue
                if 1 <= w_start <= week <= w_end:
                    return str(ts.get("name") or "")
        return str(course.get("teacher") or "")

    def update_course(self, course_id: str, changes: dict) -> bool:
        for course in self._data.get("courses", []):
            if course.get("id") == course_id:
                if "day_of_week" in changes:
                    changes = {**changes, "day_of_week": _iso_weekday(changes["day_of_week"])}
                course.update(changes)
                return True
        return False

    def delete_course(self, course_id: str) -> bool:
        courses = self._data.get("courses", [])
        for i, course in enumerate(courses):
            if course.get("id") == course_id:
                courses.pop(i)
                return True
        return False

    def _is_active_week(self, course: dict, week_number: int) -> bool:
        """该课程第 `week_number` 周是否上课（规则见 `models/course_rules.py`）。"""
        return is_active_week(course, week_number)

    def get_courses_for_day(self, day_of_week: int, week_number: int) -> list[dict]:
        day_of_week = _iso_weekday(day_of_week)
        result = []
        for course in self._data.get("courses", []):
            if _course_weekday(course) != day_of_week:
                continue
            if not self._is_active_week(course, week_number):
                continue
            result.append(course)

        def _first_start(course: dict) -> int:
            """第一节的开始节次（坏数据 → 0，排序仍稳定，不抛 IndexError/KeyError）。"""
            slots = course.get("time_slots")
            if not isinstance(slots, list) or not slots or not isinstance(slots[0], dict):
                return 0
            try:
                return int(slots[0].get("start", 0))
            except (TypeError, ValueError, OverflowError):
                return 0

        result.sort(key=_first_start)
        return result

    def get_today_courses(self) -> list[dict]:
        from src.models.course import schedule_date

        return self.get_courses_for_date(schedule_date())

    def get_courses_for_date(self, target: date) -> list[dict]:
        """某天的课；学期缺失/不合法/未开学/超出总周数/期末周 → 无课。"""
        week_number = self._registry.week_number_for(target) if self._registry else None
        if week_number is None:
            return []

        holidays = self._data.get("holidays", {})
        target_str = target.isoformat()
        if target_str in holidays.get("excluded", []):
            return []
        makeup = holidays.get("makeup", {})
        day_of_week = makeup.get(target_str, target.isoweekday())
        return self.get_courses_for_day(day_of_week, week_number)

    # ── 冲突（同一时段两门课）────────────────────────────────

    def find_conflicts(self, week: int | None = None) -> list[dict]:
        target = week if week is not None else self.current_week()
        if target is None:
            return []
        return find_conflicts(self.courses, target, self.get_period_count())

    def conflicts_by_cell(self, week: int) -> dict[tuple[int, int], list[dict]]:
        return conflicts_by_cell(self.courses, week, self.get_period_count())

    # ── Holidays ───────────────────────────────────────────

    def add_holiday(self, excluded: list[str], makeup: dict[str, int]) -> None:
        """Record holidays. excluded: [\"2026-06-05\", ...], makeup: {\"2026-06-13\": 5} (date→day_of_week)."""
        candidate = _validated_holidays(self._data.get("holidays", {}))
        incoming = _validated_holidays({"excluded": excluded, "makeup": makeup})
        candidate["excluded"] = list(dict.fromkeys(candidate["excluded"] + incoming["excluded"]))
        candidate["makeup"].update(incoming["makeup"])
        if set(candidate["excluded"]).intersection(candidate["makeup"]):
            raise ValueError("holiday excluded/makeup dates conflict")
        self._data["holidays"] = candidate

    def clear_holidays(self) -> None:
        self._data["holidays"] = {"excluded": [], "makeup": {}}

    @property
    def holidays(self) -> dict:
        return self._data.get("holidays", {"excluded": [], "makeup": {}})


def schedule_date(now: datetime | None = None) -> date:
    """Effective date: 0:00–1:00 AM still counts as the previous day."""
    now = datetime.now() if now is None else now
    if now.hour < 1:
        return (now - timedelta(days=1)).date()
    return now.date()
