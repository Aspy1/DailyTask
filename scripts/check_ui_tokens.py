#!/usr/bin/env python
"""检查 UI 代码是否符合设计令牌约束（CODE_STANDARDS §H）。

单一真值：design/tokens.json

检查项：
  COLOR      字面量颜色（#hex / rgb() / rgba()）→ 建议改用对应 token
  QSS-CLASS  自定义类名 QSS 选择器（R-008：Windows PySide6 不生效）
  QFONT      QFont(..., <int>) 硬编码字号 → 建议 SIZE_* 常量
  TOKEN-NAME 疑似令牌名拼写错误（不在 tokens.json 中）

用法：
    .venv\\Scripts\\python.exe scripts/check_ui_tokens.py [路径 ...] [--strict] [--check-px]

退出码：默认 0（只报告）；`--strict` 时若有违规返回 1（供 CI/pre-commit）。
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import textwrap
import tokenize
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parent.parent
TOKENS_FILE = ROOT / "design/tokens.json"

RE_HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
RE_RGB = re.compile(r"\brgba?\(\s*\d[^)]*\)")   # 必须紧跟数字：`rgba({x},{y})` 是构造式，不是字面量
# 误报豁免：`ERRORS #020` / `条目 #012` 这类**问题编号**不是颜色字面量
RE_ISSUE_REF = re.compile(r"(?:ERRORS|ERR|条目|问题|issue)\s*#\d+\b", re.IGNORECASE)
RE_QSS_CLASS = re.compile(
    r"(?<![\w.#])(_?[A-Z][A-Za-z0-9_]*)\s*\{\{?(?=\s*(?:$|\}|[a-z-]+\s*:))")
QT_QSS_CLASSES = frozenset(["QAbstractButton", "QAbstractItemView", "QAbstractScrollArea", "QAbstractSlider", "QAbstractSpinBox", "QCalendarWidget", "QCheckBox", "QComboBox", "QCommandLinkButton", "QDateEdit", "QDateTimeEdit", "QDial", "QDialog", "QDialogButtonBox", "QDockWidget", "QDoubleSpinBox", "QFocusFrame", "QFontComboBox", "QFrame", "QGroupBox", "QHeaderView", "QLabel", "QLCDNumber", "QLineEdit", "QListView", "QListWidget", "QMainWindow", "QMdiArea", "QMdiSubWindow", "QMenu", "QMenuBar", "QMessageBox", "QPlainTextEdit", "QProgressBar", "QPushButton", "QRadioButton", "QRubberBand", "QScrollArea", "QScrollBar", "QSizeGrip", "QSlider", "QSpinBox", "QSplashScreen", "QSplitter", "QSplitterHandle", "QStackedWidget", "QStatusBar", "QTabBar", "QTableView", "QTableWidget", "QTabWidget", "QTextBrowser", "QTextEdit", "QTimeEdit", "QToolBar", "QToolBox", "QToolButton", "QToolTip", "QTreeView", "QTreeWidget", "QWidget", "QWizard", "QWizardPage"])
RE_PX = re.compile(r"font-size:\s*(\d+)px")
# 固定尺寸里写死的像素（`setFixedHeight(36)` / `setFixedSize(44, 24)`）——
# 应改用 tokens 的 `controls`（审查 §6.2："另检查当前盲区"）
RE_SIZE_SETTER = re.compile(r"set(?:Fixed|Minimum|Maximum)(?:Height|Width|Size)")

# 行级豁免：行内出现该标记则跳过（用于图标绘制等非 QSS 场景）
IGNORE_MARK = "token-check: ignore"


def _parse_source(source: str) -> ast.Module | None:
    """不完整的单行或当前解释器不支持的语法，交由扫描入口逐行回退。"""
    try:
        return ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return None


def _call_name(node: ast.Call) -> str:
    return getattr(node.func, "id", getattr(node.func, "attr", ""))


def _is_integer(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is int


def _qfont_sizes(node: ast.Call) -> list[str]:
    positional = node.args[1:2]
    if any(isinstance(arg, ast.Starred) for arg in node.args[:2]):
        positional = []
    candidates = positional + [kw.value for kw in node.keywords if kw.arg == "pointSize"]
    return [str(arg.value) for arg in candidates if _is_integer(arg)]


def find_qfont_sizes(line: str) -> list[str]:
    """按 Python 语法检查字号字面量，支持跨行及 pointSize 关键字。

    常量名、运算表达式、布尔值和字重不是整数字号字面量。
    """
    tree = _parse_source(line)
    if tree is None:
        return []
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node) == "QFont":
            out.extend(_qfont_sizes(node))
    return out

SKIP_DIRS = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "build", "dist"}
# 令牌文件本身就是颜色字面量的定义处，不参与检查
SKIP_FILES = {"design/tokens.json"}
TOKEN_GROUPS = ("controls", "layout", "spacing", "radius", "motion", "surfaces",
                "font", "sizes", "text_roles")
TOKEN_MAPPINGS = frozenset(section.upper() for section in TOKEN_GROUPS)
# design/tokens.json 的 color_notes 明确将这个存量字段定义为长度，保持兼容。
LEGACY_COLOR_TYPES = {"badge_radius": int}


def _token_mapping(value: object, section: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{TOKENS_FILE}: {section} must be an object")
    return value


def _theme_colors(data: dict) -> dict:
    colors = _token_mapping(data.get("colors"), "colors")
    themes = {mode: _token_mapping(colors.get(mode), f"colors.{mode}")
              for mode in ("light", "dark")}
    if themes["light"].keys() != themes["dark"].keys():
        raise ValueError(f"{TOKENS_FILE}: colors.light/dark keys must match")
    for mode, values in themes.items():
        for name, value in values.items():
            expected = LEGACY_COLOR_TYPES.get(name, str)
            if type(value) is not expected:
                raise ValueError(f"{TOKENS_FILE}: colors.{mode}.{name} must be {expected.__name__}")
    return themes


def load_tokens() -> tuple[set[str], dict[str, str]]:
    try:
        raw = json.loads(TOKENS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{TOKENS_FILE}: invalid JSON at {exc.lineno}:{exc.colno}") from exc
    data = _token_mapping(raw, "root")
    themes = _theme_colors(data)
    names = set(themes["light"])
    for section in TOKEN_GROUPS:
        names.update(_token_mapping(data.get(section, {}), section))
    value_to_name: dict[str, str] = {}
    for values in themes.values():
        for name, value in values.items():
            if isinstance(value, str):
                value_to_name.setdefault(value.strip().lower(), name)
    return names, value_to_name


def _color_finding(lit: str, value_to_name: dict[str, str]) -> tuple[str, str, str]:
    """颜色字面量 → (kind, 片段, 建议)。"""
    tok = value_to_name.get(lit.lower())
    hint = f"→ 用 token `{tok}`" if tok else "→ 无对应 token，需在 tokens.json 新增"
    return ("COLOR", lit, hint)


def _find_color_findings(line: str, value_to_name: dict[str, str]) -> list:
    """字面量颜色（#hex / rgb() / rgba()）。"""
    exempt = [m.span() for m in RE_ISSUE_REF.finditer(line)]
    findings = []
    for regex in (RE_HEX, RE_RGB):
        for m in regex.finditer(line):
            if any(lo <= m.start() < hi for lo, hi in exempt):
                continue
            findings.append(_color_finding(m.group(0), value_to_name))
    return findings


