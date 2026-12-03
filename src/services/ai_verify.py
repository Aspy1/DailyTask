"""AI 动作的**回执**与**领域验收**（专项审查 §3.2 / §3.3 的第一步，2026-10-19）。

为什么需要：命令返回 `OK` 只说明"handler 没报错"，**不说明用户要的状态成立了**
（审查 §2.2："格式正确、写盘成功、业务意图正确是不同层次"）。
所以执行之后要**回读数据**、按**确定性规则**判一次，把结论回喂给模型 ——
它才有机会针对差异返工 ✓。

判据一律是"读 JSON 比字段"，**不请模型自查** ✓（§2.3：模型不能自填"验证通过"当证据）。

范围：审查 §6 建议的**最小垂直链路** —— 扣减 / 移动 / 计划完成。
**没写验收器的操作明说"未验收"**，不假装通过 ✗（那比没有验收更糟）。

状态取值（§3.2）：
- `verified`      目标状态成立 ✓
- `verified_noop` 目标**本来就已经满足** —— 不是失败（§2.1：验证后的无变化也算成功）
- `mismatch`      状态**不成立** → 模型该针对差异返工（不是重复原命令）
- `failed`        命令自己就报错了（handler / 校验拒绝）
- `unverified`    没有验收器 / 读不到数据 → **不许当成通过** ✗
"""

import logging
import shlex
from datetime import date
from pathlib import Path

from src.models.coerce import as_int
from src.services.ai_verify_finance import check_finance_set as _check_finance_set
from src.services.ai_verify_read import (
    item as _item,
)
from src.services.ai_verify_read import (
    read_checked as _read_checked,
)
from src.services.ai_verify_read import (
    read_path as _read_path,
)
from src.services.ai_verify_read import (
    read_semester as _read_semester,
)
from src.services.ai_verify_read import (
    read_semester_checked as _read_semester_checked,
)
from src.services.ai_verify_receipt import created_id as _created_id

logger = logging.getLogger(__name__)

VERIFIED = "verified"
NOOP = "verified_noop"
MISMATCH = "mismatch"
FAILED = "failed"
UNVERIFIED = "unverified"

# 这些验收器的判据是"写后的绝对值"，不依赖执行前快照。
_BEFORE_OPTIONAL = frozenset({"finance_set"})

def parse_command(command: str) -> tuple[str, dict[str, str]]:
    """Parse CLI evidence without losing quoted, empty, or option-like values."""
    try:
        parts = shlex.split(str(command or ""))
    except ValueError:
        return "", {}
    for i, token in enumerate(parts):
        if token.endswith("actions.py") and i + 1 < len(parts):
            return parts[i + 1], _parse_options(parts[i + 2:])
    return "", {}


def _parse_options(parts: list[str]) -> dict[str, str]:
    """Read both --key=value and --key value from tokenized evidence."""
    args: dict[str, str] = {}
    index = 0
    while index < len(parts):
        token = parts[index]
        index += 1
        if not token.startswith("--"):
            continue
        key, separator, value = token[2:].partition("=")
        key = key.replace("-", "_")
        if not separator:
            if index >= len(parts) or parts[index].startswith("--"):
                continue
            value = parts[index]
            index += 1
        args[key.replace("-", "_")] = value
    return args


def _read(data_dir: Path, name: str) -> dict:
    """读一个数据文件；读不到 → 空 dict（验收读不到就报"未验收"，不猜 ✗）。"""
    return _read_path(Path(data_dir) / name)


def observe(command: str, data_dir: Path) -> dict:
    """执行**之前**记下这条命令关心的字段（回执的 `before`，也是"本来已满足"的判据）。"""
    operation, args = parse_command(command)
    if not data_dir:
        return {}
    return _OBSERVERS.get(operation, _no_state)(args, data_dir)


def _no_state(args: dict, data_dir: Path) -> dict:
    return {}


def _observe_consume(args: dict, data_dir: Path) -> dict:
    item = _item(_read(data_dir, "inventory.json"), args.get("id", ""))
    return {"remaining_doses": item.get("remaining_doses")} if item else {}


