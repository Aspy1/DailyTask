#!/usr/bin/env python
"""文档引用一致性门禁：AGENTS.md 里点名的文件必须真实存在。

**为什么需要它**：2026-11-25 审计发现 `AGENTS.md` 仍要求读 `MD-files/AllTheFiles.md`，
而该文件已被删除——文档指向不存在的路径时，Agent 会浪费步数、并可能据此编造内容。
同类问题还有"必读清单里的测试/脚本被改名或移走"。

检查范围（路径/规则只查 AGENTS.md，命令同时查 MD-files/GOVERNANCE.md）：

    PATH    反引号里的文件路径必须存在；`*` 通配至少命中一个文件
    RULE    `R-00x` 必须在 §7 有定义（防止引用编号漂移）
    COMMAND 反引号及 bash 等代码块中的脚本存在，选项由 argparse 静态声明

跳过：`data/`、`.venv/`、`~` 开头、绝对路径、含空格/命令符号的代码片段。

用法：
    .venv\\Scripts\\python.exe scripts/check_docs_refs.py            # 只报告
    .venv\\Scripts\\python.exe scripts/check_docs_refs.py --strict   # 有缺失退出 1（CI）
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import re
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "AGENTS.md"
GOVERNANCE = ROOT / "MD-files" / "GOVERNANCE.md"

CODE_SPAN = re.compile(r"`([^`\n]+)`")
FILE_LIKE = re.compile(r"^[\w./\\-]+\.(py|md|json|toml|txt|ini|cfg|yml|yaml)$")
RULE_DEF = re.compile(r"^\s*-\s*\*\*(R-\d{3})", re.M)
RULE_REF = re.compile(r"\bR-(\d{3})\b")
FENCED_COMMANDS = re.compile(r"```(?:bash|sh|powershell|cmd)?\n(.*?)```", re.S)
PYTHON_EXE = re.compile(r"(?:^|/)python(?:3(?:\.\d+)?)?(?:\.exe)?$")

# 这些前缀指向运行期数据/虚拟环境，仓库里不一定有，不参与检查
SKIP_PREFIXES = ("data/", ".venv/", "~", "C:", "/", "http")
# 重名搜索时跳过的目录（体积大或与源码无关）
SEARCH_EXCLUDE = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"}


def find_by_basename(name: str) -> bool:
    """裸文件名（如 `ci_local.py`）在仓库任意位置存在即可。"""
    for path in ROOT.rglob(name):
        if SEARCH_EXCLUDE & set(path.parts):
            continue
        return True
    return False


def normalize(span: str) -> str | None:
    """把代码片段规范成仓库相对路径；不像文件路径就返回 None。"""
    text = span.strip()
    bad_chars = (" ", "<", ">", "|", "$", "=", "'", '"')
    if not text or text.startswith(".") or any(ch in text for ch in bad_chars):
        return None
    if text.startswith(SKIP_PREFIXES):
        return None
    text = text.replace("\\", "/").lstrip("./")
    # 去掉行号/锚点后缀，如 src/app.py:139 或 ERRORS.md#006
    text = re.split(r"[:#]", text, maxsplit=1)[0]
    return text if FILE_LIKE.match(text) else None


def check_one(rel: str) -> str | None:
    """返回缺失说明；存在则返回 None。"""
    if "*" in rel:
        return None if list(ROOT.glob(rel)) else f"{rel}（通配无匹配）"
    if "/" not in rel:
        return None if find_by_basename(rel) else f"{rel}（仓库内无同名文件）"
    return None if (ROOT / rel).exists() else rel


def check_paths(text: str) -> list[str]:
    missing: list[str] = []
    seen: set[str] = set()
    for span in CODE_SPAN.findall(text):
        rel = normalize(span)
        if not rel or rel in seen:
            continue
        seen.add(rel)
        problem = check_one(rel)
        if problem:
            missing.append(problem)
    return missing


def check_rules(text: str) -> list[str]:
    defined = set(RULE_DEF.findall(text))
    referenced = {"R-" + n for n in RULE_REF.findall(text)}
    return sorted(f"R-{n}（无定义）" for n in (referenced - defined))


def parse_command(span: str) -> tuple[str, list[str]] | None:
    """只解析 Python 脚本命令；绝不执行文档里的任意命令。"""
    try:
        tokens = shlex.split(span.replace("\\", "/"), comments=True)
    except ValueError:
        return None
    if not tokens:
        return None
    interpreter = bool(PYTHON_EXE.search(tokens[0]))
    if interpreter:
        tokens = tokens[1:]
    elif len(tokens) == 1:
        return None
    if not tokens or not tokens[0].endswith(".py"):
        return None
    return tokens[0], tokens[1:]


def help_disabled(node: ast.Call) -> bool:
    return any(k.arg == "add_help" and isinstance(k.value, ast.Constant) and k.value.value is False
               for k in node.keywords)


def option_strings(args: list[ast.expr]) -> set[str]:
    return {arg.value for arg in args
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith("-")}


def declared_options(path: Path) -> set[str]:
    """静态读取 argparse 的帮助参数声明，不导入/启动被检查脚本。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    options: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = dotted_parser_name(node.func)
        if name == "ArgumentParser" and not help_disabled(node):
            options.update({"-h", "--help"})
        if isinstance(node.func, ast.Attribute) and name == "add_argument":
            options.update(option_strings(node.args))
    return options


