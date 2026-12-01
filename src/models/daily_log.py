"""Daily log + plans model."""

import logging
import math
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path

from src.models.base import BaseJsonModel, next_id
from src.models.course import PERIOD_TIMES, schedule_date

logger = logging.getLogger(__name__)

DEFAULT_DAILY_LOGS = {
    "_version": 4,
    "logs": {},
    "plans": {},
    "savings": {},
    "reminders": [],
}


STUDY, LIFE = "study", "life"


def _normalize_saving_amount(amount: object) -> float:
    if isinstance(amount, bool):
        raise TypeError("Saving amount must be numeric")
    try:
        value = float(amount)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Saving amount must be numeric") from exc
    if not math.isfinite(value):
        raise ValueError("Saving amount must be finite")
    return value


def _sum_savings(entries: object, day: str) -> float:
    if not isinstance(entries, list):
        logger.warning("Ignoring malformed savings for %s", day)
        return 0.0
    amounts = []
    for entry in entries:
        if not isinstance(entry, dict) or "amount" not in entry:
            logger.warning("Ignoring malformed saving entry for %s", day)
            continue
        try:
            amounts.append(_normalize_saving_amount(entry["amount"]))
        except (TypeError, ValueError) as exc:
            logger.warning("Ignoring invalid saving amount for %s: %s", day, exc)
            continue
    return math.fsum(amounts)


def _reminder_matches(reminder: object, item_type: str, item_name: str, item_date: str) -> bool:
    fields = {"item_type", "item_name", "item_date"}
    if not isinstance(reminder, dict) or not fields.issubset(reminder):
        logger.warning("Ignoring malformed reminder")
        return False
    return (reminder["item_type"] == item_type
            and reminder["item_name"] == item_name
            and reminder["item_date"] == item_date)


def plan_category(plan: dict) -> str:
    """这条计划算「学习」还是「生活」。

    **规则给默认，用户可以覆盖**（用户用例表第 13 条："日程表界面有些拥挤了，
    加功能区分学习和生活"）：不指望模型分类（它不可靠 ✗）。

    - 用户**存过** `category` → 以存的为准（他改过就是最终答案）
    - 带 `course_name`（课程备注）/ 课业类 `type` → **学习**
    - 其余 → **生活**
    """
    stored = str(plan.get("category") or "")
    if stored in (STUDY, LIFE):
        return stored
    if str(plan.get("course_name") or "").strip():
        return STUDY
    return STUDY if plan.get("type") in ("course", "course_note", "study") else LIFE


def _valid_year_month(year: object, month: object) -> tuple[int, int]:
    if not isinstance(year, int) or isinstance(year, bool) or year < 1:
        raise ValueError(f"Invalid year: {year!r}")
    if not isinstance(month, int) or isinstance(month, bool) or not 1 <= month <= 12:
        raise ValueError(f"Invalid month: {month!r}")
    return year, month


def _parse_saving_day(day_str: object) -> date | None:
    try:
        return date.fromisoformat(str(day_str))
    except ValueError:
        logger.warning("Ignoring malformed savings date: %r", day_str)
        return None