def _observe_update_item(args: dict, data_dir: Path) -> dict:
    from src.services.ai_verify_inventory import observe_update_item

    return observe_update_item(args, data_dir)


def _observe_complete_plan(args: dict, data_dir: Path) -> dict:
    data = _read_checked(Path(data_dir) / "daily_logs.json")
    index = as_int(args.get("index", "-1"))
    if data is None or index is None or index < 0:
        return {}
    plans = (data.get("plans") or {}).get(args.get("date", ""))
    if not isinstance(plans, list) or index >= len(plans) or not isinstance(plans[index], dict):
        return {}
    return {"done": plans[index].get("done") is True}


def _observe_add_item(args: dict, data_dir: Path) -> dict:
    items = _read(data_dir, "inventory.json").get("items") or []
    return {"count": len(items)}


def _observe_add_task(args: dict, data_dir: Path) -> dict:
    tasks = _read_semester(data_dir, "tasks.json").get("tasks") or []
    return {"count": len(tasks)}


def _observe_delete_item(args: dict, data_dir: Path) -> dict:
    items = _read(data_dir, "inventory.json").get("items") or []
    return {"exists": any(it.get("id") == args.get("id") for it in items)}


def _observe_complete_task(args: dict, data_dir: Path) -> dict:
    data = _read_semester(data_dir, "tasks.json")
    tid = args.get("id", "")
    task = next((t for t in data.get("tasks") or [] if t.get("id") == tid), {})
    return {"exists": bool(task), "completed": task.get("status") == "completed"}


def _label_item(args: dict, data_dir: Path) -> str:
    item = _item(_read(data_dir, "inventory.json"), args.get("id", ""))
    return str(item.get("name") or "")


def _label_course(args: dict, data_dir: Path) -> str:
    return str(_course_by_id(data_dir, args.get("id", "")).get("name") or "")


def _label_plan_index(args: dict, data_dir: Path) -> str:
    plans = (_read(data_dir, "daily_logs.json").get("plans") or {}).get(args.get("date", ""))
    try:
        return str((plans or [])[int(args.get("index", "-1"))].get("title") or "")
    except (IndexError, ValueError):
        return ""


def _label_title_or_date(args: dict, data_dir: Path) -> str:
    return str(args.get("title") or args.get("date") or "")


def _label_note(args: dict, data_dir: Path) -> str:
    return str(args.get("note") or "")


def _label_task(args: dict, data_dir: Path) -> str:
    tid = args.get("id", "")
    data = _read_semester(data_dir, "tasks.json")
    for task in (data.get("tasks") or []) + (data.get("archived") or []):
        if task.get("id") == tid:
            return str(task.get("title") or "")
    return ""


def label_of(command: str, data_dir: Path) -> str:
    """这条命令操作的**对象名**（事实行要写"哪个东西"）。读不到 → 空串。

    ⚠ 必须在**执行前**取：像 `delete_item` 执行完，对象就没了 ✗。
    """
    operation, args = parse_command(command)
    fallback = str(args.get("name") or "")
    if not data_dir:
        return fallback
    labeler = _LABELERS.get(operation)
    if labeler is None:
        return fallback
    try:
        return labeler(args, data_dir) or fallback
    except Exception:
        logger.exception("验收标签读取失败（%s）", operation)
        return fallback