def _find_qss_class_findings(line: str) -> list:
    """兼容普通及 f-string QSS，只豁免明确的 Qt 内置类。"""
    findings = []
    for m in RE_QSS_CLASS.finditer(line):
        cls = m.group(1)
        if cls in QT_QSS_CLASSES:
            continue
        findings.append(("QSS-CLASS", cls, "→ 自定义类选择器在 Windows PySide6 不生效，改用 #objectName"))
    return findings


def _call_findings(node: ast.Call) -> list[tuple[str, str, str]]:
    name = _call_name(node)
    if name == "QFont":
        return [("QFONT", f"pointSize={size}", "→ 用 SIZE_* 常量") for size in _qfont_sizes(node)]
    if not RE_SIZE_SETTER.fullmatch(name):
        return []
    args = node.args + [kw.value for kw in node.keywords if kw.arg in {"w", "h", "width", "height"}]
    return [("SIZE-LIT", f"{name}({arg.value})", "→ 用 tokens 的 controls 规格")
            for arg in args if _is_integer(arg)]


def _is_token_source(node: ast.AST) -> bool:
    return (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
            and node.value.id == "_TOKENS_DATA" and isinstance(node.slice, ast.Constant)
            and node.slice.value in TOKEN_GROUPS)


def _is_token_mapping(node: ast.AST, mappings: set[str], getters: set[str]) -> bool:
    if ast.unparse(node) in mappings:
        return True
    if isinstance(node, ast.Call):
        return _call_name(node) in getters
    return _is_token_source(node)


