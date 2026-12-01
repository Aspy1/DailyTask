"""提醒规则的**纯计算**部分：算"该提醒什么"，不负责发。

为什么单独成模块：`ReminderService` 原本既是规则又是发送，方法越堆越多
（2026-10-16 加点名/3 天两条规则时，类已 526 行，超过「单类 ≤400」）。
拆开后服务层只剩接线 —— **读数据 → 调这里 → 发提醒** —— 而"什么算命中"
成了可单测的纯函数（给定数据 + 已发送集合 → 该提醒哪些）。

约束：本模块**无 Qt、无业务文件读写**（`balance_alerts` 只读设置并诊断无效金额），import 它不会拉起界面依赖。
"""

import logging
from datetime import UTC, date, datetime, timedelta

from src.models.course import ATTENDANCE_LEAD_MINUTES, PERIOD_TIMES
from src.models.inventory import InventoryModel, membership_days_left, renewal_due
from src.services.finance import finite_number

logger = logging.getLogger(__name__)

DDL_REMIND_DAYS = 3          # 作业截止前多少天提醒
DDL_NOTIFY_COOLDOWN_MINUTES = 30   # 同一任务的**通知**冷却（用户 2026-10-30：原来每分钟一条 ✗）
DDL_EMAIL_HOURS = 6          # 距截止多少小时内发紧急邮件
EXAM_DAYS = (14, 7, 3)


def _is_exam_task(task: dict) -> bool:
    title = task.get("title")
    tags = task.get("tags")
    values = [title] + (list(tags) if isinstance(tags, (list, tuple)) else [])
    text = " ".join(value for value in values if isinstance(value, str))
    return "考试" in text or "exam" in text.lower()


