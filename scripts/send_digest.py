"""Standalone daily digest email — runs on GitHub Actions at 7:55 AM Beijing time.

Reads JSON data files from the repo. No Qt dependencies.
Config via environment variables / GitHub Secrets:
  SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS
  SMTP_PORT=465 uses implicit TLS; other ports use STARTTLS (default: 587).
  DATA_DIR — path to data/ directory (default: ./data)
"""

import json
import logging
import math
import os
import smtplib
import sys
from datetime import date, datetime, timedelta, timezone
from email.mime.text import MIMEText
from pathlib import Path

# 让 `python scripts/send_digest.py`（CWD = 仓库根）也能 import src：
# 脚本目录会被放进 sys.path[0]，仓库根不在其中。
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models import semester_paths
from src.models.course_rules import is_active_week
from src.models.inventory import InventoryModel
from src.models.semester import week_number_for

PERIOD_TIMES = [
    ("08:30", "10:05"),
    ("10:25", "12:00"),
    ("13:30", "15:05"),
    ("15:25", "17:00"),
    ("18:30", "20:05"),
    ("20:10", "21:45"),
]

WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# 考试提醒阈值（天）——与 src/services/reminder_service.py 的 EXAM_DAYS 保持一致
EXAM_ALERT_DAYS = (14, 7, 3)

SMTP_SSL_PORT = 465
SMTP_PORT_MAX = 65535


logger = logging.getLogger(__name__)


def load_json(path: Path) -> dict:
    """读 JSON；文件不存在时返回空 dict。

    摘要脚本跑在 GitHub Actions 上，某个数据文件可能尚未生成
    （如新装的 exams.json）；缺文件不应让整封日报失败。
    """
    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
        if not isinstance(payload, dict):
            logger.error("数据文件根节点不是对象，按空数据继续: %s", path.name)
            return {}
        return payload
    except FileNotFoundError:
        logger.info("数据文件不存在，按空数据继续: %s", path.name)
        return {}
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        # 一个坏文件不能让整封日报发不出去（提示词/应用侧已有留档机制）
        logger.error("数据文件无法解析，按空数据继续: %s", path.name, exc_info=True)
        return {}


def _find_current_semester(courses_data: dict) -> dict | None:
    """校验注册表后按 id 查找；非法注册表告警并返回 None。"""
    current_id = courses_data.get("current_semester", "")
    semesters = courses_data.get("semesters", [])
    if not isinstance(current_id, str) or not current_id.strip():
        logger.warning("Invalid current_semester: expected a nonempty id")
        return None
    if not isinstance(semesters, list):
        logger.warning("Invalid semesters: expected a list")
        return None
    seen = set()
    current = None
    for semester in semesters:
        if not isinstance(semester, dict):
            logger.warning("Invalid semester: expected an object")
            return None
        semester_id = semester.get("id")
        if not isinstance(semester_id, str) or not semester_id.strip() or semester_id in seen:
            logger.warning("Invalid semester id: expected a unique nonempty string")
            return None
        seen.add(semester_id)
        if semester_id == current_id:
            current = semester
    return current


def _week_number_for(courses_data: dict, target: date) -> int | None:
    """目标日期属当前学期第几周；学期缺失/不合法/未开学/超出总周数返回 None。

    口径与桌面端**同一份实现**（`src/models/semester.py` 是纯函数、无 Qt）：
    此前这里是第三套算法，和状态栏 / 面板各算各的。
    """
    return week_number_for(_find_current_semester(courses_data), target)


def _digest_holidays(courses_data: dict) -> dict:
    """坏日历显式告警，按普通日期继续生成日报。"""
    holidays = courses_data.get("holidays", {})
    if not isinstance(holidays, dict):
        logger.warning("Invalid holidays: ignoring calendar overrides")
        return {}
    return holidays