def dotted_parser_name(node: ast.AST) -> str:
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def command_problem(script: str, args: list[str]) -> list[str]:
    target = (ROOT / script).resolve()
    if "/" not in script and not target.is_file():
        target = (ROOT / "scripts" / script).resolve()
    if not target.is_relative_to(ROOT) or not target.is_file():
        return [f"{script}：脚本不存在或越界"]
    try:
        options = declared_options(target)
    except (OSError, UnicodeError, SyntaxError) as exc:
        return [f"{script}：无法校验帮助参数（{exc}）"]
    option_args = args[:args.index("--")] if "--" in args else args
    flags = {arg.split("=", 1)[0] for arg in option_args if arg.startswith("-")}
    return [f"{script}：未声明帮助参数 {flag}" for flag in sorted(flags - options)]


def check_commands(text: str) -> list[str]:
    text = re.sub(r"\\\r?\n\s*", " ", text)
    spans = CODE_SPAN.findall(text)
    spans += [line.strip() for block in FENCED_COMMANDS.findall(text) for line in block.splitlines()]
    problems = []
    seen = set()
    for span in spans:
        command = parse_command(span)
        if command is None:
            continue
        script, args = command
        key = (script, tuple(args))
        if key not in seen:
            problems.extend(command_problem(script, args))
            seen.add(key)
    return problems


def report(paths: list[str], rules: list[str], commands: list[str] | None = None) -> int:
    print("── 文档引用一致性 ──")
    print(f"   PATH  缺失 {len(paths)} 处" + ("" if not paths else "："))
    for item in paths:
        print(f"          {item}")
    print(f"   RULE  未定义引用 {len(rules)} 处" + ("" if not rules else "："))
    for item in rules:
        print(f"          {item}")
    commands = commands or []
    print(f"   COMMAND 静态路径/帮助参数错误 {len(commands)} 处（不执行命令）")
    for item in commands:
        print(f"          {item}")
    bad = len(paths) + len(rules) + len(commands)
    print(f"   结果：{'通过' if bad == 0 else f'{bad} 处不一致'}")
    return bad


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="有缺失时退出 1（CI）")
    args = ap.parse_args(argv)

    if not AGENTS.exists():
        print("AGENTS.md 不存在")
        return 1 if args.strict else 0

    text = AGENTS.read_text(encoding="utf-8")
    commands = [f"AGENTS.md：{problem}" for problem in check_commands(text)]
    if GOVERNANCE.is_file():
        governance_text = GOVERNANCE.read_text(encoding="utf-8")
        commands.extend(f"MD-files/GOVERNANCE.md：{problem}"
                        for problem in check_commands(governance_text))
    else:
        commands.append("MD-files/GOVERNANCE.md：文档不存在")
    bad = report(check_paths(text), check_rules(text), commands)
    return 1 if (args.strict and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
