#!/usr/bin/env python
"""离线校验治理规则结构、AST 检查点及模型复核小节；失败退出 1。"""

from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "scripts/governance_rules.json"
MODEL_RULES = ROOT / "MD-files/MODEL_REVIEW_RULES.md"
LEVELS = frozenset({"block", "ratchet", "report"})
MODES = frozenset({"auto", "model", "policy"})
RULE_ID = re.compile(r"[STCXDEPH]-\d{2}\Z")


def load_rules(path: Path) -> list[dict]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("rules"), list):
        raise ValueError("登记表必须是含 rules 列表的对象")
    return document["rules"]


def defines_name(node: ast.stmt, name: str) -> bool:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return node.name == name
    if isinstance(node, ast.Assign):
        return any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    if isinstance(node, ast.AnnAssign):
        return isinstance(node.target, ast.Name) and node.target.id == name
    return False


def symbol_exists(scope: ast.Module | ast.ClassDef, symbol: str) -> bool:
    """只接受当前作用域的真实定义，不接受注释、字符串或其他类的同名方法。"""
    head, separator, tail = symbol.partition(".")
    for node in scope.body:
        if not defines_name(node, head):
            continue
        if not separator:
            return True
        if isinstance(node, ast.ClassDef) and symbol_exists(node, tail):
            return True
    return False


def checkpoint_path(path_text: str, root: Path) -> Path:
    relative = Path(path_text)
    if not path_text or relative.is_absolute() or relative.suffix != ".py":
        raise ValueError("检查点必须是仓库内的相对 Python 路径")
    target = (root / relative).resolve()
    target.relative_to(root.resolve())
    return target


def checkpoint_error(entry: str, root: Path) -> str | None:
    path_text, separator, symbol = entry.partition("::")
    if not separator or not symbol or not all(part.isidentifier() for part in symbol.split(".")):
        return "检查点必须为 脚本.py::符号"
    try:
        target = checkpoint_path(path_text, root)
        tree = ast.parse(target.read_text(encoding="utf-8"), filename=path_text)
    except (OSError, UnicodeError, SyntaxError, ValueError, RuntimeError) as exc:
        return f"无法读取或解析检查点：{exc}"
    if not symbol_exists(tree, symbol):
        return f"AST 中无符号定义 {symbol}"
    return None


def identity_errors(rule: dict, seen: set[str]) -> list[str]:
    rid = rule.get("id")
    errors: list[str] = []
    if not isinstance(rid, str) or not RULE_ID.fullmatch(rid):
        errors.append(f"{rid!r}: id 必须为类别字母及两位编号")
    elif rid in seen:
        errors.append(f"{rid}: id 重复")
    else:
        seen.add(rid)
    title = rule.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append(f"{rid}: title 必须是非空字符串")
    return errors


def classification_errors(rule: dict) -> list[str]:
    rid, errors = rule.get("id"), []
    for key, allowed in (("level", LEVELS), ("mode", MODES)):
        value = rule.get(key)
        if not isinstance(value, str) or value not in allowed:
            errors.append(f"{rid}: 非法 {key} {value!r}")
    if rule.get("mode") == "model" and rule.get("level") == "block":
        errors.append(f"{rid}: model 不得为 block")
    return errors


def valid_checkpoints(entries: object) -> bool:
    return isinstance(entries, list) and all(isinstance(item, str) and item.strip() for item in entries)


def enforcement_errors(rule: dict, root: Path) -> list[str]:
    rid, entries = rule.get("id"), rule.get("enforced_by")
    if not valid_checkpoints(entries):
        return [f"{rid}: enforced_by 必须是非空字符串组成的列表（或空列表）"]
    errors: list[str] = []
    if rule.get("mode") == "auto":
        if not entries:
            errors.append(f"{rid}: auto 必须有 enforced_by")
        elif "checker" in rule and rule["checker"] not in entries:
            errors.append(f"{rid}: 兼容 checker 必须包含于 enforced_by")
    for entry in entries:
        problem = checkpoint_error(entry, root)
        if problem:
            errors.append(f"{rid}: {entry}: {problem}")
    return errors


def model_rule_ids(text: str) -> set[str]:
    """小节必须是真正的 Markdown 标题；代码块中的示例不算覆盖。"""
    ids: set[str] = set()
    fence = ""
    for line in text.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if marker:
            run, suffix = marker.groups()
            if not fence:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence) and not suffix.strip():
                fence = ""
            continue
        heading = re.match(r"^ {0,3}#{2,6}[ \t]+([STCXDEP]-\d{2})(?:[ \t]|$)", line)
        if not fence and heading:
            ids.add(heading.group(1))
    return ids


def model_coverage(rules: list[dict], root: Path, text: str | None) -> tuple[set[str], list[str]]:
    errors: list[str] = []
    needs_model = any(isinstance(rule, dict) and rule.get("mode") == "model" for rule in rules)
    if needs_model and text is None:
        try:
            text = (root / "MD-files/MODEL_REVIEW_RULES.md").read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            errors.append(f"无法读取模型复核文档：{exc}")
    return model_rule_ids(text or ""), errors


def validate_rules(rules: object, root: Path = ROOT, model_text: str | None = None) -> list[str]:
    if not isinstance(rules, list) or not rules:
        return ["rules 必须是非空列表"]
    model_ids, errors = model_coverage(rules, root, model_text)
    seen: set[str] = set()
    for index, rule in enumerate(rules):
        if not isinstance(rule, dict):
            errors.append(f"rules[{index}]: 规则必须是对象")
            continue
        errors.extend(identity_errors(rule, seen))
        errors.extend(classification_errors(rule))
        errors.extend(enforcement_errors(rule, root))
        rid = rule.get("id")
        if rule.get("mode") == "model" and str(rid) not in model_ids:
            errors.append(f"{rid}: 缺少同名模型复核小节")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=REGISTRY, help="规则登记表路径")
    parser.add_argument("--model-rules", type=Path, default=MODEL_RULES, help="模型复核文档路径")
    args = parser.parse_args(argv)
    try:
        rules = load_rules(args.registry)
        model_text = args.model_rules.read_text(encoding="utf-8")
        errors = validate_rules(rules, root=ROOT, model_text=model_text)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"规则登记表检查失败：{exc}")
        return 1
    if errors:
        for error in errors:
            print(f"规则登记表错误：{error}")
        return 1
    print(f"规则登记表一致：{len(rules)} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
