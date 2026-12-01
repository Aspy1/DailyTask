"""数据操作的**核心层**：读写、备份、参数校验、日期与课程名匹配。

被 `scripts/actions.py`（命令层）与测试共用。这里是「AI 不直接写 JSON」这条红线的落点：
`load()` 文件损坏**明说**（绝不当作空数据继续写）、`save()` 结构守卫 + 写前备份 +
`.tmp` + 回读自检 + 原子替换、`_validate_args()` 非法参数**抛错且不写任何文件**。
备份落在 `data/backup/actions/`（在 .gitignore 内），可用 `restore --name X --yes` 回滚。
"""

import contextlib
import io
import json
import logging
import os
import re
import threading
import uuid
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

from scripts.actions_backup import (  # noqa: F401 — 重新导出给 actions.py / 测试用
    DEFAULT_MAX_BACKUPS,
    _backup_dir,
    _backup_file,
    _max_backups,
)
from scripts.actions_specs import (  # noqa: F401
    ALLOWED_OPTIONS,
    MAX_AMOUNT,
    MAX_JSON,
    MAX_NOTE,
    MAX_QUANTITY,
    MAX_TEXT,
    MAX_TITLE,
    SPECS,
)
from src.models.base import file_lock, fingerprint
from src.services.paths import get_data_dir

# 测试通过 monkeypatch 改这个模块级 `DATA`；启动时也可用环境变量指向沙箱
DATA = get_data_dir()

# ═══════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════

logger = logging.getLogger(__name__)

# ── 命令输出（**线程局部**缓冲）──────────────────────────────
#
# 旧实现用 `contextlib.redirect_stdout` 捕获命令输出，而 `sys.stdout` 是**进程级全局**：
# AI 工作线程正在重定向时，主线程/日志/其它线程的 print 会被错误地收进命令结果
# （Q-B4；加一把锁只是让两个命令串行，挡不住非命令线程）。
#
# 现在 handler 统一写 `emit()`：默认走 `sys.stdout`（CLI 行为不变），
# `capture_output()` 只给**当前线程**挂一个缓冲区 —— 别的线程完全不受影响。
_EMIT = threading.local()


def emit(*args: object, **kwargs: object) -> None:
    """命令输出：当前线程有捕获缓冲区就写进去，否则写标准输出（CLI 契约）。"""
    stream = getattr(_EMIT, "stream", None)
    if stream is None:
        print(*args, **kwargs)
        return
    print(*args, file=stream, **kwargs)


@contextlib.contextmanager
def capture_output() -> Iterator[io.StringIO]:
    """当前线程的 `emit()` 输出捕获（可嵌套；退出时恢复上一层）。"""
    buf = io.StringIO()
    previous = getattr(_EMIT, "stream", None)
    _EMIT.stream = buf
    try:
        yield buf
    finally:
        _EMIT.stream = previous


def _path(name: str) -> Path:
    """按学期分文件的解析：课程/作业/考试进 `semesters/<当前学期>/`，其余在根下。

    这样 `load("tasks.json")` 这类调用点（30+ 处）**不用改**，也不会误写错学期。
    """
    from src.models import semester_paths

    return semester_paths.resolve(DATA, name)


def load(name) -> dict:
    p = _path(name)
    if not p.exists():
        # ⚠ 缺失也要**记一笔**（指纹记 None）：否则"读缺失文件 → 切学期 / 别人先建了它 →
        # 保存"会绕过路径与状态检查，把别人的数据覆盖掉（审查 2026-10-17 第四轮 #1）
        _loaded()[_load_key(name)] = (str(p), None)
        return {}
    try:
        with open(p, encoding='utf-8') as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        # 文件坏了要**明说**，不能当成空数据继续写（否则等于把用户数据清空）
        raise ActionError(
            f"{p.name} 解析失败（{e}）。请先用 `list_backups` 查看备份，"
            f"再用 `restore --name {p.name} --yes` 恢复。") from e
    if not isinstance(data, dict):
        raise ActionError(f"{p.name} 顶层不是 JSON 对象，拒绝继续操作")
    # 记下"**哪个文件** + 那时的内容指纹"：`save()` 必须用同一组 ——
    # 只记指纹不够：`save()` 会**重新解析**当前学期，切学期后就会把旧学期的快照
    # 写进新学期（审查 2026-10-17 第三轮 #1）。
    _loaded()[_load_key(name)] = (str(p), fingerprint(data))
    return data