def _is_off_day(courses_data: dict, target: date) -> bool:
    """只使用规范日期列表，坏条目告警后独立跳过。"""
    excluded = _digest_holidays(courses_data).get("excluded", [])
    if not isinstance(excluded, list):
        logger.warning("Invalid holidays.excluded: ignoring exclusions")
        return False
    valid_days = set()
    for day in excluded:
        parsed = _digest_date(day)
        if parsed is None or day != parsed.isoformat():
            logger.warning("Invalid holidays.excluded date: ignoring entry")
            continue
        valid_days.add(day)
    return target.isoformat() in valid_days


def _effective_day_of_week(courses_data: dict, target: date) -> int:
    """调休星期规范为 1..7 整数；坏值告警后使用自然星期。"""
    makeup = _digest_holidays(courses_data).get("makeup", {})
    if not isinstance(makeup, dict):
        logger.warning("Invalid holidays.makeup: ignoring makeup days")
        return target.isoweekday()
    value = makeup.get(target.isoformat(), target.isoweekday())
    try:
        value = int(value) if isinstance(value, str) else value
    except ValueError:
        value = None
    if type(value) is not int or not 1 <= value <= len(WEEKDAY_NAMES):
        logger.warning("Invalid makeup weekday: using the calendar weekday")
        return target.isoweekday()
    return value


def _digest_course_slots(course: dict) -> list[dict]:
    """保留起点有效的时段并排序；坏时段不会影响其它课程。"""
    slots = course.get("time_slots", [])
    if not isinstance(slots, list):
        logger.warning("Invalid time_slots: ignoring course times")
        return []
    valid = []
    for slot in slots:
        if not isinstance(slot, dict):
            logger.warning("Invalid time slot: ignoring entry")
            continue
        raw = slot.get("start")
        try:
            start = int(raw)
        except (TypeError, ValueError, OverflowError):
            logger.warning("Invalid time slot start: ignoring entry")
            continue
        if type(raw) not in (int, str) or start < 1:
            logger.warning("Invalid time slot start: expected a positive integer")
            continue
        valid.append((start, slot))
    return [slot for _, slot in sorted(valid, key=lambda pair: pair[0])]


def get_courses_for_date(courses_data: dict, target: date) -> list[dict]:
    """某天的课 —— 周次/单双周/排除周统一走 `models/course_rules.py`（唯一实现）。"""
    week_number = _week_number_for(courses_data, target)
    if week_number is None or _is_off_day(courses_data, target):
        return []

    day_of_week = _effective_day_of_week(courses_data, target)
    result = [
        c for c in courses_data.get("courses", [])
        if c.get("day_of_week") == day_of_week and is_active_week(c, week_number)
    ]

    def _start(course: dict) -> int | float:
        slots = _digest_course_slots(course)
        return int(slots[0]["start"]) if slots else math.inf

    result.sort(key=_start)
    return result


def is_habit_active_today(habit: dict, today: date) -> bool:
    today_str = today.isoformat()
    pu = habit.get("postpone_until")
    if pu:
        pu_date = pu[:10]
        if pu_date == today_str:
            return True
        if pu_date > today_str:
            return False

    if today_str in habit.get("canceled_on", []):
        return False

    schedule = habit.get("schedule", {"type": "interval", "value": 1, "unit": "day"})
    if schedule.get("type") == "weekly":
        return today.isoweekday() in schedule.get("days", [])
    else:
        if schedule.get("start_date"):
            try:
                start = date.fromisoformat(schedule["start_date"])
                delta = (today - start).days
                if delta < 0:
                    return False
                return delta % schedule.get("value", 1) == 0
            except (ValueError, TypeError):
                logger.debug("is_habit_active_today 中忽略异常", exc_info=True)
        return True