def _exam_date(value: object) -> date | None:
    """Parse a source exam date; invalid or non-string values return None."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def collect_exam_items(exams: list[dict], pending: list[dict]) -> list[dict]:
    """Merge canonical exams and legacy exam tasks by name and date."""
    rows = [(exam.get("course_name"), exam.get("exam_date")) for exam in exams]
    rows.extend((task.get("title"), task.get("due_date")) for task in pending if _is_exam_task(task))
    items = {}
    for raw_name, raw_day in rows:
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        parsed_day = _exam_date(raw_day)
        if name and parsed_day is not None:
            day = parsed_day.isoformat()
            key = f"{name}@{day}"
            items.setdefault(key, {"key": key, "name": name, "date": day})
    return list(items.values())


def exam_reminder_due(item: dict, today: date, sent: set[int]) -> tuple[int | None, list[int]]:
    """Return None for invalid dates; negative days indicate a valid past exam."""
    exam_day = _exam_date(item.get("date"))
    if exam_day is None:
        return None, []
    days_left = (exam_day - today).days
    hits = [day for day in EXAM_DAYS if 0 <= days_left <= day and day not in sent]
    return days_left, hits

# ── 吃饭提醒（用户 2026-10-30：每天 11:40 / 16:40 一次）──────────
# `(时, 分, slot, 名称)`；slot 只用来做"今天这一顿提醒过没有"的幂等键。
MEAL_TIMES = ((11, 40, "lunch", "午饭"), (16, 40, "dinner", "晚饭"))
# 整点后多久还算"该吃饭了"：应用此刻才开也不至于完全错过；超过就别再打扰 ✗
MEAL_WINDOW_MINUTES = 90


# ── 点名提醒（会点名的课）────────────────────────────────────

def course_start_time(course: dict) -> str | None:
    """课程开始时间：取最早一节的开始（`PERIOD_TIMES`）；无有效节次返回 None。"""
    slots = course.get("time_slots") or []
    starts = [s.get("start") for s in slots if isinstance(s.get("start"), int)]
    if not starts:
        return None
    idx = min(starts) - 1
    if not 0 <= idx < len(PERIOD_TIMES):
        return None
    return PERIOD_TIMES[idx][0]


def _minutes_of(value: str) -> int | None:
    """'HH:MM' → 当天分钟数；格式非法返回 None。"""
    try:
        hh, mm = value.split(":")
        return int(hh) * 60 + int(mm)
    except ValueError:
        return None


def attendance_due(courses: list[dict], now: datetime,
                   sent: set[str]) -> list[tuple[dict, str]]:
    """今天「会点名」且正处在提醒窗口内的课 → [(course, 开始时间)]。

    窗口是 `start - lead <= now < start`：课已经开始就不再提醒（迟到的点名提醒
    没有意义）；`sent` 里记过的（同一门课同一天）不再返回。
    """
    out: list[tuple[dict, str]] = []
    now_minutes = now.hour * 60 + now.minute
    for course in courses:
        conf = course.get("reminders") or {}
        if not conf.get("attendance"):
            continue
        start_str = course_start_time(course)
        start_minutes = _minutes_of(start_str) if start_str else None
        if start_minutes is None:
            continue
        lead = int(conf.get("lead_minutes") or ATTENDANCE_LEAD_MINUTES)
        key = f"{course.get('id', '')}@{now.date().isoformat()}@{start_str}"
        if key in sent:
            continue
        if 0 <= start_minutes - now_minutes <= lead:
            out.append((course, start_str))
    return out


def attendance_body(course: dict, start_str: str) -> str:
    """点名提醒正文（含地点，便于直接出门）。"""
    slots = course.get("time_slots") or []
    first = slots[0] if slots else {}
    location = str(first.get("location") or course.get("location") or "")
    loc = f"\n地点: {location}" if location else ""
    return (f"「{course.get('name', '')}」{start_str} 开始{loc}\n"
            f"这门课会点名，记得按时到、别忘了签到。")


# ── 作业截止提醒（3 天 / 6 小时两条规则）────────────────────

def ddl_reminder_due(pending: list[dict], today: date,
                     sent: set[str]) -> list[tuple[dict, int]]:
    """3 天内截止、尚未提醒过的作业 → [(task, 剩余天数)]。"""
    out: list[tuple[dict, int]] = []
    for t in pending:
        due_str = (t.get("due_date") or "")[:10]
        if not due_str:
            continue
        try:
            days_left = (date.fromisoformat(due_str) - today).days
        except ValueError:
            continue
        key = f"{t.get('id', '')}@{due_str}"
        if 0 <= days_left <= DDL_REMIND_DAYS and key not in sent:
            out.append((t, days_left))
    return out


def ddl_notify_cooldown_due(matched: list[tuple[dict, int]], last_notified: dict,
                            now: datetime,
                            cooldown_minutes: int = DDL_NOTIFY_COOLDOWN_MINUTES
                            ) -> list[tuple[dict, int, str]]:
    """同一任务**冷却期内不重复通知** → 返回 `(task, 剩余天数, 去重键)` 列表。**纯函数**。

    用户 2026-10-30：原来每分钟都提醒 ✗ → 通知 30 分钟一次、邮件另按"每天一次"由服务层管 ✓。
    """
    out: list[tuple[dict, int, str]] = []
    for task, days_left in matched:
        key = f"{task.get('id', '')}@{str(task.get('due_date') or '')[:10]}"
        last = last_notified.get(key)
        if last is None or (now - last) >= timedelta(minutes=cooldown_minutes):
            out.append((task, days_left, key))
    return out


def ddl_reminder_body(matched: list[tuple[dict, int]]) -> str:
    """3 天提醒正文。"""
    lines = [f"以下任务将在 {DDL_REMIND_DAYS} 天内截止：", ""]
    for t, days_left in matched:
        course = t.get("course_name", "") or ""
        c_str = f" [{course}]" if course else ""
        when = "今天" if days_left == 0 else f"{days_left} 天后"
        lines.append(f"  • {t.get('title', '')}{c_str}  截止: "
                     f"{(t.get('due_date') or '')[:16]}（{when}）")
    return "\n".join(lines)


def ddl_email_due(pending: list[dict], now: datetime, sent: set[str]) -> list[dict]:
    """6 小时内截止、尚未发过邮件的作业 → [task]。"""
    now = now.astimezone(UTC)
    threshold = now + timedelta(hours=DDL_EMAIL_HOURS)
    out: list[dict] = []
    for t in pending:
        tid = t.get("id", "")
        due_str = t.get("due_date", "")
        key = f"{tid}@{str(due_str)[:16]}"
        if not due_str or key in sent or tid in sent:
            continue
        due_dt = parse_notify_time(due_str)
        if due_dt is None:
            continue
        if now <= due_dt <= threshold:
            out.append(t)
    return out


def ddl_email_body(matched: list[dict]) -> str:
    """6 小时紧急邮件正文。"""
    lines = [f"以下任务将在 {DDL_EMAIL_HOURS} 小时内截止：", ""]
    for t in matched:
        due = (t.get("due_date", "") or "")[:16]
        course = t.get("course_name", "") or ""
        c_str = f" [{course}]" if course else ""
        lines.append(f"  • {t.get('title', '')}{c_str}  截止: {due}")
    return "\n".join(lines)


# ── 余额 ────────────────────────────────────────────────────

def balance_alerts(settings) -> list[str]:
    """有限余额不高于阈值时提示（含相等边界；每项需在设置里启用）。"""
    labels = {"campus_card": "校园卡", "water_card": "水卡", "electricity": "电费"}
    alerts: list[str] = []
    for key, label in labels.items():
        if not settings.get_bool("Balance", f"{key}_enabled"):
            continue
        bal_str = settings.get("Balance", f"{key}_balance")
        thr_str = settings.get("Balance", f"{key}_threshold")
        if not bal_str or not thr_str:
            continue
        balance = finite_number(bal_str)
        threshold = finite_number(thr_str)
        if balance is None or threshold is None:
            logger.warning("Skipping balance alert for %s: invalid amount or threshold", key)
            continue
        if balance <= threshold:
            alerts.append(f"{label}余额 ¥{balance:.2f}，已不高于阈值 ¥{threshold:.2f}")
    return alerts


# ── 补货（「有什么」里需购 / 不足的物品）──────────────────────
WATER_INTERVAL_MIN = 30
DEFAULT_QUIET = (23 * 60, 7 * 60)          # 免打扰：23:00–07:00（跨零点）


def _in_quiet(now: datetime, quiet: tuple[int, int]) -> bool:
    """现在是否在免打扰时段（支持跨零点，例如 23:00–07:00）。"""
    start, end = quiet
    cur = now.hour * 60 + now.minute
    return (cur >= start or cur < end) if start > end else (start <= cur < end)


def parse_hhmm(value: str) -> int | None:
    """把 "HH:MM" 解析为当天分钟数；格式非法返回 None。"""
    try:
        hh, mm = value.split(":")
        return int(hh) * 60 + int(mm)
    except ValueError:
        return None


def water_quiet_window(settings) -> tuple[int, int]:
    """从设置读免打扰时段（`General/quiet_start` / `quiet_end`，默认 23:00–07:00）。"""

    def _min(value: str, fallback: int) -> int:
        try:
            hh, mm = str(value).split(":")
            return int(hh) * 60 + int(mm)
        except (ValueError, AttributeError):
            return fallback

    return (_min(settings.get("General", "quiet_start", "23:00"), DEFAULT_QUIET[0]),
            _min(settings.get("General", "quiet_end", "07:00"), DEFAULT_QUIET[1]))


def water_reminder_due(now: datetime, last_sent: datetime | None,
                       quiet: tuple[int, int] = DEFAULT_QUIET) -> bool:
    """喝水 / 起身提醒该不该发（C 类第 8 项，`PLAN.md` P20）。

    - 每 `WATER_INTERVAL_MIN` 分钟一次（**首次进来就发** ✓）
    - **免打扰时段不发** ✓（P20 明确要求考虑）

    ⚠ 这是**纯判定** —— 调用方（`ReminderService`）本来就每分钟 tick 一次，
    所以不需要另开一个 30 分钟定时器 ✓（两个节拍会互相错位 ✗）。
    """
    if _in_quiet(now, quiet):
        return False
    if last_sent is None:
        return True
    return (now - last_sent) >= timedelta(minutes=WATER_INTERVAL_MIN)


def restock_body(items: list[dict], today: date | None = None) -> str:
    """Format current school-side stock alerts as separate renewal and purchase reminders."""
    as_of = today or date.today()
    renewals = [item for item in items if renewal_due(item, as_of)]
    purchases = [item for item in items if item not in renewals]
    lines = [_renewal_line(item, as_of) for item in renewals]
    lines.extend(_purchase_line(item, as_of) for item in purchases)
    return "\n".join(lines)


def _renewal_line(item: dict, today: date) -> str:
    """Format a membership due within the renewal window without assuming payment succeeded."""
    membership = InventoryModel.membership_of(item)
    expires_on = str(membership.get("expires_on") or "")
    days_left = membership_days_left(item, today)
    if days_left is None:
        return _purchase_line(item, today)
    if days_left < 0:
        timing = f"已过期 {-days_left} 天"
    elif days_left == 0:
        timing = "今天到期"
    else:
        timing = f"还有 {days_left} 天到期"
    next_step = "自动续费已开启，请核对扣款" if membership.get("auto_renew") else "请安排续费"
    return f"· 续费提醒：{item.get('name', '')}（{expires_on}，{timing}；{next_step}）"


def _purchase_line(item: dict, today: date) -> str:
    """Format a stock or product-expiry alert using the model's current derived status."""
    status = InventoryModel.effective_status(item, today)
    stock = InventoryModel.stock_text(item)
    return f"· 补买提醒：{item.get('name', '')}（剩 {stock} · {status}）"