def _load_key(name: str) -> tuple[str, str]:
    """`(数据目录, 文件名)` —— **带上数据目录**，否则不同目录之间会串状态
    （测试沙箱一个接一个用不同 tmp 目录，第一条的指纹会污染后面的 ✓→✗）；
    同一个数据目录内换学期仍能检出（解析出的路径变了）。"""
    return str(DATA), name


# 载入时的 (目标路径, 内容指纹)，按线程记 —— 两个线程各自 load 同一文件时，
# 不能共用"最后写入者"的基准，否则 T1 会拿 T2 的基准通过检查并覆盖 T2 的提交。
_LOADED = threading.local()


def _loaded() -> dict[tuple[str, str], tuple[str, str]]:
    mapping = getattr(_LOADED, "mapping", None)
    if mapping is None:
        mapping = {}
        _LOADED.mapping = mapping
    return mapping


def reset_thread_baselines() -> None:
    """清空当前线程的载入基准（每条命令/每个请求结束时调用，避免跨命令串状态）。"""
    _LOADED.mapping = {}


def _disk_fingerprint(p: Path) -> str | None:
    """磁盘当前内容的指纹；文件缺失 / 读不出来 → None（调用方一律判为"变了"）。"""
    try:
        with open(p, encoding="utf-8") as f:
            return fingerprint(json.load(f))
    except (OSError, json.JSONDecodeError):
        return None


# ── 备份（写入前自动留存 + 轮转）：实现搬去 actions_backup.py，
# 顶部已**重新导出**，`actions.py` 与测试的调用点不用改 ──────


def _validate_payload(name: str, obj: dict) -> None:
    """写入前的**结构守卫**：AI 拼错结构时挡在写之前。

    只查廉价但致命的形状（顶层必须是对象；列表字段不能写成字符串/对象），
    目的是让"坏结构永远进不了数据文件"，而不是做完整 schema 校验。
    """
    if not isinstance(obj, dict):
        raise ActionError(f"{name}: 顶层必须是 JSON 对象")
    for key in ("courses", "tasks", "exams", "habits", "items", "records",
                "archived", "semesters"):
        if key in obj and not isinstance(obj[key], list):
            raise ActionError(f"{name}: {key} 必须是数组，收到 {type(obj[key]).__name__}")
    for key in ("plans", "savings", "logs", "holidays"):
        if key in obj and not isinstance(obj[key], dict):
            raise ActionError(f"{name}: {key} 必须是对象，收到 {type(obj[key]).__name__}")


def _schema_version(name: str) -> int:
    """文件对应的 schema 版本（来自模型默认值，**唯一真值**）。

    旧实现写文件时**不写 `_version`**：模型读盘后会在内存里补 `_version=1`，
    指纹与磁盘不一致 → 下一次 UI 保存被误判成"外部改动"（2026-10-31 走查实测）。
    """
    from src.models.course import DEFAULT_COURSES
    from src.models.daily_log import DEFAULT_DAILY_LOGS
    from src.models.exam import DEFAULT_EXAMS
    from src.models.expense import DEFAULT_EXPENSES
    from src.models.habit import DEFAULT_HABITS
    from src.models.inventory import DEFAULT_INVENTORY
    from src.models.membership_contacts import DEFAULT_CONTACTS
    from src.models.routine import DEFAULT_ROUTINES
    from src.models.study import DEFAULT_STUDY
    from src.models.task import DEFAULT_TASKS

    versions = {
        "courses.json": DEFAULT_COURSES["_version"],
        "tasks.json": DEFAULT_TASKS["_version"],
        "exams.json": DEFAULT_EXAMS["_version"],
        "habits.json": DEFAULT_HABITS["_version"],
        "routines.json": DEFAULT_ROUTINES["_version"],
        "expenses.json": DEFAULT_EXPENSES["_version"],
        "daily_logs.json": DEFAULT_DAILY_LOGS["_version"],
        "inventory.json": DEFAULT_INVENTORY["_version"],
        "study.json": DEFAULT_STUDY["_version"],
        "memberships.json": DEFAULT_CONTACTS["_version"],
    }
    return versions.get(Path(name).name, 1)


