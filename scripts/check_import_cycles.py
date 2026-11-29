#!/usr/bin/env python3
"""只读扫描 Python 静态 import，报告强连通环组；默认不因存量环阻断。"""

from __future__ import annotations

import argparse
import ast
import io
import json
import tokenize
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def module_paths(source: Path) -> dict[str, Path]:
    """将包初始化文件与普通模块统一映射为限定模块名。"""
    if not source.is_dir():
        raise ValueError(f"源码目录不存在：{source}")
    modules = {}
    for path in sorted(source.rglob("*.py")):
        parts = list(path.relative_to(source.parent).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        modules[".".join(parts)] = path
    return modules


def _is_statement_end(kind: int, value: str) -> bool:
    return kind in {tokenize.NEWLINE, tokenize.ENDMARKER} or value == ";"


def _advance(at_start: bool, depth: int, kind: int, value: str) -> tuple[bool, int]:
    """推进词法状态：返回 (是否语句起点, 括号深度)。"""
    if kind in {tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT}:
        return True, depth
    if kind == tokenize.OP:
        if value in "([{":
            depth += 1
        elif value in ")]}":
            depth -= 1
        return depth == 0 and value in {":", ";"}, depth
    if kind in {tokenize.NL, tokenize.COMMENT, tokenize.ENDMARKER}:
        return at_start, depth
    return False, depth


def _statement_tokens(text: str) -> Iterator[tuple[int, list[tuple[int, str]]]]:
    """按语句切出 import 片段，避免旧版 AST 因新语法放弃整份文件。"""
    statement: list[tuple[int, str]] = []
    start_line = 0
    at_start = True
    depth = 0
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        kind, value = token.type, token.string
        if kind == tokenize.NAME and value in {"from", "import"} and at_start:
            start_line = token.start[0]
            statement = [(kind, value)]
            at_start = False
            continue
        if statement and _is_statement_end(kind, value):
            yield start_line, statement
            statement = []
        elif statement:
            statement.append((kind, value))
        at_start, depth = _advance(at_start, depth, kind, value)


def _parse_statement(start_line: int, statement: list[tuple[int, str]]) -> ast.Import | ast.ImportFrom:
    node = ast.parse(tokenize.untokenize(statement)).body[0]
    ast.increment_lineno(node, start_line - 1)
    return node


def import_statements(text: str) -> list[ast.Import | ast.ImportFrom]:
    """仅解析 import 语句，避免宿主新版本语法使旧版 AST 漏扫整个文件。"""
    return [_parse_statement(start, tokens) for start, tokens in _statement_tokens(text)]


def _absolute_base(node: ast.ImportFrom, module: str, is_package: bool) -> str:
    """把相对导入还原成绝对模块前缀；越过顶层包时报错。"""
    base = node.module or ""
    if not node.level:
        return base
    package = module if is_package else module.rpartition(".")[0]
    parts = package.split(".") if package else []
    if node.level > len(parts):
        raise ValueError(f"{module}:{node.lineno}：相对导入越过顶层包")
    return ".".join(parts[:len(parts) - node.level + 1] + ([base] if base else []))


def import_targets(node: ast.Import | ast.ImportFrom, module: str,
                   is_package: bool, modules: set[str]) -> set[str]:
    """解析绝对/相对导入；from-import 同时检查真实子模块与包入口。"""
    if isinstance(node, ast.Import):
        return {alias.name for alias in node.names if alias.name in modules}
    base = _absolute_base(node, module, is_package)
    targets = {base} if base in modules and base != module else set()
    targets.update(f"{base}.{alias.name}" for alias in node.names
                   if f"{base}.{alias.name}" in modules)
    return targets


def build_graph(source: Path) -> tuple[dict[str, set[str]], dict[tuple[str, str], list[str]]]:
    """只读源码，保留每条内部依赖的文件与行号；不导入产品模块。"""
    paths = module_paths(source)
    modules = set(paths)
    graph: dict[str, set[str]] = {name: set() for name in paths}
    locations: dict[tuple[str, str], list[str]] = {}
    for module, path in paths.items():
        for node in import_statements(path.read_text(encoding="utf-8-sig")):
            targets = import_targets(node, module, path.name == "__init__.py", modules)
            for target in sorted(targets):
                graph[module].add(target)
                location = f"{path.relative_to(source.parent).as_posix()}:{node.lineno}"
                locations.setdefault((module, target), []).append(location)
    return graph, locations


def _reverse_edges(graph: dict[str, set[str]]) -> dict[str, set[str]]:
    reverse: dict[str, set[str]] = {node: set() for node in graph}
    for node, targets in graph.items():
        for target in targets:
            reverse[target].add(node)
    return reverse


def _finish_order(graph: dict[str, set[str]]) -> list[str]:
    """迭代式 DFS 后序，避免递归上限。"""
    visited: set[str] = set()
    finished: list[str] = []
    for root in sorted(graph):
        stack = [(root, False)]
        while stack:
            node, expanded = stack.pop()
            if expanded:
                finished.append(node)
            elif node not in visited:
                visited.add(node)
                stack.append((node, True))
                stack.extend((child, False) for child in sorted(graph[node], reverse=True)
                             if child not in visited)
    return finished


def _components(reverse: dict[str, set[str]], finished: list[str],
                graph: dict[str, set[str]]) -> list[tuple[str, ...]]:
    assigned: set[str] = set()
    cycles = []
    for root in reversed(finished):
        component: set[str] = set()
        pending = [root]
        while pending:
            node = pending.pop()
            if node not in assigned:
                assigned.add(node)
                component.add(node)
                pending.extend(sorted(reverse[node] - assigned, reverse=True))
        if len(component) > 1 or (root in component and root in graph[root]):
            cycles.append(tuple(sorted(component)))
    return cycles


def cycle_components(graph: dict[str, set[str]]) -> list[tuple[str, ...]]:
    """迭代式 Kosaraju，按强连通分量报告，避免枚举所有简单环的指数开销。"""
    return sorted(_components(_reverse_edges(graph), _finish_order(graph), graph))


def render_report(graph: dict[str, set[str]], locations: dict[tuple[str, str], list[str]]) -> str:
    cycles = cycle_components(graph)
    lines = ["# src 静态循环依赖扫描", "",
             f"模块数：{len(graph)}；内部边数：{sum(map(len, graph.values()))}；环组数：{len(cycles)}。", "",
             "口径：环组是强连通分量，并非所有简单环的数量。包含函数内、条件分支及 TYPE_CHECKING 的静态导入；",
             "不执行源码，不判定运行时是否实际触发，不解析动态导入、隐式包初始化或反射。", "",
             "默认 report 模式：存量环不改变退出码；--strict 因环返回 1，传 --baseline 时仅新增循环边失败。", ""]
    for number, component in enumerate(cycles, 1):
        lines.extend([f"## 环组 {number}（{len(component)} 个模块）", ""])
        for module in component:
            lines.append(f"- `{module}`")
        lines.extend(["", "组内依赖证据：", ""])
        for origin in component:
            for target in sorted(graph[origin] & set(component)):
                evidence = "、".join(f"`{item}`" for item in locations[(origin, target)])
                lines.append(f"- `{origin} -> {target}`：{evidence}")
        lines.append("")
    return "\n".join(lines)


def load_baseline(path: Path) -> set[tuple[str, str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("循环基线 version 必须为 1")
    edges = payload.get("edges")
    if not isinstance(edges, list) or any(
        not isinstance(edge, list) or len(edge) != 2
        or not all(isinstance(node, str) for node in edge) for edge in edges
    ):
        raise ValueError("循环基线 edges 必须是模块名二元列表")
    return {tuple(edge) for edge in edges}


def cycle_edges(graph: dict[str, set[str]]) -> set[tuple[str, str]]:
    """当前所有环内边（SCC 内部的边）。"""
    return {(origin, target) for component in cycle_components(graph)
            for origin in component for target in graph[origin] & set(component)}


def unreviewed_cycle_edges(graph: dict[str, set[str]], allowed: set[tuple[str, str]]) -> set[tuple[str, str]]:
    return cycle_edges(graph) - allowed


def stale_baseline_edges(graph: dict[str, set[str]], allowed: set[tuple[str, str]]) -> set[tuple[str, str]]:
    """基线里有、但当前已不在环内的边：必须从基线删除。"""
    return allowed - cycle_edges(graph)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "src", help="只读扫描的包目录")
    parser.add_argument("--strict", action="store_true", help="发现环（传入基线时仅新增循环边）退出 1")
    parser.add_argument("--baseline", type=Path, help="可选既有循环边基线；只读，不新增或重写")
    parser.add_argument("--allow-stale", action="store_true",
                        help="允许基线里已消失的边（仅过渡期用；CI 不带）")
    args = parser.parse_args(argv)
    try:
        graph, locations = build_graph(args.source.resolve())
        allowed = load_baseline(args.baseline) if args.baseline else set()
    except (OSError, UnicodeError, ValueError, SyntaxError, tokenize.TokenError) as exc:
        parser.exit(2, f"扫描失败（不是通过）：{exc}\n")
    print(render_report(graph, locations))
    new_edges = unreviewed_cycle_edges(graph, allowed)
    stale = stale_baseline_edges(graph, allowed) if args.baseline else set()
    if args.baseline:
        print(f"基线外循环边：{len(new_edges)}。")
        for origin, target in sorted(new_edges):
            print(f"- {origin} -> {target}")
        print(f"基线过期：{len(stale)}。")
        for origin, target in sorted(stale):
            print(f"- {origin} -> {target}（已不在环内，请从基线删除）")
    failed = bool(new_edges) or (bool(stale) and not args.allow_stale)
    return int(args.strict and failed)


if __name__ == "__main__":
    raise SystemExit(main())
