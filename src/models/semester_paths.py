"""按学期分文件的**数据布局**（唯一的路径解析与迁移处）。

```
data/
├── semesters.json                     学期注册表：semesters[] + current_semester（共享）
├── semesters/<学期id>/
│   ├── courses.json                   该学期课程表（含节假日）
│   ├── tasks.json                     该学期作业
│   └── exams.json                     该学期考试
├── habits.json                        日常（跨学期共享）
├── expenses.json                      记账（跨学期共享）
├── inventory.json                     有什么（跨学期共享）
└── daily_logs.json                    日程计划 / 存钱 / 自定义提醒（跨学期共享）
```

**为什么这样分**（用户口径）：课程表 / 作业 / 考试是"这一学期的事" —— 切换学期就该换一份数据；
而"有什么 / 记账 / 习惯 / 日程计划"是长期资产，跨学期延续。
此前课程/作业/考试**没有任何学期归属**，切学期只改"周次→日期"的映射，课表永远不变。

本模块只做**路径与迁移**，不依赖 Qt、不 import 模型（避免环）。
"""

import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from src.atomic_io import atomic_text_writer
from src.models.semester import DEFAULT_SEMESTER_ID, default_semester

# 当前学期 id 的进程内缓存：`resolve()` 每次 `load("tasks.json")` 都要读注册表，
# 一条命令可能调十几次。按 mtime 失效 —— 外部切学期仍能立刻看到。
_CURRENT_CACHE: dict[Path, tuple[int, str]] = {}
_CACHE_LOCK = threading.Lock()


def _signature(path: Path) -> int:
    """文件 mtime_ns；不存在返回 0。"""
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def _atomic_write_text(path: Path, text: str) -> None:
    """原子写文本（独立临时文件 → `os.replace`）。

    注册表/学期文件也会被 CLI 与应用同时访问；共用固定 `.tmp` 会互相截断/删除，
    非原子写则会让对方读到半份 JSON，`read_registry()` 便会把它当损坏留档。
    """
    with atomic_text_writer(path) as f:
        f.write(text)

logger = logging.getLogger(__name__)

REGISTRY_NAME = "semesters.json"
SEMESTER_DIR = "semesters"
PER_SEMESTER_NAMES = ("courses.json", "tasks.json", "exams.json")


class RegistryUnreadable(RuntimeError):
    """注册表存在但读不出来（权限/IO 错误），**不得**按空注册表重建。"""


def _plain_component(value: str, what: str) -> str:
    """只接受单个文件名/目录名；拒绝绝对路径、点段、分隔符和盘符。"""
    text = str(value)
    if (not text or text in (".", "..") or "\x00" in text
            or Path(text).is_absolute() or Path(text).name != text
            or "/" in text or "\\" in text or ":" in text):
        raise ValueError(f"非法{what}：{text!r}")
    return text


def _safe_relative(name: str) -> str:
    """接受数据目录内的相对路径（允许 `private/xxx.json`），拒绝逃逸。"""
    text = str(name)
    path = Path(text)
    parts = path.parts
    if (not text or "\x00" in text or path.is_absolute() or ":" in text
            or "\\" in text or not parts
            or any(part in ("", ".", "..") for part in parts)):
        raise ValueError(f"非法数据文件名：{text!r}")
    return path.as_posix()


def registry_path(data_dir: Path) -> Path:
    return data_dir / REGISTRY_NAME


def semester_dir(data_dir: Path, semester_id: str) -> Path:
    sid = _plain_component(semester_id or DEFAULT_SEMESTER_ID, "学期 id")
    return data_dir / SEMESTER_DIR / sid


def is_per_semester(name: str) -> bool:
    return Path(name).name in PER_SEMESTER_NAMES


def read_registry(data_dir: Path, *, strict: bool = False) -> dict:
    """读注册表：缺文件 → 空 dict；**坏 JSON → 留档后按空处理**（不静默覆盖，审查 #5）。

    `strict=True` 时，读不出来（OSError）或留档失败会抛 `RegistryUnreadable`，
    避免 `ensure_current()` 把"读不到"误当"可重建空状态"覆盖原件。
    """
    path = registry_path(data_dir)
    if not path.exists():
        return {}
    for attempt in range(2):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except OSError as e:
            if strict:
                raise RegistryUnreadable(f"注册表无法读取：{path}") from e
            logger.error("注册表无法读取：%s", path, exc_info=True)
            return {}
        except json.JSONDecodeError as e:
            if attempt == 0:
                # 可能是另一个进程刚写完（旧版本非原子写）→ 50ms 后重试一次，
                # 避免把"正在写"误判成"已损坏"而留档重建。
                time.sleep(0.05)
                continue
            keep = _quarantine(path)
            if keep is None:
                if strict:
                    raise RegistryUnreadable(f"注册表损坏且留档失败：{path}") from e
                logger.error("学期注册表无法解析且留档失败，按空注册表继续：%s", path)
                return {}
            logger.error("学期注册表无法解析，现场已留档到 %s（将重建一份）", keep)
            return {}
    return {}