def save(name, obj, *, operation: str = "") -> None:
    """原子写入：结构守卫 → 备份旧文件 → 写 .tmp → 回读自检 → 原子替换。

    此前这里是裸 `json.dump`：写一半断电/并发就是坏文件（ERRORS #041 同类）。

    **整段持 `file_lock`**（与 `BaseJsonModel.save()` 同一套：进程内锁 + OS 级文件锁，
    审查 2026-10-17 #1 / 第三轮 #2），并比对"`load()` 时读到的**路径 + 内容**"：
    路径变了（切学期）或内容变了 → 拒绝，不用旧快照静默覆盖。

    **提交回执（审计 2026-11-21 P0）**：写后指纹在**锁内**读出并记进线程局部回执。
    原先撤销是在命令执行完之后**再读盘**取指纹 —— 中间若有另一个写者，
    读到的是**别人**的版本，撤销于是把后来的合法写入抹掉。调用方的延迟读盘只用于展示。
    """
    p = _path(name)                 # 现在的解析结果
    _validate_payload(name, obj)
    obj.setdefault("_version", _schema_version(name))
    operation_id = uuid.uuid4().hex[:12]
    with file_lock(p):
        seen = _loaded().get(_load_key(name))
        if seen is not None:
            recorded, recorded_fp = seen
            if str(p) != recorded:
                # 目标文件在"读"与"写"之间换了（切学期 / 改了注册表）→ 拒绝，
                # 否则会把旧学期的快照写进新学期（审查 2026-10-17 第三轮 #1）
                raise ActionError(
                    f"{name} 的目标文件在本次操作期间变了（切了学期？）："
                    f"读取时是 {Path(recorded).parent.name}/，现在是 {p.parent.name}/。"
                    f"已放弃写入，请重新查询后再改。")
            if recorded_fp is None:
                # 读取时这个文件**还不存在** → 现在存在 = 别人（另一个 CLI / 应用）先建了它
                if p.exists():
                    raise ActionError(
                        f"{p.name} 在本次操作期间被其它程序创建了，已放弃写入以免覆盖。"
                        f"请重新查询后再改。")
            elif _disk_fingerprint(p) != recorded_fp:
                raise ActionError(
                    f"{p.name} 在本次操作期间被其它程序改动，已放弃写入以免覆盖。"
                    f"请重新查询后再改（`list_backups` / `restore` 可回滚）。")
        before_doc = _read_document(p)
        before_sha = file_hash(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        _backup_file(p)
        tmp = p.with_name(p.name + ".tmp")
        try:
            tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
            json.loads(tmp.read_text(encoding="utf-8"))      # 回读自检：写出来必须是合法 JSON
            os.replace(tmp, p)                               # 原子替换
        finally:
            tmp.unlink(missing_ok=True)
        # 回执必须在**锁内**产生：锁外读盘可能就是别人的版本了
        _record_receipt(name, p, obj, before_doc, before_sha, operation_id, operation)
        _loaded()[_load_key(name)] = (str(p), fingerprint(obj))


def _record_receipt(name, p: Path, obj: dict, before_doc: dict, before_sha: str,
                    operation_id: str, operation: str) -> None:
    """落一份**提交回执**（实现见 `actions_receipt.py`，Q-A1 文件上限）。"""
    from scripts import actions_receipt

    actions_receipt.record(DATA, name, p, obj, before_doc, before_sha, operation_id, operation)


def file_hash(path: Path) -> str:
    """磁盘原文的 sha256（与撤销/备份同一实现，不各写一份）。"""
    from scripts.actions_receipt import file_hash as _hash

    return _hash(path)


def last_commit(name: str) -> dict | None:
    """本线程最近一次 `save(name, …)` 的**提交回执**（没有则 None）。"""
    from scripts import actions_receipt

    return actions_receipt.last(DATA, name)


def forget_loaded(name: str) -> None:
    """丢掉 `name` 的载入基准 —— 内容被**整份替换**过（如 `restore`）之后要调它。

    回执一起清掉：内容已经不是"我这一笔写的"了，留着会误导撤销。
    """
    from scripts import actions_receipt

    _loaded().pop(_load_key(name), None)
    actions_receipt.clear(DATA, name)


def _read_document(path: Path) -> dict:
    """读一份文档用于对比；读不出来按空（回执里的 `changed_fields` 只是提示）。"""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def gen_id(items, prefix) -> str:
    """命令层生成 ID —— 与模型同一套规则（**最大后缀 +1**，R-008）。

    旧实现是"最小空位"：删掉 `t_002` 后下一条会复用 `t_002`，而提醒去重集合、
    动作账本、备份回执里都可能还引用着旧对象 → 指向错误的数据。
    """
    from src.models.base import next_id

    return next_id(prefix, (str(it.get("id", "")) for it in items or []))

def now_iso() -> str:
    return datetime.now().isoformat()

def _match_exact_course(courses: list, name_lower: str) -> str | None:
    """课程名精确匹配（大小写不敏感）；未命中返回 None。"""
    for c in courses:
        if c.get("name", "").lower() == name_lower:
            return c["name"]
    return None


def _find_contains_matches(courses: list, name_lower: str) -> list[str]:
    """双向包含匹配（输入包含课程名 / 课程名包含输入）。"""
    matches = []
    for c in courses:
        cn = c.get("name", "").lower()
        if name_lower in cn or cn in name_lower:
            matches.append(c["name"])
    return matches


def _find_abbr_matches(courses: list, name_lower: str) -> list[str]:
    """缩写匹配: "算法课" matches "算法设计与分析" (remove 课/程)。"""
    abbr = name_lower.replace("课", "").replace("程", "")
    if abbr == name_lower:
        return []
    matches = []
    for c in courses:
        cn = c.get("name", "").lower()
        if abbr in cn:
            matches.append(c["name"])
    return matches


def _find_word_matches(courses: list, name_lower: str) -> list[str]:
    """分词匹配：任一长度 ≥2 的词出现在课程名中即算命中。"""
    words = set(name_lower.replace("课", "").split())
    matches = []
    for c in courses:
        cn = c.get("name", "").lower()
        if any(w in cn for w in words if len(w) >= 2):
            matches.append(c["name"])
    return matches


def _find_course_matches(courses: list, name_lower: str) -> list[str]:
    """依次尝试「包含 → 缩写 → 分词」，返回首个非空的候选列表。"""
    for finder in (_find_contains_matches, _find_abbr_matches, _find_word_matches):
        matches = finder(courses, name_lower)
        if matches:
            return matches
    return []


def match_course_from(courses: list, name: str) -> str | None:
    """在**给定课程表**里匹配课程名（纯函数：写入与验收共用同一套规则）。

    验收端（`src/services/ai_verify.py`）自己读的是只读快照，所以不能调会写盘的
    `match_course`；但归一化规则**只能有一份** —— 两边都调本函数，避免"写进去的
    是简称归一化后的全名、验收却拿原始简称去比"这类假阴性。
    """
    if not name:
        return None
    name_lower = name.strip().lower()

    exact = _match_exact_course(courses, name_lower)
    if exact:
        return exact

    matches = _find_course_matches(courses, name_lower)
    if len(matches) == 1:
        return matches[0]
    # Return original if no match
    if not matches:
        return name.strip()
    # Multiple matches — try exact word match first
    return matches[0]


def match_course(name: str) -> str | None:
    """Fuzzy match course name. Handles abbreviations like 算法课→算法设计与分析."""
    return match_course_from(load("courses.json").get("courses", []), name)


def _parse_relative_date(s: str, today: date, day_names: dict) -> str | None:
    """中文相对日期（下周X / 本周X / 明天 / N天后）→ ISO；不匹配返回 None。"""
    # "下周日"
    m = re.match(r'下周(.)', s)
    if m:
        wd = day_names.get(m.group(1))
        if wd is not None:
            # `7 - weekday + wd` 已经落在「下一个自然周」的同名星期：
            # wd < 今天 时是本周已过、需跨到下周；wd >= 今天 时天然就是下周。
            # ⚠ 不可再 `+= 7`（历史缺陷：会让周一到周五普遍晚一周，ERRORS #021）。
            days_ahead = 7 - today.weekday() + wd
            return (today + timedelta(days=days_ahead)).isoformat()
    # "这周五" / "本周五" / "周五"
    m = re.match(r'(?:这|本)?周(.)', s)
    if m:
        wd = day_names.get(m.group(1))
        if wd is not None:
            days_ahead = wd - today.weekday()
            if days_ahead <= 0:
                days_ahead += 7
            return (today + timedelta(days=days_ahead)).isoformat()
    # "明天" / "后天" / "今天"
    offsets = {"明天": 1, "后天": 2, "今天": 0}
    if s in offsets:
        return (today + timedelta(days=offsets[s])).isoformat()
    # "N天后"
    m = re.match(r'(\d+)天后', s)
    if m:
        return (today + timedelta(days=int(m.group(1)))).isoformat()
    return None


def _parse_month_day(s: str, today: date) -> str:
    """月日形式（6月20日 / 6.20 / 6/20）→ ISO，取**下一次**出现（只比月份会留在今年 ✗）。"""
    for pattern in (r'(\d{1,2})月(\d{1,2})[日号]?', r'(\d{1,2})[./-](\d{1,2})'):
        m = re.match(pattern, s)
        if m:
            month, day = int(m.group(1)), int(m.group(2))
            year = today.year
            if (month, day) < (today.month, today.day):
                year += 1
            return f"{year}-{month:02d}-{day:02d}"
    return s


def parse_date(s: str) -> str:
    """Parse date string to YYYY-MM-DD. Supports Chinese relative dates."""
    s = s.strip()
    # Already ISO format
    if re.match(r'^\d{4}-\d{2}-\d{2}', s):
        return s[:10]
    today = date.today()
    # Chinese relative
    day_names = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6}
    relative = _parse_relative_date(s, today, day_names)
    if relative is not None:
        return relative
    return _parse_month_day(s, today)

