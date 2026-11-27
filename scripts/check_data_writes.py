"""AST 扫描 data JSON 直接写入；只读源码，不访问真实 data 目录。"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WHITELIST = frozenset({
    "src/models/base.py", "src/services/data_manager.py", "src/services/weather_store.py",
    "src/services/ai_undo.py", "src/services/plugin_manager.py", "src/services/settings_manager.py",
    # 生成类脚本：原子写 data/search_index.json（派生索引，不是业务数据；删了可重建）
    "scripts/build_index.py",
})
WRITE_METHODS = {"write_text", "write_bytes"}
COPY_METHODS = {"replace", "rename", "copy", "copy2", "copyfile"}
DATA_NAME = re.compile(r"(?:^|_)data_(?:dir|path|root)$", re.I)


def dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return ""


def path_parts(node: ast.AST, known: dict[str, set[str]]) -> set[str]:
    parts: set[str] = set()
    for child in ast.walk(node):
        name = dotted(child)
        parts.update(known.get(name, set()))
        if DATA_NAME.search(name.rsplit(".", 1)[-1]):
            parts.add("data")
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            value = child.value.replace("\\", "/")
            if "data" in value.split("/"):
                parts.add("data")
            if ".json" in value:
                parts.add("json")
    return parts


def assigned_paths(tree: ast.AST) -> dict[str, set[str]]:
    """保守传播文件内路径标记；不是跨函数、动态值的数据流证明。"""
    assignments = [n for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AnnAssign))]
    known: dict[str, set[str]] = {}
    changed = True
    while changed:
        changed = False
        for node in assignments:
            if node.value is None:
                continue
            parts = path_parts(node.value, known)
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                name = dotted(target)
                previous = known.get(name, set())
                if name and parts - previous:
                    known[name] = previous | parts
                    changed = True
    return known


def writing_mode(node: ast.Call, index: int) -> bool:
    mode = next((k.value for k in node.keywords if k.arg == "mode"), None)
    if mode is None and len(node.args) > index:
        mode = node.args[index]
    return (isinstance(mode, ast.Constant) and isinstance(mode.value, str)
            and any(char in mode.value for char in "wax+"))


def file_argument(node: ast.Call) -> ast.AST | None:
    if node.args:
        return node.args[0]
    return next((k.value for k in node.keywords if k.arg == "file"), None)


def copy_target(node: ast.Call) -> ast.AST | None:
    if node.func.attr in COPY_METHODS and len(node.args) >= 2:
        return node.args[1]
    if node.func.attr in {"replace", "rename"} and node.args:
        return node.args[0]
    return None


def write_target(node: ast.Call) -> ast.AST | None:
    name = dotted(node.func)
    if name in {"open", "io.open", "builtins.open"} and writing_mode(node, 1):
        return file_argument(node)
    if not isinstance(node.func, ast.Attribute):
        return None
    if node.func.attr in WRITE_METHODS:
        return node.func.value
    if node.func.attr == "open" and writing_mode(node, 0):
        return node.func.value
    return copy_target(node)


def scope_name(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> str:
    scope = []
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            scope.append(node.name)
    return ".".join(reversed(scope)) or "<module>"


def scan_source(source: str, path: str) -> list[dict]:
    if path in WHITELIST:
        return []
    tree = ast.parse(source)
    known = assigned_paths(tree)
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    findings = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = write_target(node)
        if target is None or not {"data", "json"} <= path_parts(target, known):
            continue
        digest = hashlib.sha256(ast.dump(node).encode()).hexdigest()[:16]
        key = f"{path}::{scope_name(node, parents)}::{digest}"
        findings.append({"key": key, "line": node.lineno, "path": path})
    return findings


def collect(root: Path) -> tuple[list[dict], list[str]]:
    findings, errors = [], []
    for directory in ("src", "scripts", "plugins"):
        for path in sorted((root / directory).rglob("*.py")):
            relative = path.relative_to(root).as_posix()
            try:
                findings.extend(scan_source(path.read_text(encoding="utf-8"), relative))
            except (OSError, UnicodeError, SyntaxError) as exc:
                errors.append(f"{relative}: AST 无法扫描：{exc}")
    return findings, errors


def new_findings(findings: list[dict], baseline: dict[str, int]) -> list[str]:
    counts = Counter(item["key"] for item in findings)
    return [f"{key}（{count} > {baseline.get(key, 0)}）"
            for key, count in sorted(counts.items()) if count > baseline.get(key, 0)]


def violations(root: Path = ROOT) -> list[str]:
    findings, errors = collect(root)
    try:
        base = json.loads((root / "scripts/data_write_baseline.json").read_text(encoding="utf-8"))
        counts = base["violations"]
        if not isinstance(counts, dict) or any(type(v) is not int or v < 0 for v in counts.values()):
            raise ValueError("violations 必须是非负整数映射")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return [*errors, f"DATA-WRITE 基线不可用：{exc}"]
    return errors + new_findings(findings, counts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="新增写入或扫描失败退出 1")
    args = parser.parse_args(argv)
    issues = violations()
    print("\n".join(issues) if issues else "DATA-WRITE 无新增白名单外写入")
    return int(bool(issues) and args.strict)


if __name__ == "__main__":
    raise SystemExit(main())