class _SyntaxChecks(ast.NodeVisitor):
    """文件级检查；令牌别名在当前作用域内跟踪，重新赋值后失效。"""

    def __init__(self, names: set[str]) -> None:
        self.names = names
        self.mappings = set(TOKEN_MAPPINGS)
        self.getters = {"get_colors"}
        self.findings: dict[int, list[tuple[str, str, str]]] = {}

    def _record(self, node: ast.AST, findings: list) -> None:
        if findings:
            self.findings.setdefault(node.lineno, []).extend(findings)

    def visit_Call(self, node: ast.Call) -> None:
        self._record(node, _call_findings(node))
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if isinstance(node.slice, ast.Constant):
            name = node.slice.value
            if (isinstance(name, str) and name not in self.names
                    and _is_token_mapping(node.value, self.mappings, self.getters)):
                self._record(node, [("TOKEN-NAME", name, "→ 不在 tokens.json，疑似拼写错误")])
        self.generic_visit(node)

    def _bind(self, target: ast.AST, value: ast.AST) -> None:
        if not isinstance(target, (ast.Name, ast.Attribute)):
            return
        known = _is_token_mapping(value, self.mappings, self.getters)
        name = ast.unparse(target)
        self.mappings.discard(name)
        if known:
            self.mappings.add(name)

    def visit_Assign(self, node: ast.Assign) -> None:
        self.generic_visit(node)
        for target in node.targets:
            self._bind(target, node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.generic_visit(node)
        if node.value is not None:
            self._bind(node.target, node.value)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module != "src.ui.styles.theme":
            return
        for alias in node.names:
            if alias.name in TOKEN_MAPPINGS:
                self.mappings.add(alias.asname or alias.name)
            elif alias.name == "get_colors":
                self.getters.add(alias.asname or alias.name)

    def _visit_scope(self, node: ast.AST) -> None:
        saved, getters = self.mappings.copy(), self.getters.copy()
        arguments = getattr(node, "args", ast.arguments())
        for argument in ast.walk(arguments):
            if isinstance(argument, ast.arg):
                self.mappings.discard(argument.arg)
                self.getters.discard(argument.arg)
        self.generic_visit(node)
        self.mappings, self.getters = saved, getters

    visit_FunctionDef = _visit_scope
    visit_AsyncFunctionDef = _visit_scope
    visit_ClassDef = _visit_scope
    visit_Lambda = _visit_scope


def _python_findings(source: str, names: set[str]) -> dict | None:
    tree = _parse_source(source)
    if tree is None:
        return None
    checker = _SyntaxChecks(names)
    checker.visit(tree)
    return checker.findings


def _find_token_name_findings(line: str, names: set[str]) -> list:
    """只核验已知令牌映射的字面键，不按前缀猜测无关字典。"""
    findings = _python_findings(line, names) or {}
    return [finding for values in findings.values() for finding in values if finding[0] == "TOKEN-NAME"]


def _text_findings(line: str, value_to_name: dict[str, str], check_px: bool) -> list:
    findings = _find_color_findings(line, value_to_name)
    findings += _find_qss_class_findings(line)
    if check_px:
        for m in RE_PX.finditer(line):
            findings.append(("PX", m.group(0), "→ 用 SIZE_* 常量"))
    return findings


def check_line(line: str, names: set[str], value_to_name: dict[str, str], check_px: bool) -> list[tuple[str, str, str]]:
    """返回 [(kind, 片段, 建议), ...]；完整文件由 _scan_files 统一解析。"""
    if IGNORE_MARK in line:
        return []
    line = "\n".join(_visible_lines(line.splitlines()))
    findings = _text_findings(line, value_to_name, check_px)
    syntax = _python_findings(line, names) or {}
    findings += syntax.get(1, [])
    return findings


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="UI 设计令牌约束检查")
    ap.add_argument("paths", nargs="*", default=["src"], help="要检查的路径（默认 src）")
    ap.add_argument("--strict", action="store_true", help="有违规时返回退出码 1")
    ap.add_argument("--check-px", action="store_true", help="同时检查 font-size 的 Npx")
    ap.add_argument("--write-px-baseline", action="store_true",
                    help="把当前 PX 违规数写成基线（存量台账，只允许减少）")
    return ap.parse_args()