def _shift_hour(period: str, hour: int) -> int:
    """中文时段 + 12 小时制小时 → 24 小时制。"""
    if period in ('下午', '晚上'):
        if hour != 12:
            hour += 12
    elif period in ('中午',) and hour < 12:  # 中午1点→13点
        hour += 12
    # 上午/早晨: keep as is (but 12→0 for midnight)
    if period == '上午' and hour == 12:
        hour = 0
    return hour


_ISO_TIME_TAIL = re.compile(r'[T ](\d{1,2}):(\d{2})')
_CN_TIME = re.compile(r'(中午|下午|上午|晚上|早晨|早上)(\d{1,2})点(半|(\d{1,2})分?)?')


def _cn_minute(tail: str, digits: str | None) -> str:
    """中文时间的分钟部分：`半` → 30，`N分` → N，未写 → 00。"""
    if tail == "半":
        return "30"
    if digits:
        minute = int(digits)
        if 0 <= minute < 60:
            return f"{minute:02d}"
    return "00"


def _split_date_time_text(raw: str) -> tuple[str, str]:
    """把 DDL 文本拆成 (日期文本, HH:MM:SS)；未给出时间时第二项为 ""。

    识别 `2026-10-20T14:30` / `2026-10-20 14:30` / `6月20日下午3点` / `明天晚上8点半`。
    """
    s = raw.strip()
    m = _ISO_TIME_TAIL.search(s)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh < 24 and 0 <= mm < 60:
            return (s[:m.start()].strip() or s), f"{hh:02d}:{mm:02d}:00"
        return parse_date(s), ""
    m = _CN_TIME.search(s)
    if m:
        hour = _shift_hour(m.group(1), int(m.group(2)))
        minute = _cn_minute(m.group(3) or "", m.group(4))
        return parse_date(_CN_TIME.sub("", s).strip()), f"{hour:02d}:{minute}:00"
    return parse_date(s), ""


