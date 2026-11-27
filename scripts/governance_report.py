#!/usr/bin/env python
"""治理规则覆盖报告：每条规范都必须指向一个能执行的检查点。

**为什么需要它**：规范里最危险的不是写错，而是写了却没人执行——"必须/禁止"变成模型自证。
本脚本读取 `scripts/governance_rules.json`，验证：

    ENFORCED   声明的检查点（脚本/测试/配置）确实存在
    COVERED    规则是否至少有一个检查点
    RATCHET    未覆盖的规则集合只能缩小（基线 `scripts/governance_baseline.json`）

所以"新增一条没有检查点的规则"会直接让门禁变红，逼着要么补检查、要么别写。

用法：
    .venv\\Scripts\\python.exe scripts/governance_report.py            # 只报告
    .venv\\Scripts\\python.exe scripts/governance_report.py --strict   # 有新增未覆盖/断链退出 1
    .venv\\Scripts\\python.exe scripts/governance_report.py --write-baseline
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES_FILE = Path(__file__).resolve().parent / "governance_rules.json"
BASELINE = Path(__file__).resolve().parent / "governance_baseline.json"


def load_rules() -> list[dict]:
    data = json.loads(RULES_FILE.read_text(encoding="utf-8"))
    rules = data.get("rules")
    if not isinstance(rules, list):
        raise ValueError("governance_rules.json 缺少 rules 列表")
    return rules


def check_enforcement(entry: str) -> bool:
    """enforced_by 支持 `path` 与 `path::symbol`；返回检查点是否存在。"""
    path_part, sep, symbol = entry.partition("::")
    target = (ROOT / path_part).resolve()
    try:
        target.relative_to(ROOT)
    except ValueError:
        return False
    if not target.is_file():
        return False
    if not sep:
        return True
    if target.suffix != ".py" or not symbol:
        return False
    try:
        tree = ast.parse(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, SyntaxError):
        return False
    return symbol_exists(tree, symbol)


def defines_name(node: ast.AST, name: str) -> bool:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return node.name == name
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        return any(isinstance(target, ast.Name) and target.id == name for target in targets)
    return False


def symbol_exists(tree: ast.AST, symbol: str) -> bool:
    """验证定义/常量；支持 Class.method，不把注释或字符串算符号。"""
    nodes = [tree]
    for part in symbol.split("."):
        nodes = [node for parent in nodes for node in getattr(parent, "body", [])
                 if defines_name(node, part)]
    return bool(nodes)


def identity_errors(rule: dict, seen: set[str]) -> list[str]:
    rid = rule.get("id")
    errors = []
    if not isinstance(rid, str) or not re.fullmatch(r"[A-Z]-\d{2}", rid) or rid in seen:
        errors.append(f"{rid}: ID 缺失、格式错误或重复")
    seen.add(str(rid))
    if rule.get("mode") not in {"auto", "model", "policy"} or rule.get("level") not in {"block", "ratchet", "report"}:
        errors.append(f"{rid}: mode/level 无效")
    return errors


def checkpoint_errors(rule: dict, entries: list[str]) -> list[str]:
    rid = rule.get("id")
    errors = []
    if rule.get("mode") == "auto" and (not entries or rule.get("checker") not in entries):
        errors.append(f"{rid}: auto 必须有包含 checker 的 enforced_by")
    errors.extend(f"{rid}: 检查点不存在 {entry}" for entry in entries if not check_enforcement(entry))
    return errors


def model_errors(rule: dict, model_text: str) -> list[str]:
    rid = rule.get("id")
    errors = []
    if rule.get("level") == "block":
        errors.append(f"{rid}: model 与 block 矛盾")
    if not re.search(rf"^#{{2,6}}\s+{re.escape(str(rid))}(?:\s|$)", model_text, re.M):
        errors.append(f"{rid}: 缺少同名模型复核小节")
    return errors


def validate_rules(rules: list[dict], model_text: str | None = None) -> list[str]:
    """登记表的结构矛盾必须报错，不能借路径存在伪装自动覆盖。"""
    if model_text is None:
        model_text = (ROOT / "MD-files/MODEL_REVIEW_RULES.md").read_text(encoding="utf-8")
    errors: list[str] = []
    seen: set[str] = set()
    for rule in rules:
        if not isinstance(rule, dict):
            errors.append("规则必须是对象")
            continue
        rid = rule.get("id")
        errors.extend(identity_errors(rule, seen))
        checker, entries = rule.get("checker"), rule.get("enforced_by")
        if not isinstance(checker, str) or not checker:
            errors.append(f"{rid}: 缺少 checker")
        if not isinstance(entries, list) or any(not isinstance(e, str) for e in entries):
            errors.append(f"{rid}: enforced_by 必须是字符串列表")
            continue
        errors.extend(checkpoint_errors(rule, entries))
        if rule.get("mode") == "model":
            errors.extend(model_errors(rule, model_text))
    return errors


def evaluate(rules: list[dict]) -> tuple[list[str], list[str], list[tuple[str, str]]]:
    """返回 (有检查点的规则, 未覆盖的规则, 断链的 (规则, 检查点))。"""
    covered: list[str] = []
    uncovered: list[str] = []
    broken: list[tuple[str, str]] = []
    for rule in rules:
        if rule.get("mode") in {"model", "policy"}:
            continue
        rid = str(rule.get("id", "?"))
        entries = [e for e in rule.get("enforced_by", []) if isinstance(e, str)]
        missing = [e for e in entries if not check_enforcement(e)]
        broken.extend((rid, e) for e in missing)
        if entries and not missing:
            covered.append(rid)
        else:
            uncovered.append(rid)
    return covered, uncovered, broken


def print_report(rules: list[dict], covered: list[str], uncovered: list[str],
                 broken: list[tuple[str, str]]) -> None:
    total = sum(r.get("mode") == "auto" for r in rules)
    ratio = (len(covered) / total * 100) if total else 0.0
    titles = {str(r.get("id")): r.get("title", "") for r in rules}
    print("── 治理规则覆盖 ──")
    print(f"   登记 {len(rules)} 条 · auto {total} 条 · 自动检查点有效 {len(covered)} 条 · 覆盖 {ratio:.0f}%")
    for mode in ("model", "policy"):
        ids = [r["id"] for r in rules if r.get("mode") == mode]
        print(f"   {mode} {len(ids)} 条（不计自动覆盖）：" + "、".join(ids))
    for rid in uncovered:
        print(f"   [未覆盖] {rid:<6} {titles.get(rid, '')}")
    for rid, entry in broken:
        print(f"   [断链]   {rid:<6} -> {entry} 不存在")


def write_baseline(uncovered: list[str]) -> None:
    old = set(json.loads(BASELINE.read_text(encoding="utf-8"))["uncovered"])
    if set(uncovered) - old:
        raise ValueError("禁止扩大未覆盖基线")
    BASELINE.write_text(
        json.dumps({"uncovered": sorted(uncovered)}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"   已写入 {BASELINE.name}：{len(uncovered)} 条未覆盖")


def ratchet(uncovered: list[str], broken: list[tuple[str, str]]) -> bool:
    """与基线比较；返回是否通过（未覆盖集合不扩大、无断链）。"""
    if not BASELINE.exists():
        print("   基线文件缺失（首次请跑 --write-baseline）")
        return False
    old = set(json.loads(BASELINE.read_text(encoding="utf-8")).get("uncovered", []))
    new = sorted(set(uncovered) - old)
    if new:
        print(f"   新增未覆盖规则 {len(new)} 条：" + "、".join(new))
    else:
        print("   未覆盖规则集合没有扩大")
    failed = bool(broken) or bool(new)
    print(f"   结果：{'通过' if not failed else '失败'}")
    return not failed


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="断链或新增未覆盖规则时退出 1（CI）")
    ap.add_argument("--write-baseline", action="store_true", help="把当前未覆盖规则写入基线")
    args = ap.parse_args(argv)

    try:
        rules = load_rules()
        errors = validate_rules(rules)
    except (OSError, ValueError) as exc:
        print(f"读取规则表失败：{exc}")
        return 1 if args.strict else 0

    if errors:
        print("\n".join(errors))
        return 1
    if __package__:
        from . import gen_rules_matrix
    else:
        import gen_rules_matrix
    if gen_rules_matrix.main(["--check"]):
        return 1
    covered, uncovered, broken = evaluate(rules)
    print_report(rules, covered, uncovered, broken)
    if args.write_baseline:
        write_baseline(uncovered)
        return 0
    return 0 if ratchet(uncovered, broken) or not args.strict else 1


if __name__ == "__main__":
    sys.exit(main())