def _directory_files(path: Path) -> list[Path]:
    """在递归前剪枝，不进入排除目录。"""
    files: list[Path] = []
    for root, directories, names in os.walk(path):
        directories[:] = sorted(name for name in directories if name not in SKIP_DIRS)
        files.extend(Path(root) / name for name in sorted(names) if name.endswith(".py"))
    return files


def _collect_files(paths: list[str]) -> list[Path]:
    """规范路径去重；缺失的显式输入必须失败。"""
    files: dict[Path, None] = {}
    for p in paths:
        path = (ROOT / p).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Explicit scan path does not exist: {path}")
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        candidates = _directory_files(path) if path.is_dir() else [path]
        for candidate in candidates:
            files[candidate.resolve()] = None
    return list(files)


def _docstring_spans(lines: list[str], tokens: list) -> list:
    """只排除模块、类和函数首条语句中的文档字符串。"""
    try:
        tree = ast.parse("\n".join(lines))
    except SyntaxError:
        ignored = {tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT}
        first = next((tok for tok in tokens if tok.type not in ignored), None)
        return [(first.start, first.end)] if first and first.type == tokenize.STRING else []
    spans = []
    for scope in ast.walk(tree):
        if (isinstance(scope, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and ast.get_docstring(scope, clean=False) is not None):
            value = scope.body[0].value
            spans.append(tuple((row, len(lines[row - 1].encode("utf-8")[:col].decode("utf-8")))
                               for row, col in ((value.lineno, value.col_offset),
                                                (value.end_lineno, value.end_col_offset))))
    return spans


def _visible_lines(lines: list[str]) -> list[str]:
    """按字符范围遮盖注释与文档，保留同行代码及原始行号。"""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO("\n".join(lines)).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return lines.copy()
    spans = [(tok.start, tok.end) for tok in tokens if tok.type == tokenize.COMMENT]
    spans += _docstring_spans(lines, tokens)
    visible = lines.copy()
    for (start_row, start_col), (end_row, end_col) in spans:
        for row in range(start_row - 1, end_row):
            start = start_col if row == start_row - 1 else 0
            end = end_col if row == end_row - 1 else len(visible[row])
            visible[row] = visible[row][:start] + " " * (end - start) + visible[row][end:]
    return visible


def mask_doc_lines(lines: list[str]) -> list[bool]:
    """兼容行级调用者：仅标记移除注释/文档后没有代码的非空行。"""
    return [bool(original.strip()) and not visible.strip()
            for original, visible in zip(lines, _visible_lines(lines), strict=True)]


def _file_findings(file: Path, names: set[str], value_to_name: dict[str, str],
                   check_px: bool) -> list[tuple[int, str, str, str]]:
    """返回可复用的结构化诊断；单个文件读取失败不阻止其余文件。"""
    try:
        source = file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return [(0, "SCAN-ERROR", str(exc), "→ 文件不可检查，扫描失败")]
    lines = source.splitlines()
    syntax = _python_findings(source, names)
    result = []
    for lineno, line in enumerate(_visible_lines(lines), 1):
        if IGNORE_MARK in lines[lineno - 1]:
            continue
        findings = _text_findings(line, value_to_name, check_px)
        row_syntax = (_python_findings(line, names) or {}) if syntax is None else syntax
        findings += row_syntax.get(1 if syntax is None else lineno, [])
        result.extend((lineno, *finding) for finding in findings)
    return result


def _scan_files(files: list[Path], names: set[str], value_to_name: dict[str, str],
                check_px: bool) -> tuple[int, dict[str, int], dict[str, int], dict[str, dict[str, int]]]:
    """逐文件逐行检查并打印违规明细。

    返回 `(总数, 按类型, 按文件, 按类型×文件)` —— 最后一个给**存量基线**用：
    基线要按"**哪个文件、哪一类、几处**"记账，只记总数会放过"这里少一处、那里多一处"
    （2026-10-19 审查：门禁的边界问题）。
    """
    total = 0
    by_kind: dict[str, int] = {}
    per_file: dict[str, int] = {}
    per_kind_file: dict[str, dict[str, int]] = {}

    for f in files:
        rel = f.relative_to(ROOT).as_posix()
        if rel in SKIP_FILES:
            continue
        for lineno, kind, frag, hint in _file_findings(f, names, value_to_name, check_px):
            total += 1
            by_kind[kind] = by_kind.get(kind, 0) + 1
            per_file[rel] = per_file.get(rel, 0) + 1
            bucket = per_kind_file.setdefault(kind, {})
            bucket[rel] = bucket.get(rel, 0) + 1
            print(f"{rel}:{lineno}: [{kind}] {frag} {hint}")
    return total, by_kind, per_file, per_kind_file


def _print_summary(file_count: int, total: int, by_kind: dict[str, int],
                   per_file: dict[str, int]) -> None:
    """打印汇总区。"""
    print("\n—— 汇总 ——")
    print("检查文件:", file_count, "| 违规:", total)
    for kind, n in sorted(by_kind.items(), key=lambda kv: -kv[1]):
        print(f"  {kind:<11} {n}")
    if per_file:
        print("  Top 文件:")
        for name, n in sorted(per_file.items(), key=lambda kv: -kv[1])[:8]:
            print(f"    {n:>3}  {name}")


def _force_utf8_stdout() -> None:
    """让本脚本的输出不依赖控制台编码。

    Windows（含 GitHub Actions 的 windows runner）控制台默认 cp1252，
    直接 print 中文会 `UnicodeEncodeError` 并让整个检查以非零码退出
    （dev-logs/2026-10-16-功能可用性排查.md 里 CI 十连败的根因）。
    只改本进程的 stdout/stderr，不动环境变量。
    """
    for stream in (sys.stdout, sys.stderr):
        # 少数流没有 reconfigure（AttributeError）或不允许重配置（OSError）：
        # 此时保持原样即可 —— 显式忽略（Q-I2）
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _baseline_path() -> Path:
    return Path(__file__).resolve().parent / "ui_tokens_baseline.json"


def _load_px_baseline() -> dict:
    """已登记的存量台账（`px` / `size_lit`，**只允许减少**）。读不出来 → 空 dict（不豁免）。"""
    try:
        data = json.loads(_baseline_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _baseline_key(path: str) -> str:
    if not isinstance(path, str):
        raise ValueError("Baseline paths must be strings")
    relative = PureWindowsPath(path)
    if relative.anchor or ".." in relative.parts or not relative.parts:
        raise ValueError(f"Baseline path must be repository-relative: {path!r}")
    return relative.as_posix()


def _normalized_counts(counts: dict) -> dict[str, int]:
    if not isinstance(counts, dict):
        raise ValueError("Baseline counts must be an object")
    normalized: dict[str, int] = {}
    for path, count in counts.items():
        if type(count) is not int or count < 0:
            raise ValueError(f"Invalid baseline count: {path!r}={count!r}")
        key = _baseline_key(path)
        normalized[key] = min(normalized.get(key, count), count)
    return normalized


def _write_px_baseline(counts: dict) -> None:
    if not isinstance(counts, dict) or set(counts) != {"px", "size_lit"}:
        raise ValueError("Baseline requires exactly px and size_lit counts")
    data = {kind: _normalized_counts(values) for kind, values in counts.items()}
    payload = json.dumps({"_note": "UI 令牌门禁的存量台账：只防新增，改完重写。", **data},
                         ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path = _baseline_path()
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _require_full_src_scan(files: list[Path]) -> None:
    if set(files) != set(_collect_files(["src"])):
        raise SystemExit("重建基线必须完整且仅扫描 src；局部扫描不能覆盖全量基线。")


def main() -> None:
    _force_utf8_stdout()
    args = _parse_args()
    names, value_to_name = load_tokens()

    files = _collect_files(args.paths)
    if args.write_px_baseline:
        args.check_px = True          # ⚠ 写基线必须真的扫 PX，否则会记成 0
        _require_full_src_scan(files)

    total, by_kind, per_file, per_kind_file = _scan_files(files, names, value_to_name, args.check_px)
    _print_summary(len(files), total, by_kind, per_file)
    if by_kind.get("SCAN-ERROR"):
        raise SystemExit(1)

    if args.write_px_baseline:
        counts = {"px": per_kind_file.get("PX", {}),
                  "size_lit": per_kind_file.get("SIZE-LIT", {})}
        _write_px_baseline(counts)
        print(f"已写入存量基线（按文件）：px {sum(counts['px'].values())} 处 / "
              f"size_lit {sum(counts['size_lit'].values())} 处")
        return

    # 存量走基线（审查 §6.2：现存债务逐项登记、只允许减少）；
    # 其余违规（硬编码颜色 / 类名选择器）必须为 0 —— `--strict` 照样拦。
    baseline = _load_px_baseline()
    if args.strict and not baseline:
        # ⚠ 基线缺失 / 读不出来**必须失败**：否则存量全部"无基线可比"，门禁形同虚设
        # （2026-10-19 审查：基线文件缺失时不严格失败）。
        print("\n✗ 找不到存量基线（`scripts/ui_tokens_baseline.json`）—— 门禁无法判定存量，"
              "按失败处理。确实要重建用 --write-px-baseline")
        raise SystemExit(1)
    over = _over_baseline(per_kind_file, baseline)
    if args.strict and over:
        print("\n✗ 存量超标（只允许减少）：\n  " + "\n  ".join(over[:20])
              + "\n（确实要改基线用 --write-px-baseline）")
        raise SystemExit(1)
    if args.strict and (total - by_kind.get("PX", 0) - by_kind.get("SIZE-LIT", 0)):
        raise SystemExit(1)


def _over_baseline(per_kind_file: dict[str, dict[str, int]], baseline: dict) -> list[str]:
    """按**文件指纹**比存量：同一文件同一类目多了就算超标。

    只比总数会放过"这里少一处、那里多一处"（审查点名的门禁边界问题）。
    """
    over: list[str] = []
    for kind, bucket in (("px", "PX"), ("size_lit", "SIZE-LIT")):
        base = baseline.get(kind)
        if not isinstance(base, dict):      # 老格式（纯数字）→ 当作没有可比基线
            continue
        base = _normalized_counts(base)
        for path, count in (per_kind_file.get(bucket) or {}).items():
            limit = base.get(_baseline_key(path), 0)
            if count > limit:
                over.append(f"{kind} {path}: {count} > 基线 {limit}")
    return over


if __name__ == "__main__":
    main()