def _normalize_due(raw: str) -> str | None:
    """DDL 文本 → `YYYY-MM-DDThh:mm:ss`；日期非法返回 None。

    ⚠ 必须**先取时间、后归一化日期**：`parse_date` 只保留年月日，
    先调它会把 `2026-10-20T14:30` 截成 `2026-10-20`，具体时间被静默丢弃
    （历史缺陷，见 ERRORS #020）。只给日期时补 23:00:00。
    """
    if not raw.strip():
        return None
    date_text, time_text = _split_date_time_text(raw)
    try:
        date.fromisoformat(date_text)
    except ValueError:
        return None
    return f"{date_text}T{time_text or '23:00:00'}"


# ═══════════════════════════════════════════════════════════
# 输入校验：AI 直接调用这些命令，非法输入必须**拒绝**而不是写进数据
# ═══════════════════════════════════════════════════════════
#
# 设计：校验与执行**分离**。`_validate_args()` 在 handler 之前跑，任何一条不过
# 就抛 ActionError → run_in_process 转成 "ERROR ..." 回给 AI，**文件一个字节都没动**。
# 这样"AI 拼错参数"永远不会变成"数据被改坏"。

_ID_RE = re.compile(r"^[a-z]{1,4}_\d{3,4}$")


class ActionError(Exception):
    """参数/数据非法：不写任何文件，只把原因回给调用方。"""