# ── 自定义提醒（用户在日程里定的）────────────────────────────

def parse_notify_time(value: str) -> datetime | None:
    """Return UTC time; naive values mean local time, invalid values return None."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value).astimezone(UTC)
    except (ValueError, OverflowError, OSError):
        return None


def pending_custom_reminders(reminders: list[dict], now: datetime,
                             stale_cutoff: datetime) -> tuple[list[dict], list[str]]:
    """→ (该触发的, 该删除的)。

    失效（时间无法解析）与过期（超过 `stale_cutoff`）只进删除列表、不触发。
    """
    now = now.astimezone(UTC)
    stale_cutoff = stale_cutoff.astimezone(UTC)
    to_fire: list[dict] = []
    to_delete: list[str] = []
    for r in reminders:
        rid = r.get("id", "")
        notify_dt = parse_notify_time(r.get("notify_time", ""))
        if notify_dt is None or notify_dt < stale_cutoff:
            to_delete.append(rid)
            continue
        if now >= notify_dt:
            to_fire.append(r)
    return to_fire, to_delete


def expired_custom_reminder_ids(reminders: list[dict], now: datetime,
                                to_delete: list[str]) -> None:
    """保序追加无效或超过 1 天的提醒 id，不重复添加已有待删除项。"""
    cutoff = now.astimezone(UTC) - timedelta(days=1)
    seen = set(to_delete)
    for r in reminders:
        rid = r.get("id", "")
        notify_dt = parse_notify_time(r.get("notify_time", ""))
        if rid not in seen and (notify_dt is None or notify_dt < cutoff):
            to_delete.append(rid)
            seen.add(rid)


# ── 吃饭提醒（纯函数）────────────────────────────────────────

def meal_slot_due(now: datetime, sent: set[str]) -> list[tuple[str, str]]:
    """到点（11:40 / 16:40）且**今天这一顿还没提醒过** → `[(幂等键, 名称)]`。

    窗口：整点后 `MEAL_WINDOW_MINUTES` 分钟内算数（应用那时刚开也来得及），
    超过就当错过，**不补发** ✗ —— 下午三点提醒"该吃午饭"只会招烦。
    """
    today = now.date().isoformat()
    out: list[tuple[str, str]] = []
    for hour, minute, slot, label in MEAL_TIMES:
        key = f"{slot}@{today}"
        if key in sent:
            continue
        due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        late_min = (now - due).total_seconds() / 60
        if 0 <= late_min <= MEAL_WINDOW_MINUTES:
            out.append((key, label))
    return out
