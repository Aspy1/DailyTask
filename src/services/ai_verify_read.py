"""验收只读路径：读取状态与根结构校验（从 `ai_verify` 拆出，控制单文件行数）。

`read_checked` 用 `None` 区分"读不到/根不是对象"与"合法空对象"；
删除类验收必须用它，不能用空 dict 证明目标已消失。
"""

from __future__ import annotations

import json
from pathlib import Path


def read_checked(path: Path) -> dict | None:
    """读取并校验根结构；读不到/根不是对象 → None。"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def read_path(path: Path) -> dict:
    return read_checked(path) or {}


def item(data: dict, item_id: str) -> dict:
    return next((entry for entry in data.get("items", [])
                 if isinstance(entry, dict) and entry.get("id") == item_id), {})


def semester_file(data_dir: Path, name: str) -> Path | None:
    """按当前注册表定位学期文件；没有当前学期返回 None（只读，不创建）。"""
    from src.models import semester_paths

    registry = semester_paths.read_registry(Path(data_dir))
    semester_id = str(registry.get("current_semester") or "")
    if not semester_id:
        return None
    return semester_paths.semester_dir(Path(data_dir), semester_id) / name


def read_semester_checked(data_dir: Path, name: str) -> dict | None:
    path = semester_file(data_dir, name)
    return read_checked(path) if path is not None else None


def read_semester(data_dir: Path, name: str) -> dict:
    """读按学期分的数据文件；读不到返回空 dict（需要区分时用 checked）。"""
    return read_semester_checked(data_dir, name) or {}