def _fname(field: str) -> str:
    return "--" + field.replace("_", "-")


def _require(ns, *fields: str) -> None:
    for f in fields:
        v = getattr(ns, f, None)
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ActionError(f"缺少必填参数 {_fname(f)}")


def _text(value, field, *, required=False, max_len=MAX_TEXT) -> str:
    if value is None:
        if required:
            raise ActionError(f"缺少必填参数 {_fname(field)}")
        return ""
    s = str(value).strip()
    if required and not s:
        raise ActionError(f"{_fname(field)} 不能为空")
    if len(s) > max_len:
        raise ActionError(f"{_fname(field)} 过长（上限 {max_len} 字，收到 {len(s)} 字）")
    return s


def _integer(value, field, lo, hi, *, default=None) -> int:
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is None:
            raise ActionError(f"缺少必填参数 {_fname(field)}")
        return default
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        raise ActionError(f"{_fname(field)} 必须是整数，收到 {value!r}") from None
    if not lo <= n <= hi:
        raise ActionError(f"{_fname(field)} 必须在 {lo}~{hi} 之间，收到 {n}")
    return n


def _money(value, field) -> float:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ActionError(f"缺少必填参数 {_fname(field)}")
    try:
        v = round(float(str(value).strip()), 2)
    except (TypeError, ValueError):
        raise ActionError(f"{_fname(field)} 必须是数字，收到 {value!r}") from None
    if not 0 < v <= MAX_AMOUNT:
        raise ActionError(f"{_fname(field)} 必须大于 0 且不超过 {MAX_AMOUNT}，收到 {v}")
    return v


def _iso_date(value, field, *, default=None) -> str:
    """严格 YYYY-MM-DD（拒绝 2026-02-30 / 2026-13-01 这类"看着像日期"的值）。"""
    raw = str(value).strip() if value is not None else ""
    if not raw:
        if default is None:
            raise ActionError(f"缺少必填参数 {_fname(field)}")
        return default
    try:
        d = date.fromisoformat(raw[:10])
    except ValueError:
        raise ActionError(f"{_fname(field)} 必须是 YYYY-MM-DD 的有效日期，收到 {raw!r}") from None
    if not date(2000, 1, 1) <= d <= date(2100, 12, 31):
        raise ActionError(f"{_fname(field)} 超出合理范围：{d.isoformat()}")
    return d.isoformat()