def is_habit_done_today(habit: dict, logs: dict, today: date) -> bool:
    habit_id = habit.get("id")
    if not isinstance(habit_id, str) or not habit_id.strip():
        logger.warning("Invalid habit id: treating completion as unknown")
        return False
    if not isinstance(logs, dict):
        logger.warning("Invalid habit logs: treating completion as unknown")
        return False
    day_log = logs.get(today.isoformat(), {})
    if not isinstance(day_log, dict):
        logger.warning("Invalid habit day log: treating completion as unknown")
        return False
    entry = day_log.get(habit_id, {})
    if not isinstance(entry, dict):
        logger.warning("Invalid habit log entry: treating completion as unknown")
        return False
    completed = entry.get("completed", False)
    if type(completed) is not bool:
        logger.warning("Invalid habit completed flag: expected a boolean")
        return False
    return completed


def beijing_today() -> date:
    return datetime.now(timezone(timedelta(hours=8))).date()


def _looks_like_exam(task: dict) -> bool:
    """旧数据的判定：标题或标签里带「考试」（与 reminder_service 保持一致）。"""
    text = task.get("title", "") + " " + " ".join(task.get("tags", []))
    return "考试" in text or "exam" in text.lower()


def collect_exam_items(tasks_data: dict, exams_data: dict) -> list[dict]:
    """考试来源：`exams.json`（权威）∪ 旧数据里当任务建的考试；按 (名称, 日期) 去重。"""
    items: dict[str, dict] = {}
    for e in exams_data.get("exams", []):
        _add_exam_item(items, e.get("course_name", ""), e.get("exam_date", ""))
    for t in tasks_data.get("tasks", []):
        if t.get("status") != "completed" and _looks_like_exam(t):
            _add_exam_item(items, t.get("title", ""), t.get("due_date", ""))
    return sorted(items.values(), key=lambda i: i["date"])


def _digest_date(value: object) -> date | None:
    """解析规范 ISO 日期前缀，兼容已有的日期时间字符串。"""
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value[:10])
    except ValueError:
        return None
    return day if value[:10] == day.isoformat() else None


def _add_exam_item(items: dict[str, dict], name: str, date_str: str) -> None:
    parsed_day = _digest_date(date_str)
    if not isinstance(name, str) or not name.strip() or parsed_day is None:
        logger.warning("Skipping invalid exam name/date")
        return
    name = name.strip()
    day = parsed_day.isoformat()
    key = f"{name}@{day}"
    items.setdefault(key, {"key": key, "name": name, "date": day})


def _load_semester_data(data_dir: Path) -> dict:
    """合并「学期注册表 + 当前学期的课程表」成一个 dict。

    按学期分文件后，`semesters` / `current_semester` 在 `semesters.json`，
    而 `courses` / `holidays` 在 `semesters/<当前学期>/courses.json`。
    本脚本**只读**，合并后其余取课表的辅助函数无需改动。
    """
    registry = load_json(semester_paths.registry_path(data_dir))
    merged = dict(load_json(semester_paths.resolve(data_dir, "courses.json")))
    merged["semesters"] = registry.get("semesters", [])
    merged["current_semester"] = registry.get("current_semester", "")
    return merged


def build_digest(data_dir: Path) -> str:
    """组装每日摘要文本（按分区拼接）。"""
    return _build_digest_for_date(data_dir, beijing_today())


def _build_digest_for_date(data_dir: Path, today: date) -> str:
    """Build all dated sections from the caller's single date sample."""
    today_str = today.isoformat()
    weekday = WEEKDAY_NAMES[today.weekday()]

    courses_data = _load_semester_data(data_dir)
    tasks_data = load_json(semester_paths.resolve(data_dir, "tasks.json"))
    habits_data = load_json(data_dir / "habits.json")
    daily_data = load_json(data_dir / "daily_logs.json")
    pending = [t for t in tasks_data.get("tasks", []) if t.get("status") != "completed"]
    exams = collect_exam_items(tasks_data, load_json(semester_paths.resolve(data_dir, "exams.json")))

    lines = [f"【每日日程】{today_str} {weekday}", ""]
    lines += _digest_summary(courses_data, pending, habits_data, today)
    lines += _digest_courses(courses_data, today)
    lines += _digest_plans(daily_data, today_str)
    lines += _digest_habits(habits_data, today)
    lines += _digest_urgent(pending, today)
    lines += _digest_exams(exams, today)
    lines += _digest_balance(data_dir)
    lines += _digest_expenses(data_dir, today_str)
    lines += _digest_shopping(data_dir)
    return "\n".join(lines)


