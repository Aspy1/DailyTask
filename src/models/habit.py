"""Habit tracking data model with attached tasks."""

import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.models.base import BaseJsonModel, next_id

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
        self._rebuild_index()

    def load(self) -> dict[str, Any]:
        data = super().load()
        self._rebuild_index()
        return data

    def reload(self) -> None:
        super().reload()
        self._rebuild_index()

    def _rebuild_index(self) -> None:
        # 坏数据（缺 id）不能让模型加载直接 KeyError；跳过即可（其余习惯照常工作）
        self._habit_by_id = {h["id"]: h for h in self.habits if h.get("id")}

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
            if field in habit and not isinstance(habit[field], expected_type):
                raise TypeError(f"{field} must be a {expected_type.__name__}")
        habits = self._data.setdefault("habits", [])
        hid = habit.get("id") or next_id("h", (h.get("id", "") for h in habits))
        habit["id"] = hid
        habit.setdefault("streak", 0)
        habit.setdefault("longest_streak", 0)
        habit.setdefault("remind_enabled", True)
        habit.setdefault("reminder_time", "")
        habit.setdefault("duration_minutes", 30)
        habit.setdefault("attached_tasks", [])
        habit.setdefault("schedule", {"type": "interval", "value": 1, "unit": "day"})
        habit.setdefault("postpone_until", None)
        habit.setdefault("canceled_on", [])
        habit.setdefault("created_at", datetime.now().isoformat())
        habits.append(habit)
        self._habit_by_id[hid] = habit
        return hid

    def update_habit(self, habit_id: str, changes: dict) -> bool:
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
        today = date.today().isoformat()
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

        today = date.today()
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
            days = schedule.get("days", [])
            return today.isoweekday() in days
        if st == "monthly":
            # 本月已完成次数未达配额才激活。注意 logs 是**两层**结构
            # （`logs[日期][habit_id] = {completed: ...}`），顶层键是日期不是 habit_id。
            this_month = today.strftime("%Y-%m")
            done = sum(
                1
                for day_str, day_log in self.logs.items()
                if day_str[:7] == this_month and day_log.get(habit_id, {}).get("completed")
            )
            return done < schedule.get("value", 4)
        if st == "interval":
            return self._is_active_by_interval(schedule, today)
        # daily — always active
        return True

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
                if h.get("id") and self.is_active_today(h["id"]) and not self.is_done_today(h["id"])]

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
        today = date.today().isoformat()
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
        today = date.today().isoformat()
        day_log = self.logs.get(today, {})
        entry = day_log.get(habit_id, {})
        return entry.get("completed", False)

    def delete_habit(self, habit_id: str) -> bool:
        habits = self._data.get("habits", [])
        for i, h in enumerate(habits):
            if h.get("id") and h.get("id") == habit_id:
                habits.pop(i)
                self._habit_by_id.pop(habit_id, None)
                return True
        return False