def _month(value, field="month") -> str:
    """YYYY-MM（缺省为当月）。"""
    raw = str(value).strip() if value is not None else ""
    if not raw:
        return date.today().strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-\d{2}", raw):
        raise ActionError(f"{_fname(field)} 必须是 YYYY-MM，收到 {raw!r}")
    m = int(raw[5:7])
    if not 1 <= m <= 12:
        raise ActionError(f"{_fname(field)} 月份非法：{raw!r}")
    return raw


def _due(value, field="due") -> str:
    """截止时间：先按自然语言解析，再校验结果（保留"下周日/6月20日"这类输入）。"""
    raw = _text(value, field, required=True)
    due = _normalize_due(raw)
    if due is None:
        raise ActionError(
            f"{_fname(field)} 无法识别：{raw!r}（用 YYYY-MM-DD 或 YYYY-MM-DDThh:mm）")
    return due


def _choice(value, field, allowed, *, default=None) -> str:
    raw = str(value).strip() if value is not None else ""
    if not raw:
        if default is None:
            raise ActionError(f"缺少必填参数 {_fname(field)}")
        return default
    if raw not in allowed:
        raise ActionError(f"{_fname(field)} 只能是 {'/'.join(allowed)}，收到 {raw!r}")
    return raw


def _record_id(value, field="id") -> str:
    raw = _text(value, field, required=True)
    if not _ID_RE.match(raw):
        raise ActionError(f"{_fname(field)} 格式应为 <前缀>_<三位数>（如 t_001），收到 {raw!r}")
    return raw


def _weeks_range(value, field="weeks") -> tuple[int, int]:
    raw = _text(value, field, required=True)
    m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", raw)
    if not m:
        raise ActionError(f"{_fname(field)} 格式应为 起-止（如 1-16），收到 {raw!r}")
    a, b = int(m.group(1)), int(m.group(2))
    if not (1 <= a <= b <= 30):
        raise ActionError(f"{_fname(field)} 必须满足 1 ≤ 起 ≤ 止 ≤ 30，收到 {raw!r}")
    return a, b


def _slots_range(value, field="slots") -> tuple[int, int]:
    raw = _text(value, field, required=True)
    m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", raw)
    if not m:
        raise ActionError(f"{_fname(field)} 格式应为 起-止（如 3-4），收到 {raw!r}")
    a, b = int(m.group(1)), int(m.group(2))
    if not (1 <= a <= b <= 6):        # 一天 6 个大节
        raise ActionError(f"{_fname(field)} 必须满足 1 ≤ 起 ≤ 止 ≤ 6，收到 {raw!r}")
    return a, b


def _schedule_spec(value, field="schedule") -> str:
    """daily/N | weekly/1,3,5 | monthly/N。"""
    raw = _text(value, field, required=True)
    typ, _, val = raw.partition("/")
    if typ == "daily" or typ == "monthly":
        _integer(val, field, 1, 30)
    elif typ == "weekly":
        days = [d.strip() for d in val.split(",") if d.strip()]
        if not days:
            raise ActionError(f"{_fname(field)} 的 weekly 需要列出星期几，如 weekly/1,3,5")
        for d in days:
            _integer(d, field, 1, 7)
    else:
        raise ActionError(f"{_fname(field)} 只支持 daily/N、weekly/1,3,5、monthly/N，收到 {raw!r}")
    return raw


def _resolve_category(value, categories: list[dict]) -> str:
    """分类：接受 id（food）或中文名（餐饮）；都不匹配则报错并列出可选项。"""
    raw = _text(value, "category", required=True)
    known = {str(c.get("id", "")): str(c.get("name", "")) for c in categories}
    if raw in known:
        return raw
    for cid, cname in known.items():
        if cname and cname == raw:
            return cid
    allowed = "、".join(f"{cid}({cname})" for cid, cname in known.items()) or "（数据里没有分类）"
    raise ActionError(f"--category 不认识 {raw!r}，可用：{allowed}")




