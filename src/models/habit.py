"""Habit tracking data model with attached tasks."""

import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from src.models.base import BaseJsonModel, next_id
from src.models.course import schedule_date

if TYPE_CHECKING:
    from src.models.inventory import InventoryModel


DEFAULT_HABITS = {
    "_version": 2,
    "habits": [],
    "attached_task_templates": [],
    "logs": {},
}


logger = logging.getLogger(__name__)


class HabitModel(BaseJsonModel):
    _inventory: "InventoryModel"

    def __init__(self, file_path: Path) -> None:
        super().__init__(file_path, DEFAULT_HABITS)

    @property
    def _habit_by_id(self) -> dict[str, dict]:
        # habits 暴露可变列表；动态构建映射，避免外部改动 id 后留下过期索引。
        index: dict[str, dict] = {}
        for habit in self.habits:
            if not isinstance(habit, dict):
                continue
            habit_id = habit.get("id")
            if isinstance(habit_id, str) and habit_id:
                index[habit_id] = habit
        return index

    @property
    def habits(self) -> list[dict]:
        return self._data.get("habits", [])

    @property
    def attached_task_templates(self) -> list[dict]:
        return self._data.get("attached_task_templates", [])

    @property
    def logs(self) -> dict:
        return self._data.setdefault("logs", {})

    def add_habit(self, habit: dict) -> str:
        for field, expected_type in (
            ("schedule", dict), ("attached_tasks", list), ("canceled_on", list),
        ):
            if habit.get(field) is not None and not isinstance(habit[field], expected_type):
                raise TypeError(f"{field} must be a {expected_type.__name__}")
        habits = self._data.setdefault("habits", [])
        hid = habit.get("id") or next_id("h", (h.get("id", "") for h in habits))
        habit["id"] = hid
        for field, default in (
            ("streak", 0), ("longest_streak", 0), ("remind_enabled", True),
            ("reminder_time", ""), ("duration_minutes", 30), ("attached_tasks", []),
            ("schedule", {"type": "interval", "value": 1, "unit": "day"}),
            ("postpone_until", None), ("canceled_on", []),
        ):
            if habit.get(field) is None:
                habit[field] = default
        duration = habit.get("duration_minutes")
        if type(duration) is not int or duration <= 0:
            raise ValueError("duration_minutes must be a positive integer")
        habit.setdefault("created_at", datetime.now().isoformat())
        habits.append(habit)
        return hid

    def update_habit(self, habit_id: str, changes: dict) -> bool:
        if "id" in changes:
            return False
        habit = self._habit_by_id.get(habit_id)
        if habit:
            habit.update(changes)
            return True
        return False

    def postpone(self, habit_id: str, until: str) -> bool:
        """Postpone a habit until a specific datetime or date string."""
        return self.update_habit(habit_id, {"postpone_until": until})

    def cancel_today(self, habit_id: str) -> bool:
        """Cancel today's instance of a habit."""
        today = schedule_date().isoformat()
        habit = self._habit_by_id.get(habit_id)
        if habit:
            canceled = habit.setdefault("canceled_on", [])
            if today not in canceled:
                canceled.append(today)
            return True
        return False

    def is_active_today(self, habit_id: str) -> bool:
        habit = self._habit_by_id.get(habit_id)
        if not habit:
            return False

        today = schedule_date()
        today_str = today.isoformat()

        postponed = self._check_postponed(habit, today_str)
        if postponed is not None:
            return postponed

        # Canceled today
        if today_str in habit.get("canceled_on", []):
            return False

        schedule = habit.get("schedule", {"type": "daily", "times_per_day": 1})
        return self._is_active_by_schedule(habit_id, schedule, today)

    @staticmethod
    def _check_postponed(habit: dict, today_str: str) -> bool | None:
        """推迟到日期当天生效，推迟到时间则在该时刻前暂停。"""
        pu = habit.get("postpone_until")
        if not pu:
            return None
        if not isinstance(pu, str):
            raise TypeError("postpone_until must be an ISO date or datetime string")

        today = date.fromisoformat(today_str)
        if len(pu) == 10:
            try:
                postponed_date = date.fromisoformat(pu)
            except ValueError as exc:
                raise ValueError("postpone_until must be an ISO date or datetime string") from exc
            if postponed_date == today:
                return True
            if postponed_date > today:
                return False
        else:
            try:
                postponed_at = datetime.fromisoformat(pu)
            except ValueError as exc:
                raise ValueError("postpone_until must be an ISO date or datetime string") from exc
            if postponed_at > datetime.now(postponed_at.tzinfo):
                return False

        habit["postpone_until"] = None
        return None

    def _is_active_by_schedule(self, habit_id: str, schedule: dict, today: date) -> bool:
        """按 schedule.type（weekly/monthly/interval/daily）判定今天是否激活。"""
        st = schedule.get("type", "daily")
        if st == "weekly":
            days = schedule.get("days")
            if not isinstance(days, (list, tuple)):
                return False
            return today.isoweekday() in days
        if st == "monthly":
            return self._monthly_remaining(habit_id, schedule, today)
        if st == "interval":
            return self._is_active_by_interval(schedule, today)
        # daily — always active
        return True

    def _monthly_remaining(self, habit_id: str, schedule: dict, today: date) -> bool:
        """本月已完成次数未达配额才激活（logs 是 `logs[日期][habit_id]` 两层）。"""
        this_month = today.strftime("%Y-%m")
        done = sum(
            1
            for day_str, day_log in self.logs.items()
            if isinstance(day_log, dict) and day_str[:7] == this_month
            and isinstance(day_log.get(habit_id), dict)
            and day_log[habit_id].get("completed") is True
        )
        quota = schedule.get("value", 4)
        quota = quota if type(quota) is int and quota >= 0 else 4
        return done < quota

    @staticmethod
    def _is_active_by_interval(schedule: dict, today: date) -> bool:
        """按正整数天数取模；无 start_date 视为每天，仅支持 day 单位。"""
        value = schedule.get("value", 1)
        if type(value) is not int or value <= 0:
            raise ValueError("interval value must be a positive integer")
        if schedule.get("unit", "day") != "day":
            raise ValueError("interval unit must be 'day'")
        if schedule.get("start_date"):
            try:
                start = date.fromisoformat(schedule["start_date"])
                delta = (today - start).days
                if delta < 0:
                    return False
                return delta % value == 0
            except (ValueError, TypeError):
                logger.debug("HabitModel.is_active_today 中忽略异常", exc_info=True)
        return True

    def get_pending_today(self) -> list[dict]:
        return [h for h in self.habits
                if isinstance(h, dict) and isinstance(h.get("id"), str) and h["id"]
                and self.is_active_today(h["id"]) and not self.is_done_today(h["id"])]

    @staticmethod
    def _validate_template_timing(template: dict) -> None:
        """Reject invalid timing before changing templates or completion state."""
        for field, unit in (("delay_hours", "hours"), ("duration_minutes", "minutes")):
            if field not in template:
                continue
            value = template[field]
            if type(value) not in (int, float):
                raise TypeError(f"{field} must be a number")
            if value < 0:
                raise ValueError(f"{field} must be non-negative")
            delta = timedelta(**{unit: value})
            if field == "delay_hours" and delta > datetime.max - datetime.now():
                raise ValueError("delay_hours exceeds datetime range")

    def add_template(self, template: dict) -> str:
        self._validate_template_timing(template)
        templates = self._data.setdefault("attached_task_templates", [])
        tid = template.get("id") or next_id("at", (t.get("id", "") for t in templates))
        template["id"] = tid
        template.setdefault("delay_hours", 24)
        template.setdefault("duration_minutes", 15)
        templates.append(template)
        return tid

    def log(self, habit_id: str, completed: bool, note: str = "") -> list[dict]:
        """Log a habit and return any auto-generated attached tasks."""
        attached = []
        if completed:
            habit = self._habit_by_id.get(habit_id)
            if habit:
                for at in habit.get("attached_tasks", []):
                    self._validate_template_timing(at)
                    due = datetime.now() + timedelta(hours=at.get("delay_hours", 24))
                    attached.append({
                        "title": at.get("name", ""),
                        "due_date": due.isoformat(),
                        "description": f"完成「{habit.get('name', '')}」后的附加事项",
                        "priority": "medium",
                        "tags": ["附加事项", habit.get("name", "")],
                    })
        today = schedule_date().isoformat()
        logs = self._data.setdefault("logs", {})
        day_log = logs.setdefault(today, {})
        day_log[habit_id] = {
            "completed": completed,
            "completed_at": datetime.now().isoformat() if completed else None,
            "note": note,
        }
        if completed:
            self._update_streak(habit_id)
        return attached

    def _update_streak(self, habit_id: str) -> None:
        habit = self._habit_by_id.get(habit_id)
        if habit:
            streak = habit.get("streak", 0) + 1
            habit["streak"] = streak
            if streak > habit.get("longest_streak", 0):
                habit["longest_streak"] = streak

    def is_done_today(self, habit_id: str) -> bool:
        if habit_id not in self._habit_by_id:
            return False
        today = schedule_date().isoformat()
        day_log = self.logs.get(today, {})
        entry = day_log.get(habit_id, {})
        return entry.get("completed") is True

    def delete_habit(self, habit_id: str) -> bool:
        habits = self._data.get("habits", [])
        for i, h in enumerate(habits):
            if isinstance(h, dict) and h.get("id") == habit_id:
                habits.pop(i)
                return True
        return False