def _digest_summary(courses_data: dict, pending: list, habits_data: dict, today) -> list[str]:
    threshold_3d = (today + timedelta(days=3)).isoformat()
    urgent_ddl = len([t for t in pending if t.get("due_date", "") and t["due_date"] < threshold_3d])
    logs = habits_data.get("logs", {})
    active_h = [h for h in habits_data.get("habits", []) if is_habit_active_today(h, today)]
    done_h = sum(1 for h in active_h if is_habit_done_today(h, logs, today))
    ddl_str = f" | ⚠ {urgent_ddl}项DDL" if urgent_ddl else ""
    return [
        f"📋 {len(get_courses_for_date(courses_data, today))}节课 | {done_h}/{len(active_h)}项日常{ddl_str}",
        "",
    ]


def _course_time_range(slots: list[dict]) -> str:
    """课程时间文本（` 08:30-10:05`）；坏节次返回空串。"""
    if not slots:
        return ""
    try:
        start = int(slots[0].get("start", 0)) - 1
        end = min(max(int(s.get("end", 0)) for s in slots) - 1, len(PERIOD_TIMES) - 1)
    except (TypeError, ValueError, KeyError, OverflowError):
        return ""
    if 0 <= start < len(PERIOD_TIMES) and 0 <= end < len(PERIOD_TIMES):
        return f" {PERIOD_TIMES[start][0]}-{PERIOD_TIMES[end][1]}"
    return ""


def _course_line(course: dict) -> str:
    """一节课在摘要里的一行：时间 + 地点 +（会点名标记）。"""
    slots = _digest_course_slots(course)
    time_str = _course_time_range(slots)
    # 教室在 time_slots[].location（与桌面端同一份数据）；course["location"] 只是旧字段
    location = (slots[0].get("location", "") if slots else "") or course.get("location", "")
    loc_str = f" ({location})" if location else ""
    # 会点名的课标出来：与桌面端同一份数据（course["reminders"]["attendance"]）
    mark = " · 会点名" if (course.get("reminders") or {}).get("attendance") else ""
    return f"  • {course.get('name', '')}{time_str}{loc_str}{mark}"


def _digest_courses(courses_data: dict, today) -> list[str]:
    lines = ["── 今日课程 ──"]
    courses = get_courses_for_date(courses_data, today)
    if not courses:
        lines.append("  （无课）")
        return lines
    lines += [_course_line(c) for c in courses]
    return lines


def _digest_plans(daily_data: dict, today_str: str) -> list[str]:
    plans_by_day = daily_data.get("plans")
    if not isinstance(plans_by_day, dict):
        return []
    plans = plans_by_day.get(today_str)
    if not isinstance(plans, list):
        return []
    plans = [p for p in plans if isinstance(p, dict)]
    if not plans:
        return []
    lines = ["", "── 今日计划 ──"]
    for p in plans:
        lines.append(f"  • 时段{p.get('time_slot', '?')}: {p.get('title', '')}")
    return lines


def _digest_habits(habits_data: dict, today) -> list[str]:
    logs = habits_data.get("logs", {})
    active = [(h, is_habit_done_today(h, logs, today))
              for h in habits_data.get("habits", []) if is_habit_active_today(h, today)]
    lines = ["", "── 今日习惯 ──"]
    if not active:
        lines.append("  （无）")
        return lines
    for h, done in active:
        rt = h.get("reminder_time", "")
        rt_str = f" ({rt})" if rt else ""
        lines.append(f"  {'✓' if done else '○'} {h.get('name', '')}{rt_str}")
    return lines