class DailyLogModel(BaseJsonModel):
    def __init__(self, file_path: Path) -> None:
        super().__init__(file_path, DEFAULT_DAILY_LOGS)

    def get_log(self, day: str | None = None) -> dict:
        if day is None:
            day = schedule_date().isoformat()
        return self._data.get("logs", {}).get(day, {})

    def set_log(self, day: str, log: dict) -> None:
        self._data.setdefault("logs", {})[day] = log

    def is_logged_today(self) -> bool:
        today = schedule_date().isoformat()
        return today in self._data.get("logs", {})

    @property
    def today(self) -> dict:
        return self.get_log()

    # ── Plans ──────────────────────────────────────────────

    def get_plans(self, day: str | None = None) -> list[dict]:
        if day is None:
            day = schedule_date().isoformat()
        return self._data.get("plans", {}).get(day, [])

    def add_plan(self, plan: dict, day: str | None = None) -> None:
        if not isinstance(plan, dict):
            raise ValueError("Plan must be a dictionary")
        title = plan.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Plan title must be non-empty text")
        plan_type = plan.get("type", "custom")
        if not isinstance(plan_type, str) or not plan_type.strip():
            raise ValueError("Plan type must be non-empty text")
        if "time_slot" in plan:
            time_slot = plan["time_slot"]
            if type(time_slot) is not int or not 1 <= time_slot <= len(PERIOD_TIMES):
                raise ValueError("Plan time_slot is out of range")
        candidate = deepcopy(plan)
        candidate.setdefault("type", "custom")
        if day is None:
            day = schedule_date().isoformat()
        self._data.setdefault("plans", {}).setdefault(day, []).append(candidate)

    def get_today_plans(self) -> list[dict]:
        return self.get_plans()

    def set_plan_done(self, day: str, index: int, done: bool = True) -> bool:
        """把某天的第 `index` 条日程标记为完成 / 未完成（幂等）。返回是否找到。

        用户用例表第 10 条："我收拾完扑克牌了" → 标记日程完成（物品由 AI 另调
        `update_item`）。字段**纯新增**（`done` / `completed_at`）：老数据没有 = 未完成。

        取消完成时把 `completed_at` 一起去掉 —— 留着一个"完成时间"却说没完成是自相矛盾。
        """
        day_plans = self._data.get("plans", {}).get(day, [])
        if not (0 <= index < len(day_plans)):
            return False
        plan = day_plans[index]
        if not isinstance(plan, dict):
            return False
        plan["done"] = done
        if done:
            # 重复完成不重写首次完成日期；只有从未完成转为完成时才落日期。
            if not plan.get("completed_at"):
                plan["completed_at"] = schedule_date().isoformat()
        else:
            plan.pop("completed_at", None)
        return True

    def complete_plan(self, day: str, index: int) -> bool:
        """标记某天的第 `index` 条日程为完成（`set_plan_done` 的便捷形式）。"""
        return self.set_plan_done(day, index, True)

    def set_plan_category(self, day: str, index: int, category: str) -> bool:
        """把某天的第 `index` 条计划标成 `study` / `life`（幂等）。非法分类返回 False。

        用户用例表第 13 条（"日程表界面有些拥挤了，加功能区分学习和生活"）：
        **默认由规则推**（见 `plan_category`），用户可在右键菜单里改；改过的以存下来的为准。
        字段**纯新增**（`category`）：老数据没有 = 按规则推。
        """
        if category not in (STUDY, LIFE):
            return False
        day_plans = self._data.get("plans", {}).get(day, [])
        if not (0 <= index < len(day_plans)):
            return False
        day_plans[index]["category"] = category
        return True

    def delete_plan(self, day: str, index: int) -> bool:
        day_plans = self._data.get("plans", {}).get(day, [])
        if 0 <= index < len(day_plans):
            day_plans.pop(index)
            if not day_plans:
                del self._data["plans"][day]
            return True
        return False

    # ── Savings ─────────────────────────────────────────────

    def get_savings(self, day: str | None = None) -> list[dict]:
        if day is None:
            day = schedule_date().isoformat()
        return self._data.get("savings", {}).get(day, [])

    def add_saving(self, amount: float, note: str = "", day: str | None = None) -> str:
        amount = _normalize_saving_amount(amount)
        if amount <= 0:
            raise ValueError("Saving amount must be positive")
        if day is None:
            day = schedule_date().isoformat()
        sav = self._data.setdefault("savings", {})
        day_sav = sav.setdefault(day, [])
        sid = next_id("s", (e.get("id", "") for e in day_sav))
        entry = {"id": sid, "amount": amount, "note": note, "created_at": datetime.now().isoformat()}
        day_sav.append(entry)
        return sid

    def delete_saving(self, day: str, index: int) -> bool:
        day_sav = self._data.get("savings", {}).get(day, [])
        if 0 <= index < len(day_sav):
            day_sav.pop(index)
            if not day_sav:
                del self._data["savings"][day]
            return True
        return False

    def today_savings_total(self) -> float:
        today = schedule_date().isoformat()
        return _sum_savings(self.get_savings(today), today)

    # ── Custom Email Reminders ──────────────────────────────

    def add_reminder(self, item_type: str, item_name: str, item_date: str, notify_time: str) -> str:
        if not str(item_type or "").strip():
            raise ValueError("Reminder item_type must be non-empty")
        if not str(item_name or "").strip():
            raise ValueError("Reminder item_name must be non-empty")
        try:
            date.fromisoformat(str(item_date)[:10])
        except (TypeError, ValueError) as exc:
            raise ValueError("Reminder item_date must be a valid date") from exc
        try:
            notify = datetime.fromisoformat(str(notify_time))
        except (TypeError, ValueError) as exc:
            raise ValueError("Reminder notify_time must be a valid datetime") from exc
        if notify <= datetime.now():
            raise ValueError("Reminder notify_time must be in the future")
        reminders = self._data.setdefault("reminders", [])
        rid = next_id("rem", (r.get("id", "") for r in reminders), width=4)
        entry = {
            "id": rid,
            "item_type": item_type,
            "item_name": item_name,
            "item_date": item_date,
            "notify_time": notify_time,
            "created_at": datetime.now().isoformat(),
        }
        reminders.append(entry)
        return rid

    def get_reminders(self) -> list[dict]:
        return self._data.get("reminders", [])

    def delete_reminder(self, reminder_id: str) -> bool:
        reminders = self._data.get("reminders", [])
        for i, r in enumerate(reminders):
            if isinstance(r, dict) and r.get("id") == reminder_id:
                reminders.pop(i)
                return True
        return False

    def find_reminder(self, item_type: str, item_name: str, item_date: str) -> dict | None:
        for r in self._data.get("reminders", []):
            if _reminder_matches(r, item_type, item_name, item_date):
                return r
        return None

    def delete_reminders_by_item(self, item_type: str, item_name: str, item_date: str) -> int:
        """Delete all reminders matching an item. Returns count deleted."""
        reminders = self._data.get("reminders", [])
        kept = []
        removed = 0
        for r in reminders:
            if _reminder_matches(r, item_type, item_name, item_date):
                removed += 1
            else:
                kept.append(r)
        if removed:
            self._data["reminders"] = kept
        return removed

    def month_savings_total(self, year: int | None = None, month: int | None = None) -> float:
        today = date.today()                 # 单次快照，避免跨月/跨年拼出混合年月
        year, month = _valid_year_month(today.year if year is None else year,
                                        today.month if month is None else month)
        totals = []
        for day_str, entries in self._data.get("savings", {}).items():
            day = _parse_saving_day(day_str)
            if day is not None and day.year == year and day.month == month:
                totals.append(_sum_savings(entries, day_str))
        return math.fsum(totals)