def _known_categories() -> list[dict]:
    """可用支出分类：优先数据文件里的；文件不存在时退回模型默认值。

    （AI 在全新数据目录上第一次记账时文件还不存在，校验不能因此拒绝。）
    """
    cats = load("expenses.json").get("categories")
    if isinstance(cats, list) and cats:
        return cats
    try:
        from src.models.expense import DEFAULT_EXPENSES

        return list(DEFAULT_EXPENSES.get("categories", []))
    # 边界捕获：模型结构被改也只需退化成"没有可用分类"，不应让校验崩掉
    except Exception:
        logger.debug("读取默认支出分类失败", exc_info=True)
        return []


def _text_or_empty(value, field: str, max_len: int = MAX_TEXT) -> str:
    """可缺省文本：空/None 放过，非空则限长。"""
    if value is None or not str(value).strip():
        return ""
    return _text(value, field, max_len=max_len)


def _reminder(value, field: str = "reminder") -> None:
    raw = _text_or_empty(value, field)
    if raw and not re.fullmatch(r"\d{1,2}:\d{2}", raw):
        raise ActionError(f"{_fname(field)} 应为 hh:mm，收到 {raw!r}")


def _json_plans(value, field: str = "plans") -> None:
    try:
        plans = json.loads(_text(value, field, required=True, max_len=20_000))
    except json.JSONDecodeError as e:
        raise ActionError(f"{_fname(field)} 不是合法 JSON：{e}") from None
    if not isinstance(plans, list):
        raise ActionError(f"{_fname(field)} 必须是 JSON 数组")
    for i, p in enumerate(plans):
        if not isinstance(p, dict):
            raise ActionError(f"{_fname(field)}[{i}] 必须是对象")
        _text(p.get("title"), "plans.title", required=True, max_len=MAX_TITLE)
        if "time_slot" in p:
            _integer(p.get("time_slot"), "plans.time_slot", 1, 6)


def _apply_rule(value, field: str, rule: tuple) -> None:
    """按规格里的规则校验单个参数。

    规则名带 `_opt` 后缀 = **可缺省**（None/空直接放过，命令内自己取默认），
    其余规则要求有值。用"提前 return + 查表"，而不是一条 20 分支的 if/elif ——
    后者会被 radon 判为高复杂度（C 级以上），门禁会拦。
    """
    kind, *rest = rule
    if kind.endswith("_opt"):
        if value is None or not str(value).strip():
            return
        kind = kind[: -len("_opt")]
    if kind == "text":
        _text_or_empty(value, field, rest[0])
        return
    if kind == "int":
        _integer(value, field, rest[0], rest[1])
        return
    if kind == "choice":
        _choice(value, field, rest[0], default="")
        return

    simple = {
        "due": _due, "date": _iso_date, "month": _month,
        "money": _money, "id": _record_id, "weeks": _weeks_range,
        "slots": _slots_range, "schedule": _schedule_spec,
        "reminder": _reminder, "jsonplans": _json_plans,
    }
    fn = simple.get(kind)
    if fn is None:
        # 规格表写错时必须炸出来，而不是静默放过一条参数
        raise ActionError(f"内部错误：未知校验规则 {kind!r}（字段 {_fname(field)}）")
    fn(value, field)


def _validate_args(action: str, ns) -> None:
    """按 SPECS 逐项校验参数；不通过就抛 ActionError（调用方负责转成错误信息）。"""
    spec = SPECS.get(action)
    if not spec:
        return                                  # need_restock / status 无参数
    for field in spec.get("required", ()):
        _require(ns, field)
    for field, rule in spec.items():
        if field == "required":
            continue
        _apply_rule(getattr(ns, field, None), field, rule)
    if action == "add_expense":
        # 分类必须落在可用分类表里（id 或中文名），否则拒绝
        _resolve_category(ns.category, _known_categories())