def _digest_urgent(pending: list, today) -> list[str]:
    threshold_3d = (today + timedelta(days=3)).isoformat()
    urgent = [t for t in pending if t.get("due_date", "") and t["due_date"] < threshold_3d]
    lines = ["", "── 即将截止的任务（3天内）──"]
    if not urgent:
        lines.append("  （无即将截止的任务）")
        return lines
    for t in sorted(urgent, key=lambda t: t.get("due_date", "")):
        lines.append(_urgent_line(t, today))
    return lines


def _urgent_line(t: dict, today) -> str:
    due_dt = _digest_date(t.get("due_date"))
    due = due_dt.isoformat() if due_dt else "?"
    if due_dt is None:
        days_left = "（日期无效）"
    elif due_dt < today:
        days_left = "（已过期）"
    elif due_dt == today:
        days_left = "（今天截止）"
    else:
        days_left = f"（{(due_dt - today).days}天后）"
    course = t.get("course_name", "") or ""
    c_str = f" [{course}]" if course else ""
    return f"  • {due}: {t.get('title', '')}{c_str} {days_left}"


def _digest_exams(exam_items: list[dict], today) -> list[str]:
    """考试分区：14 天内的考试按剩余天数升序列出。"""
    lines = ["", "── 考试提醒 ──"]
    alerts = []
    for e in exam_items:
        try:
            days_left = (date.fromisoformat(e["date"]) - today).days
        except ValueError:
            continue
        if 0 <= days_left <= max(EXAM_ALERT_DAYS):
            alerts.append((days_left, e))
    if not alerts:
        lines.append("  （近期无考试）")
        return lines
    for days_left, e in sorted(alerts, key=lambda x: x[0]):
        lines.append(f"  • ⚠ 距「{e['name']}」还有 {days_left} 天（{e['date']}）")
    return lines


def _balance_values(balance: str, threshold: str) -> tuple[float, float] | None:
    """余额须为有限数值；阈值还须非负，空阈值兼容为零。"""
    try:
        b = float(balance)
        t = float(threshold) if threshold else 0
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(b) and math.isfinite(t)) or t < 0:
        return None
    return b, t


def _digest_balance(data_dir: Path) -> list[str]:
    """余额分区：可选配置缺失则跳过，坏配置明确提示。"""
    try:
        import configparser
        config = configparser.ConfigParser()
        config.read(data_dir / "settings.ini", encoding="utf-8")
        bal_lines = []
        for key, label in [("campus_card", "校园卡"), ("water_card", "水卡"), ("electricity", "电费")]:
            bal = config.get("Balance", f"{key}_balance", fallback="")
            thr = config.get("Balance", f"{key}_threshold", fallback="")
            if not bal:
                continue
            values = _balance_values(bal, thr)
            if values is None:
                bal_lines.append(f"  {label}: 配置无效")
                continue
            b, t = values
            s = f"  {label}: ¥{b:.1f}"
            if b <= t:
                s += f" ⚠ 不高于阈值 {t:.0f} 元"
            bal_lines.append(s)
        if not bal_lines:
            return []
        return ["", "── 余额 ──", *bal_lines]
    except Exception:
        logger.debug("_digest_balance 中忽略异常", exc_info=True)
        return ["", "── 余额 ──", "  （余额配置无法读取）"]


def _expense_number(value: object) -> float | None:
    """Accept finite numeric values and strings, excluding booleans."""
    if isinstance(value, bool):
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return amount if math.isfinite(amount) else None


def _expense_record(record: object) -> dict | None:
    """Normalize one record without changing the loaded data."""
    if not isinstance(record, dict):
        return None
    day = _digest_date(record.get("date"))
    amount = _expense_number(record.get("amount", 0))
    if day is None or amount is None:
        return None
    return {**record, "date": day.isoformat(), "amount": amount}


def _records_on(expenses: dict, day: str, prefix_len: int) -> list[dict]:
    """取日期合法且金额有限的条目（prefix_len=10 按天，=7 按月）。"""
    return [record for item in expenses.get("records", [])
            if (record := _expense_record(item)) is not None
            and record["date"][:prefix_len] == day[:prefix_len]]


