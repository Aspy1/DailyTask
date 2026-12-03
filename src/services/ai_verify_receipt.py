"""从 actions 回执里提取本次创建对象的 ID（批次 1 基础）。"""

from __future__ import annotations


def created_id(operation: str, result: str) -> str:
    """`OK <op> <id> | …` → id；其它格式返回空串。"""
    parts = str(result or "").split()
    if len(parts) < 3 or parts[0] != "OK" or parts[1] != operation:
        return ""
    token = parts[2].strip("|,;")
    prefix, separator, suffix = token.rpartition("_")
    return token if separator and prefix and suffix.isdigit() else ""
