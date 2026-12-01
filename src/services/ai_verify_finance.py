"""财务初始值验收（从 `ai_verify` 拆出，控制单文件行数）。"""

from __future__ import annotations

import math
from pathlib import Path

from src.services.ai_verify_read import read_checked

VERIFIED = "verified"
MISMATCH = "mismatch"
UNVERIFIED = "unverified"


def _finance_wants(args: dict) -> tuple[dict[str, float], str]:
    """命令里显式给出的财务字段 → 有限浮点；返回 (期望, 错误说明)。"""
    wants: dict[str, float] = {}
    for field in ("balance", "monthly_income", "fixed_expenses"):
        if field not in args:
            continue
        try:
            want = float(args[field])
        except (TypeError, ValueError):
            return {}, f"{field} 参数不是数字（{args[field]!r}），未验收"
        if not math.isfinite(want):
            return {}, f"{field} 参数不是有限数字，未验收"
        wants[field] = want
    return wants, ""


def _finance_problems(after: dict, wants: dict[str, float]) -> tuple[list[str], int]:
    """比对实际落盘值；返回 (失败字段, 实际核对数量)。"""
    failed: list[str] = []
    checked = 0
    for field, want in wants.items():
        if field not in after:
            failed.append(f"{field}（缺失）")
            continue
        try:
            got = float(after[field])
        except (TypeError, ValueError):
            failed.append(f"{field}（不是数字）")
            continue
        checked += 1
        if not math.isfinite(got) or abs(got - want) >= 0.005:
            failed.append(field)
    return failed, checked


def check_finance_set(before: dict, args: dict, data_dir: Path) -> tuple[str, str]:
    data = read_checked(Path(data_dir) / "expenses.json")
    if data is None:
        return UNVERIFIED, "验收读不到 expenses.json，无法核对财务值"
    after = data.get("finance")
    if not isinstance(after, dict):
        return UNVERIFIED, "expenses.json 的 finance 结构不对，无法核对"
    wants, error = _finance_wants(args)
    if error:
        return UNVERIFIED, error
    failed, checked = _finance_problems(after, wants)
    if failed:
        return MISMATCH, f"没写进去：{'、'.join(failed)}"
    if not checked:
        return UNVERIFIED, "没有可核对的财务字段，未验收"
    return VERIFIED, "财务初始值已核对"