def check(command: str, before: dict, result: str, data_dir: Path) -> tuple[str, str]:
    """执行**之后**回读数据验收 → `(状态, 给模型看的一句话)`。

    ⚠ 顺序：**命令自己报错就不用再验收**（`failed`）—— 别把"执行失败"说成"验收不通过"。
    验收器按**操作**查表（`_CHECKS`）；没登记的操作明说"未验收" ✗（不许当成通过）。
    """
    operation, args = parse_command(command)
    ok = str(result) == "OK" or str(result).startswith("OK ")
    if not ok:
        return FAILED, f"命令没成功（{str(result)[:80]}）"
    verifier = _CHECKS.get(operation)
    if verifier is None:
        return UNVERIFIED, "未验收（这条命令没有验收器）"
    new_id = _created_id(operation, str(result))
    if new_id:
        args = {**args, "_created_id": new_id}
    if not data_dir:
        return UNVERIFIED, "未验收（读不到数据，没法核对）"
    if not before and operation not in _BEFORE_OPTIONAL:
        return UNVERIFIED, "未验收（读不到数据，没法核对）"
    try:
        return verifier(before, args, data_dir)
    except Exception:
        logger.exception("验收器异常（%s）", operation)
        return UNVERIFIED, "验收器异常，未核验"


def _check_add_item(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    """新增物品：**数量增加 + 名字对得上**（同名不同位置是两件独立物品）。"""
    name = args.get("name", "")
    items = _read(data_dir, "inventory.json").get("items") or []
    hit = any(it.get("name") == name for it in items)
    if len(items) > int(before.get("count", -1)) and hit:
        return VERIFIED, f"「{name}」在清单里"
    return MISMATCH, f"清单里找不到新写入的「{name}」"


def _check_add_task(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    """记作业：**数量增加 + 标题对得上 + 显式字段回读**（审计 2026-11-21 P1）。

    原来只核"列表里有没有这个标题" —— `--due` / `--course` / `--priority` 写错
    照样报"验收通过"，用户看到的是"AI 说记好了"。这里按命令**真传了**的字段逐个比对，
    并且与写入端**同一口径**归一化（`parse_date` / 课程名匹配，`ERRORS #060`）。
    """
    title = args.get("title", "")
    tasks = _read_semester(data_dir, "tasks.json").get("tasks") or []
    hit = next((t for t in tasks if t.get("title") == title), None)
    if len(tasks) <= int(before.get("count", -1)) or hit is None:
        return MISMATCH, f"作业列表里找不到新写入的「{title}」"
    problems = _task_field_problems(args, hit)
    if problems:
        return MISMATCH, "；".join(problems)
    return VERIFIED, f"作业「{title}」在列表里" + _detail(args, hit, ("due", "course", "priority"))


def _task_field_problems(args: dict, task: dict) -> list[str]:
    """按命令**显式传入**的字段比对落盘值（没传的字段不要求）。

    ⚠ `--due` 必须与写入端**同一口径**归一化（`parse_date`，`ERRORS #060`）：
    命令里是 `2026-11-24T09:30`，落盘可能是 `2026-11-24T09:30:00`，
    拿原文比对会误报"截止时间是 None"。
    """
    from scripts.actions_core import parse_date

    due = args.get("due")
    want_due = parse_date(due) if due else None
    got_due = parse_date(task.get("due_date")) if task.get("due_date") else None
    checks = (
        None if want_due is None else
        (None if _same_moment(want_due, got_due) else f"截止时间是 {task.get('due_date')}"),
        _field_problem("课程", args.get("course"), task.get("course_name")),
        _field_problem("优先级", args.get("priority"), task.get("priority")),
        _field_problem("备注", args.get("notes"), task.get("notes")),
    )
    return [problem for problem in checks if problem]


def _same_moment(want: str, got: str | None) -> bool:
    """日期/时间串比较：缺秒的 `…T09:30` 与 `…T09:30:00` 算同一个时刻。

    ⚠ 必须是**边界前缀**：旧实现 `got.startswith(want)` 让 `want="2026-11-2"`
    也能匹配 `"2026-11-24T09:30"`（复盘 565 实测误判通过）。
    """
    w = str(want or "")
    g = str(got or "")
    if not w or not g:
        return False
    if g == w:
        return True
    if not g.startswith(w):
        return False
    return g[len(w)] in ("T", " ", ":")


def _check_complete_task(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    """完成作业：任务必须在 `archived` 里且状态为 completed。"""
    tid = args.get("id", "")
    data = _read_semester(data_dir, "tasks.json")
    archived = next((t for t in data.get("archived") or []
                     if t.get("id") == tid and t.get("status") == "completed"), None)
    if archived:
        if before.get("completed"):
            return NOOP, "这条作业本来就已经完成"
        return VERIFIED, f"作业「{archived.get('title', '')}」已完成"
    if any(t.get("id") == tid for t in data.get("tasks") or []):
        return MISMATCH, f"作业 {tid} 还在待办里"
    return MISMATCH, f"作业 {tid} 不在列表里"


def _check_delete_item(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    """删物品：**读取成功**且那条真的没了（读不到只能报未验收）。"""
    iid = args.get("id", "")
    data = _read_checked(Path(data_dir) / "inventory.json")
    if data is None:
        return UNVERIFIED, "验收读不到 inventory.json，无法确认删除结果"
    items = data.get("items")
    if not isinstance(items, list):
        return UNVERIFIED, "inventory.json 的 items 结构不对，无法确认删除结果"
    gone = not any(it.get("id") == iid for it in items if isinstance(it, dict))
    if gone and before.get("exists"):
        return VERIFIED, f"{iid} 已删除"
    if not gone:
        return MISMATCH, f"{iid} 还在，没删掉"
    return NOOP, f"本来就没有 {iid}"


def _check_update_item(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    from src.services.ai_verify_inventory import check_update_item

    return check_update_item(before, args, data_dir)


def _consume_amount(args: dict) -> int | None:
    amount = as_int(args.get("amount", "1"))
    return amount if amount is not None and amount > 0 else None


def _check_consume(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    """扣减：余量必须**正好**少掉 `--amount`（默认 1）。

    ⚠ 特别注意"命令说 OK 但余量没变" —— 那是**不一致**，不是"无变化也算成功" ✗。
    """
    amount = _consume_amount(args)
    if amount is None:
        return UNVERIFIED, f"扣减量不是有效正整数（{args.get('amount')!r}），未验收"
    data = _read_checked(Path(data_dir) / "inventory.json")
    if data is None:
        return UNVERIFIED, "验收读不到 inventory.json，无法确认扣减结果"
    item = _item(data, args.get("id", ""))
    if not item:
        return MISMATCH, f"物品 {args.get('id', '')} 不在了"
    return _consume_verdict(before.get("remaining_doses"), item.get("remaining_doses"), amount)


def _consume_verdict(was: object, now: object, amount: int) -> tuple[str, str]:
    if (not isinstance(was, int) or isinstance(was, bool)
            or not isinstance(now, int) or isinstance(now, bool)):
        return UNVERIFIED, "余量字段读不到，未验收"
    if now == was - amount:
        return VERIFIED, f"余量 {was} → {now}（正好扣了 {amount}）"
    if now == was:
        return MISMATCH, f"命令说成功，但余量还是 {now}（没扣掉）"
    return MISMATCH, f"余量变成了 {now}，期望 {was - amount}（扣减量对不上）"


def _check_location(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    """移动：位置必须等于**归一化之后**的目标位置（词表口径见 `canonical_location`）。"""
    from src.models.inventory import canonical_location

    item = _item(_read(data_dir, "inventory.json"), args.get("id", ""))
    if not item:
        return MISMATCH, f"物品 {args.get('id', '')} 不在了"
    want = canonical_location(args.get("location", ""))
    now = str(item.get("location") or "")
    if now == want:
        if before.get("location") == want:
            return NOOP, f"位置本来就是「{want}」（没变化，不算失败）"
        return VERIFIED, f"位置 {before.get('location') or '（空）'} → {now}"
    return MISMATCH, f"位置还是「{now}」，期望「{want}」"


def _check_complete_plan(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    """计划完成：那一条的 `done` 必须为真（索引/布尔都严格）。"""
    data = _read_checked(Path(data_dir) / "daily_logs.json")
    index = as_int(args.get("index", "-1"))
    if data is None:
        return UNVERIFIED, "验收读不到 daily_logs.json，无法确认计划状态"
    plans = (data.get("plans") or {}).get(args.get("date", ""))
    if index is None or index < 0 or not isinstance(plans, list) or index >= len(plans):
        return MISMATCH, "那条计划不在了"
    plan = plans[index]
    if not isinstance(plan, dict):
        return UNVERIFIED, "计划记录结构不对，未验收"
    if plan.get("done") is True:
        if before.get("done") is True:
            return NOOP, "那条计划本来就是完成状态"
        return VERIFIED, "计划已标记完成"
    return MISMATCH, "那条计划**没有**被标记完成"


# ── 课程表 ──────────────────────────────────────────────────

def _courses(data_dir: Path) -> list[dict]:
    return _read_semester(data_dir, "courses.json").get("courses") or []


def _course_by_id(data_dir: Path, cid: str) -> dict:
    return next((c for c in _courses(data_dir) if c.get("id") == cid), {})


def _observe_add_course(args: dict, data_dir: Path) -> dict:
    return {"count": len(_courses(data_dir))}


def _observe_update_course(args: dict, data_dir: Path) -> dict:
    course = _course_by_id(data_dir, args.get("id", ""))
    if not course:
        return {}
    return {
        "name": course.get("name"),
        "day": course.get("day_of_week"),
        "weeks": course.get("weeks"),
        "slots": [(s.get("start"), s.get("end"))
                  for s in course.get("time_slots") or []],
        "parity": course.get("week_parity"),
        "teacher": course.get("teacher"),
        "location": course.get("location"),
    }


def _observe_delete_course(args: dict, data_dir: Path) -> dict:
    return {"exists": bool(_course_by_id(data_dir, args.get("id", "")))}


# ── 考研备考（11408）─────────────────────────────────────────

def _check_add_course(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    """新增课程：**数量增加 + 名称对得上 + 显式字段回读**（审计 2026-11-21 P1）。

    原来只看名称 —— `--day` / `--slots` / `--location` 写错照样"验收通过"。
    """
    name = args.get("name", "")
    courses = _courses(data_dir)
    hit = next((c for c in courses if c.get("name") == name), None)
    if len(courses) <= int(before.get("count", -1)) or hit is None:
        return MISMATCH, f"课程表里找不到新写入的「{name}」"
    problems = _course_field_problems(args, hit)
    if problems:
        return MISMATCH, "；".join(problems)
    return VERIFIED, f"课程「{name}」已写入{_course_slot_text(args, hit)}"


def _course_field_problems(args: dict, hit: dict) -> list[str]:
    """按命令**显式传入**的字段比对落盘值（新增与修改共用同一套）。"""
    weeks = hit.get("weeks") or {}
    slot = (hit.get("time_slots") or [{}])[0]
    checks = (
        _field_problem("名称", args.get("name"), hit.get("name")),
        _field_problem("星期", args.get("day"), hit.get("day_of_week")),
        _field_problem("单双周", args.get("parity"), hit.get("week_parity")),
        _field_problem("教师", args.get("teacher"), hit.get("teacher")),
        _field_problem("地点", args.get("location"), slot.get("location")),
        _field_problem("周次", args.get("weeks"), f"{weeks.get('start')}-{weeks.get('end')}"),
        _field_problem("节次", args.get("slots"), f"{slot.get('start')}-{slot.get('end')}"),
    )
    return [problem for problem in checks if problem]


def _course_slot_text(args: dict, hit: dict) -> str:
    """回执里附上**回读到的**星期与节次（用户要看"排到哪了"）。"""
    if not args.get("slots"):
        return ""
    slot = (hit.get("time_slots") or [{}])[0]
    return f"（第 {hit.get('day_of_week')} 天 {slot.get('start')}-{slot.get('end')} 节）"


def _field_problem(label: str, want, actual) -> str | None:
    """只在命令**显式传了**这个字段时比较；不一致时返回一句可读的差异。"""
    if want in (None, ""):
        return None
    return None if str(want) == str(actual) else f"{label}是 {actual}"


def _check_update_course(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    """改课程：逐个核对**显式传入**的字段（没传的字段不该被改）。"""
    course = _course_by_id(data_dir, args.get("id", ""))
    if not course:
        return MISMATCH, f"课程 {args.get('id', '')} 不在了"
    weeks = course.get("weeks") or {}
    slot = (course.get("time_slots") or [{}])[0]
    checks = (
        _field_problem("名称", args.get("name"), course.get("name")),
        _field_problem("星期", args.get("day"), course.get("day_of_week")),
        _field_problem("单双周", args.get("parity"), course.get("week_parity")),
        _field_problem("教师", args.get("teacher"), course.get("teacher")),
        _field_problem("地点", args.get("location"), course.get("location")),
        _field_problem("周次", args.get("weeks"),
                       f"{weeks.get('start')}-{weeks.get('end')}"),
        _field_problem("节次", args.get("slots"),
                       f"{slot.get('start')}-{slot.get('end')}"),
    )
    problems = [problem for problem in checks if problem]
    if problems:
        return MISMATCH, "；".join(problems)
    return VERIFIED, f"课程 {args.get('id', '')} 的改动已核对"


def _check_delete_course(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    cid = args.get("id", "")
    data = _read_semester_checked(data_dir, "courses.json")
    if data is None:
        return UNVERIFIED, "验收读不到课程表，无法确认删除结果"
    courses = data.get("courses")
    if not isinstance(courses, list):
        return UNVERIFIED, "课程表的 courses 结构不对，无法确认删除结果"
    gone = not any(c.get("id") == cid for c in courses if isinstance(c, dict))
    if gone and before.get("exists"):
        return VERIFIED, f"课程 {cid} 已删除"
    if not gone:
        return MISMATCH, f"课程 {cid} 还在，没删掉"
    return NOOP, f"本来就没有课程 {cid}"


# ── 考试 / 习惯 / 课程 / 日程计划 ────────────────────────────
# 这一族的验收器搬去 `ai_verify_plans.py`（本文件已超过 800 行上限，Q-A1）。
# 这里只做**再导出**：`_OBSERVERS` / `_CHECKS` 与既有调用点都不用改。
from src.services.ai_verify_plans import (  # noqa: E402, F401
    PLAN_FIELDS,
    check_add_exam,
    check_add_habit,
    check_add_plan,
    check_delete_plan,
    check_log_habit,
    check_replace_plans,
    observe_add_exam,
    observe_add_habit,
    observe_add_plan,
    observe_delete_plan,
    observe_log_habit,
    observe_replace_plans,
)


def _detail(args: dict, record: dict, fields: tuple[str, ...]) -> str:
    """把关**回读到的**值附在回执后面（用户要看的是"写成了什么"，不是"写没写"）。"""
    pairs = {"due": ("截止", record.get("due_date")),
             "course": ("课程", record.get("course_name")),
             "priority": ("优先级", record.get("priority"))}
    shown = [f"{pairs[key][0]} {pairs[key][1]}" for key in fields
             if key in args and pairs[key][1] not in (None, "")]
    return f"（{' · '.join(shown)}）" if shown else ""


# ── 记账 / 存钱 / 财务 / 位置 ────────────────────────────────

def _observe_add_expense(args: dict, data_dir: Path) -> dict:
    return {"count": len(_read(data_dir, "expenses.json").get("records") or [])}


def _check_add_expense(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    records = _read(data_dir, "expenses.json").get("records") or []
    try:
        want = float(args.get("amount", "0"))
    except ValueError:
        return UNVERIFIED, "未验收（amount 不是数字）"
    day = args.get("date") or date.today().isoformat()
    hit = any(abs(float(r.get("amount") or 0) - want) < 0.005
              and str(r.get("date") or "")[:10] == day for r in records)
    if len(records) > int(before.get("count", -1)) and hit:
        return VERIFIED, f"支出 ¥{want:.2f}（{day}）已写入"
    return MISMATCH, "支出记录里找不到这一笔"


def _observe_add_saving(args: dict, data_dir: Path) -> dict:
    day = args.get("date") or date.today().isoformat()
    savings = (_read(data_dir, "daily_logs.json").get("savings") or {}).get(day) or []
    return {"count": len(savings)}


def _check_add_saving(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    day = args.get("date") or date.today().isoformat()
    try:
        want = float(args.get("amount", "0"))
    except ValueError:
        return UNVERIFIED, "未验收（amount 不是数字）"
    savings = (_read(data_dir, "daily_logs.json").get("savings") or {}).get(day) or []
    hit = any(abs(float(s.get("amount") or 0) - want) < 0.005 for s in savings)
    if len(savings) > int(before.get("count", -1)) and hit:
        return VERIFIED, f"存钱 ¥{want:.2f}（{day}）已写入"
    return MISMATCH, "存钱记录里找不到这一笔"


def _observe_delete_expense(args: dict, data_dir: Path) -> dict:
    return {"exists": any(r.get("id") == args.get("id")
                          for r in _read(data_dir, "expenses.json").get("records") or [])}


def _check_delete_expense(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    rid = args.get("id", "")
    data = _read_checked(Path(data_dir) / "expenses.json")
    if data is None:
        return UNVERIFIED, "验收读不到 expenses.json，无法确认删除结果"
    records = data.get("records")
    if not isinstance(records, list):
        return UNVERIFIED, "expenses.json 的 records 结构不对，无法确认删除结果"
    gone = not any(r.get("id") == rid for r in records if isinstance(r, dict))
    if gone and before.get("exists"):
        return VERIFIED, f"支出 {rid} 已删除"
    if not gone:
        return MISMATCH, f"支出 {rid} 还在，没删掉"
    return NOOP, f"本来就没有支出 {rid}"


def _observe_finance_set(args: dict, data_dir: Path) -> dict:
    return {"finance": dict(_read(data_dir, "expenses.json").get("finance") or {})}


def _observe_add_location(args: dict, data_dir: Path) -> dict:
    return {"locations": list(_read(data_dir, "inventory.json").get("locations") or [])}


def _check_add_location(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    from src.models.inventory import canonical_location

    want = canonical_location(args.get("name", ""))
    data = _read_checked(Path(data_dir) / "inventory.json")
    if data is None:
        return UNVERIFIED, "验收读不到 inventory.json，无法确认位置清单"
    raw = data.get("locations")
    if not isinstance(raw, list):
        return UNVERIFIED, "位置清单结构不对，未验收"
    locations = [canonical_location(str(item)) for item in raw if isinstance(item, str)]
    before_locations = [canonical_location(str(item))
                        for item in (before.get("locations") or []) if isinstance(item, str)]
    if want in locations:
        if want in before_locations:
            return NOOP, f"位置「{want}」本来就在清单里"
        return VERIFIED, f"位置「{want}」已加入清单"
    return MISMATCH, f"位置清单里找不到「{want}」"


def _observe_set_locations(args: dict, data_dir: Path) -> dict:
    data = _read_checked(Path(data_dir) / "inventory.json")
    raw = data.get("locations") if data is not None else None
    return {"locations": list(raw)} if isinstance(raw, list) else {}


def _check_set_locations(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    from src.models.inventory import InventoryModel

    data = _read_checked(Path(data_dir) / "inventory.json")
    if data is None:
        return UNVERIFIED, "验收读不到 inventory.json，无法确认位置清单"
    raw = [v for v in str(args.get("values", "")).split(",")]
    want = InventoryModel.normalize_locations(raw)   # 与写入端同一套规则（复盘 595）
    got = data.get("locations")
    if not isinstance(got, list):
        return UNVERIFIED, "位置清单结构不对，未验收"
    if got == want:
        return VERIFIED, f"位置清单已设为 {len(got)} 项"
    return MISMATCH, f"位置清单是 {got}，期望 {want}"


def summarize(verdicts: list[tuple[str, str]]) -> str:
    """把一批验收结论拼成给模型看的一段（附在工具结果后面）。"""
    if not verdicts:
        return ""
    return "\n[验收]\n" + "\n".join(f"  {state}: {detail}" for state, detail in verdicts)


def mismatches(verdicts: list[tuple[str, str]]) -> list[str]:
    """**没达到预期**的那些（`mismatch`）—— 给"汇报权归代码"用。

    `failed` 不在这里：命令自己报错已经由写失败那条路径汇报了（别重复报）。
    """
    return [detail for state, detail in verdicts if state == MISMATCH]


_LABELERS = {
    "consume": _label_item,
    "update_item": _label_item,
    "delete_item": _label_item,
    "update_course": _label_course,
    "add_exam": lambda args, _d: str(args.get("course") or ""),
    "add_plan": _label_title_or_date,
    "replace_plans": _label_title_or_date,
    "add_expense": _label_note,
    "add_saving": _label_note,
    "complete_plan": _label_plan_index,
    "delete_plan": _label_plan_index,
    "complete_task": _label_task,
}


_OBSERVERS = {
    "consume": _observe_consume,
    "update_item": _observe_update_item,
    "complete_plan": _observe_complete_plan,
    "add_item": _observe_add_item,
    "add_task": _observe_add_task,
    "delete_item": _observe_delete_item,
    "complete_task": _observe_complete_task,
    # 课程 / 考试 / 习惯 / 日程
    "add_course": _observe_add_course,
    "update_course": _observe_update_course,
    "delete_course": _observe_delete_course,
    "add_exam": observe_add_exam,
    "add_habit": observe_add_habit,
    "log_habit": observe_log_habit,
    "add_plan": observe_add_plan,
    "replace_plans": observe_replace_plans,
    "delete_plan": observe_delete_plan,
    # 记账 / 财务 / 位置
    "add_expense": _observe_add_expense,
    "add_saving": _observe_add_saving,
    "delete_expense": _observe_delete_expense,
    "finance_set": _observe_finance_set,
    "add_location": _observe_add_location,
    "set_locations": _observe_set_locations,
}


_CHECKS = {
    "consume": _check_consume,
    "complete_plan": _check_complete_plan,
    "update_item": _check_update_item,
    "add_item": _check_add_item,
    "add_task": _check_add_task,
    "delete_item": _check_delete_item,
    "complete_task": _check_complete_task,
    # 课程 / 考试 / 习惯 / 日程
    "add_course": _check_add_course,
    "update_course": _check_update_course,
    "delete_course": _check_delete_course,
    "add_exam": check_add_exam,
    "add_habit": check_add_habit,
    "log_habit": check_log_habit,
    "add_plan": check_add_plan,
    "replace_plans": check_replace_plans,
    "delete_plan": check_delete_plan,
    # 记账 / 财务 / 位置
    "add_expense": _check_add_expense,
    "add_saving": _check_add_saving,
    "delete_expense": _check_delete_expense,
    "finance_set": _check_finance_set,
    "add_location": _check_add_location,
    "set_locations": _check_set_locations,
}

# 考研备考的验收器单独成模块（本文件 ≤800 行）；在**所有映射定义之后**合并，
# 避免循环导入（子模块会从这个模块取状态常量与 `_read`）。
from src.services.ai_verify_study import (  # noqa: E402
    STUDY_CHECKS,
    STUDY_LABELERS,
    STUDY_OBSERVERS,
)

_LABELERS.update(STUDY_LABELERS)
_OBSERVERS.update(STUDY_OBSERVERS)
_CHECKS.update(STUDY_CHECKS)

# 验收**覆盖**（checked/total 字段）单独成模块（本文件 ≤800 行，Q-A1）。
# ⚠ 必须在 `_CHECKS` 定义之后导入：子模块会从这个模块取状态常量、`check`、
# `parse_command` 与 `_CHECKS`（与 `ai_verify_study` 同一个套路，避免循环导入）。
from src.services.ai_verify_coverage import (  # noqa: E402, F401 — 兼容旧 import 路径
    Verdict,
    check_ex,
    coverage_of,
    summarize_verdicts,
)
