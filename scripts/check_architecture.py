"""架构红线和 UI 参数候选检查；只读源码，不导入产品模块。"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = "src/services/single_instance.py"
APP_FILE = "src/app.py"
MAGIC_CALLS = frozenset({
    "setDuration", "setInterval", "singleShot", "start", "setFixedSize", "setFixedWidth",
    "setFixedHeight", "setMinimumSize", "setMinimumWidth", "setMinimumHeight", "setMaximumSize",
    "setMaximumWidth", "setMaximumHeight", "resize", "setGeometry", "QSize", "setSpacing", "setContentsMargins",
})


def dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return ""


def definitions(tree: ast.AST, name: str) -> list[ast.AST]:
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(dotted(target).rsplit(".", 1)[-1] == name for target in targets):
            found.append(node)
    return found


def redline_violations(sources: dict[str, str]) -> list[str]:
    trees: dict[str, ast.AST] = {}
    errors = []
    for path, source in sources.items():
        try:
            trees[path] = ast.parse(source)
        except SyntaxError as exc:
            errors.append(f"{path}:{exc.lineno} AST 无法解析")
    for name, owner in (("SINGLE_INSTANCE_KEY", KEY_FILE), ("_flash_timer", APP_FILE)):
        hits = [(path, node) for path, tree in trees.items() for node in definitions(tree, name)]
        if len(hits) != 1 or hits[0][0] != owner:
            errors.append(f"{name} 必须在 {owner} 唯一定义，实际 {len(hits)} 处")
    if APP_FILE in trees:
        errors.extend(flash_violations(trees[APP_FILE]))
    return errors


def flash_violations(tree: ast.AST) -> list[str]:
    timers = definitions(tree, "_flash_timer")
    if not timers or not isinstance(timers[0].value, ast.Call) or dotted(timers[0].value.func) != "QTimer":
        return ["_flash_timer 必须实际构造 QTimer"]
    calls = {dotted(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    required = {"self._flash_timer.timeout.connect", "self._flash_timer.start", "self._flash_timer.stop"}
    return [f"闪烁机制缺少 {name}" for name in sorted(required - calls)]


def check_redlines(root: Path = ROOT) -> list[str]:
    sources = {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
               for path in (root / "src").rglob("*.py")}
    return redline_violations(sources)


def magic_number_findings(source: str) -> list[tuple[int, str, list[int | float]]]:
    """只列 Qt 时长/尺寸调用的数字候选，不将取样当成违规判定。"""
    tree = ast.parse(source)
    findings = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or dotted(node.func).rsplit(".", 1)[-1] not in MAGIC_CALLS:
            continue
        values = [*node.args, *(k.value for k in node.keywords)]
        numbers = [n.value for value in values for n in ast.walk(value)
                   if isinstance(n, ast.Constant) and type(n.value) in (int, float)]
        if numbers:
            findings.append((node.lineno, dotted(node.func), numbers))
    return findings


def magic_report(root: Path = ROOT) -> list[str]:
    findings = []
    for path in sorted((root / "src/ui").rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        try:
            candidates = magic_number_findings(path.read_text(encoding="utf-8"))
            findings.extend(f"{relative}:{line} {name}{numbers}" for line, name, numbers in candidates)
        except (OSError, UnicodeError, SyntaxError) as exc:
            findings.append(f"{relative}: 未扫描（{exc}）")
    return findings