def _quarantine(path: Path) -> Path | None:
    """把坏文件改名留档，返回留档路径；失败返回 None。

    名称带微秒并排他改名 —— 同一秒的两次损坏不会互相覆盖现场。
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    for attempt in range(100):
        suffix = f"-{attempt}" if attempt else ""
        keep = path.with_name(f"{path.stem}.corrupt-{stamp}{suffix}{path.suffix}")
        if keep.exists():
            continue
        try:
            os.rename(path, keep)          # Windows 上目标存在会抛 FileExistsError
        except FileExistsError:
            continue
        except OSError:
            logger.error("留档失败：%s", path, exc_info=True)
            return None
        return keep
    logger.error("留档名耗尽：%s", path)
    return None


def read_current_id(data_dir: Path) -> str:
    return str(read_registry(data_dir).get("current_semester") or "")


def _valid_current(registry: dict) -> str:
    """注册表里的当前学期 id（指向不存在的学期 → 空串，触发自愈）。"""
    semesters = registry.get("semesters") or []
    current = str(registry.get("current_semester") or "")
    return current if current and any(s.get("id") == current for s in semesters) else ""


def _with_default_semester(registry: dict) -> tuple[dict, str]:
    """补一个默认学期并设为当前（不改写磁盘，调用方负责写）。"""
    semesters = registry.get("semesters") or [default_semester()]
    current = semesters[-1].get("id") or DEFAULT_SEMESTER_ID
    registry.update({"_version": registry.get("_version", 1),
                     "semesters": semesters, "current_semester": current})
    return registry, current


def ensure_current(data_dir: Path) -> str:
    """保证存在一个"当前学期"，返回其 id（幂等、**线程/进程安全**）。

    用于：全新目录（CLI / 测试 / 首次运行）第一次写按学期的文件时。
    缓存按 mtime 失效，写用原子替换 —— 避免"读到半份注册表 → 留档重建"的事故。
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    path = registry_path(data_dir)
    signature = _signature(path)
    with _CACHE_LOCK:
        cached = _CURRENT_CACHE.get(path)
        if cached is not None and cached[0] == signature and cached[1]:
            return cached[1]

    from src.models.base import file_lock

    with file_lock(path):
        registry = read_registry(data_dir, strict=True)
        current = _valid_current(registry)
        if not current:
            registry, current = _with_default_semester(registry)
            _atomic_write_text(
                path, json.dumps(registry, ensure_ascii=False, indent=2) + "\n")
            logger.info("已建立默认学期 %s（%s）", current, data_dir)

    with _CACHE_LOCK:
        _CURRENT_CACHE[path] = (_signature(path), current)
    return current


def resolve(data_dir: Path, name: str) -> Path:
    """把文件名解析成实际路径：按学期的进 `<data>/semesters/<当前学期>/`，其余在根下。"""
    clean = _safe_relative(name)
    if Path(clean).name in PER_SEMESTER_NAMES and len(Path(clean).parts) == 1:
        return semester_dir(data_dir, ensure_current(data_dir)) / clean
    return data_dir / clean


def _read_legacy(data_dir: Path) -> tuple[dict, list[dict], str] | None:
    """读旧布局的 courses.json；不可用时返回 None。"""
    old_path = data_dir / "courses.json"
    if not old_path.exists():
        return None
    try:
        old = json.loads(old_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.error("迁移失败：%s 无法解析，保持原样", old_path, exc_info=True)
        return None
    semesters = old.get("semesters") or []
    current = str(old.get("current_semester") or "")
    if not semesters:
        semesters = [default_semester()]
        current = DEFAULT_SEMESTER_ID
    elif not any(s.get("id") == current for s in semesters):
        current = semesters[-1].get("id") or DEFAULT_SEMESTER_ID
    return old, semesters, current


def _write_new_layout(data_dir: Path, old: dict, semesters: list[dict],
                      current: str) -> Path:
    """写新布局（注册表 + 当前学期的三个文件），返回学期目录。"""
    target = semester_dir(data_dir, current)
    target.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(target / "courses.json", json.dumps({
        "_version": 1,
        "courses": old.get("courses", []),
        "holidays": old.get("holidays", {"excluded": [], "makeup": {}}),
    }, ensure_ascii=False, indent=2) + "\n")
    for name in ("tasks.json", "exams.json"):
        source = data_dir / name
        if source.exists():
            _atomic_write_text(target / name, source.read_text(encoding="utf-8"))
    _atomic_write_text(registry_path(data_dir), json.dumps({
        "_version": 1, "semesters": semesters, "current_semester": current,
    }, ensure_ascii=False, indent=2) + "\n")
    return target


def migrate_legacy(data_dir: Path) -> bool:
    """旧布局 → 新布局（**幂等**；已迁移过返回 False）。

    旧布局：`courses.json` 里同时放 `semesters` / `current_semester` / `courses` / `holidays`，
    `tasks.json` / `exams.json` 在 `data/` 根下。

    安全顺序：**先写新文件 → 再校验 → 最后删旧文件**（中途失败不丢数据；
    即使误删，git 历史里也有）。
    """
    if registry_path(data_dir).exists():
        return False
    from src.models.base import file_lock

    # 与 ensure_current 共用同一把跨进程锁：检查、写入、删旧文件必须是一段。
    with file_lock(registry_path(data_dir)):
        if registry_path(data_dir).exists():
            return False
        parsed = _read_legacy(data_dir)
        if parsed is None:
            return False                  # 全新目录：交给 ensure_current()
        old, semesters, current = parsed

        target = _write_new_layout(data_dir, old, semesters, current)
        if not (target / "courses.json").exists():
            logger.error("迁移校验失败，保留旧文件")
            return False
        (data_dir / "courses.json").unlink()
        for name in ("tasks.json", "exams.json"):
            (data_dir / name).unlink(missing_ok=True)
        logger.info("数据已迁移到按学期布局：%s → %s", data_dir, target)
        return True