def _expense_lines(today_records: list, month_records: list, expenses: dict) -> list[str]:
    budget_data = expenses.get("budget")
    budget = _expense_number(budget_data.get("monthly")) if isinstance(budget_data, dict) else None
    budget_str = f" / 预算 ¥{budget:.0f}" if budget else ""
    return [
        "", "── 支出 ──",
        f"  今日: ¥{sum(r.get('amount', 0) for r in today_records):.1f}（{len(today_records)}笔）",
        f"  本月: ¥{sum(r.get('amount', 0) for r in month_records):.1f}{budget_str}",
    ]


def _digest_expenses(data_dir: Path, today_str: str) -> list[str]:
    try:
        expenses = load_json(data_dir / "expenses.json")
        month_records = _records_on(expenses, today_str, 7)
        today_records = [r for r in month_records if r["date"] == today_str]
        if not today_records:
            return []
        return _expense_lines(today_records, month_records, expenses)
    except Exception:
        logger.debug("_digest_expenses 中忽略异常", exc_info=True)
        return []


def _shopping_needed(item: dict, index: int) -> bool:
    """Keep an invalid item from hiding other shopping needs."""
    item_id = index
    try:
        item_id = item.get("id", index)
        return (item.get("status") == "need"
                or InventoryModel.effective_status(item) in ("需购", "不足"))
    except Exception:
        logger.warning("Skipping invalid inventory item %s", item_id, exc_info=True)
        return False


def _digest_shopping(data_dir: Path) -> list[str]:
    try:
        # 状态按**当前日期**重算（会员到期 / 保质期 / 预计用完）；旧数据里的 "need" 兼容保留
        needs = [item for index, item in enumerate(
            load_json(data_dir / "inventory.json").get("items", []))
            if _shopping_needed(item, index)]
        if not needs:
            return []
        lines = ["", "── 购物需求 ──"]
        for i in needs:
            cat = i.get("category", "")
            lines.append(f"  • {i.get('name', '')}{f' [{cat}]' if cat else ''}")
        return lines
    except Exception:
        logger.debug("_digest_shopping 中忽略异常", exc_info=True)
        return []


def _smtp_port() -> int:
    """Parse and validate the configured TCP port before opening a socket."""
    try:
        port = int(os.environ.get("SMTP_PORT", "587"))
    except ValueError:
        port = 0
    if not 0 < port <= SMTP_PORT_MAX:
        raise ValueError("SMTP_PORT must be an integer between 1 and 65535")
    return port


def send_email(subject: str, body: str) -> None:
    host = os.environ.get("SMTP_HOST", "smtp.qq.com")
    user = os.environ.get("SMTP_USER", "")
    pwd = os.environ.get("SMTP_PASS", "")

    if not user or not pwd:
        print("ERROR: SMTP_USER or SMTP_PASS not set")
        raise SystemExit(1)

    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = user

    try:
        port = _smtp_port()
        smtp_class = smtplib.SMTP_SSL if port == SMTP_SSL_PORT else smtplib.SMTP
        with smtp_class(host, port, timeout=15) as s:
            if port != SMTP_SSL_PORT:
                s.starttls()
            s.login(user, pwd)
            s.send_message(msg)
        print(f"Email sent: {subject}")
    # CLI boundary: diagnose configuration/SMTP failures and report a failed job.
    except Exception as e:
        print(f"ERROR sending email: {e}")
        raise SystemExit(1) from e


def main() -> None:
    data_dir = Path(os.environ.get("DATA_DIR", "data"))
    if not data_dir.is_dir():
        print(f"Data directory not found: {data_dir}")
        raise SystemExit(1)

    today = beijing_today()
    today_str = today.isoformat()
    weekday = WEEKDAY_NAMES[today.weekday()]

    body = _build_digest_for_date(data_dir, today)
    send_email(f"每日日程 - {today_str} {weekday}", body)


if __name__ == "__main__":
    main()
