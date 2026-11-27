"""质量门禁的纯 AST 探测器，不依赖 Qt 或外部工具。"""

from __future__ import annotations

import ast
import re


def id_name(node: ast.AST | str) -> bool:
    if isinstance(node, ast.Name):
        text = node.id
    elif isinstance(node, ast.Attribute):
        text = node.attr
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        text = node.value
    elif isinstance(node, str):
        text = node
    else:
        return False
    return bool(re.search(r"(?:^|_)ids?$|(?:Id|ID)$|^[a-z]id$", text))


def len_plus_one(node: ast.AST) -> bool:
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Add):
        return False
    for call, one in ((node.left, node.right), (node.right, node.left)):
        if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "len"
                and isinstance(one, ast.Constant) and type(one.value) is int and one.value == 1):
            return True
    return False


def assignment_id_context(node: ast.AST) -> bool:
    if isinstance(node, ast.Assign):
        return any(id_name(target) for target in node.targets)
    if isinstance(node, (ast.AnnAssign, ast.NamedExpr)):
        return id_name(node.target)
    if isinstance(node, ast.keyword):
        return id_name(node.arg or "")
    return False


def dictionary_id_context(node: ast.Dict, child: ast.AST) -> bool:
    return any(value is child and key is not None and id_name(key)
               for key, value in zip(node.keys, node.values, strict=True))


def formatted_id_context(node: ast.JoinedStr) -> bool:
    prefix = node.values[0] if node.values else None
    return (isinstance(prefix, ast.Constant)
            and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9]*[_-]", str(prefix.value))))


def id_context(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    child = node
    while child in parents:
        parent = parents[child]
        if assignment_id_context(parent):
            return True
        if isinstance(parent, ast.Dict) and dictionary_id_context(parent, child):
            return True
        if isinstance(parent, ast.JoinedStr) and formatted_id_context(parent):
            return True
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return id_name(parent.name) and any(isinstance(n, ast.Return) for n in ast.walk(child))
        child = parent
    return False


def id_generation_lines(source: str) -> list[int]:
    tree = ast.parse(source)
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    return sorted({node.lineno for node in ast.walk(tree)
                   if len_plus_one(node) and id_context(node, parents)})
