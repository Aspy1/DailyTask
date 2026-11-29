#!/usr/bin/env python
"""变更行覆盖：这次改动新增/修改的可执行行，必须被测试覆盖到。

**为什么需要它**：全局覆盖率地板（50%）挡不住"新写的代码一行没测"——
老代码的覆盖率把总数撑住了。diff coverage 只看本次改动，是行业里比"追求 100%"
更有效的做法。

数据来源：
    pytest --cov=... --cov-report=json:coverage.json
    git diff（已跟踪的改动）+ git ls-files --others（新增文件）

用法：
    .venv\\Scripts\\python.exe scripts/check_diff_coverage.py            # 只报告
    .venv\\Scripts\\python.exe scripts/check_diff_coverage.py --strict   # 低于阈值退出 1
    .venv\\Scripts\\python.exe scripts/check_diff_coverage.py --base origin/master --min 80
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUNK = re.compile(r"^\+\+\+ b/(.+)$")
RANGE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
CHECK_PREFIXES = ("src/", "scripts/")
# 本机调度/看板工具，不是产品代码：与 quality 的 radon 排除保持一致
EXCLUDE_PREFIXES = ("scripts/agent_scheduler/",)


def _relevant(path: str) -> bool:
    return path.endswith(".py") and not path.startswith(EXCLUDE_PREFIXES)


def git(args: list[str]) -> str:
    try:
        proc = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,  # noqa: S603, S607 —— 子命令写死
                              encoding="utf-8", errors="replace", check=False)
    except OSError:
        return ""
    return proc.stdout


def changed_lines(base: str) -> dict[str, set[int]]:
    """解析 diff 的新增行号；未跟踪的 .py 视为整份新增。"""
    result: dict[str, set[int]] = {}
    path = ""
    for line in git(["diff", "--unified=0", base]).splitlines():
        match = HUNK.match(line)
        if match:
            path = match.group(1)
            continue
        range_match = RANGE.match(line)
        if range_match and _relevant(path):
            start = int(range_match.group(1))
            count = int(range_match.group(2) or "1")
            if count:
                result.setdefault(path, set()).update(range(start, start + count))
    for line in git(["ls-files", "--others", "--exclude-standard"]).splitlines():
        path = line.strip()
        if not _relevant(path):
            continue
        full = ROOT / path
        if full.exists():
            result.setdefault(path, set()).update(range(1, len(full.read_text(
                encoding="utf-8", errors="replace").splitlines()) + 1))
    return result


def coverage_map(path: Path) -> dict[str, dict[str, list[int]]]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    files = data.get("files", {})
    return {key.replace("\\", "/"): value for key, value in files.items()}


def evaluate(changed: dict[str, set[int]], coverage: dict[str, dict[str, list[int]]],
             minimum: float) -> tuple[list[str], list[str]]:
    """返回 (达标明细, 不达标明细)。"""
    ok: list[str] = []
    bad: list[str] = []
    for path, lines in sorted(changed.items()):
        if not path.startswith(CHECK_PREFIXES):
            continue
        entry = coverage.get(path)
        if entry is None:
            bad.append(f"{path}：本次改动 {len(lines)} 行，coverage.json 里没有该文件（0%）")
            continue
        executed = set(entry.get("executed_lines", []))
        missing = set(entry.get("missing_lines", []))
        executable = lines & (executed | missing)
        if not executable:
            continue
        hit = len(executable & executed)
        ratio = hit / len(executable) * 100
        detail = f"{path}：{hit}/{len(executable)} = {ratio:.0f}%"
        (ok if ratio >= minimum else bad).append(detail)
    return ok, bad


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="HEAD", help="对比基线（默认 HEAD，即工作区改动）")
    ap.add_argument("--coverage", default="coverage.json", help="coverage json 路径")
    ap.add_argument("--min", type=float, default=80.0, help="变更行覆盖下限（百分比）")
    ap.add_argument("--strict", action="store_true", help="低于下限时退出 1")
    args = ap.parse_args(argv)

    changed = changed_lines(args.base)
    coverage = coverage_map(ROOT / args.coverage)
    ok, bad = evaluate(changed, coverage, args.min)

    print("── 变更行覆盖 ──")
    if not changed:
        print("   没有检测到改动（或不在 git 仓库），跳过")
        return 0
    if not ok and not bad:
        print("   本次改动没有可执行行（只有注释/空行），跳过")
        return 0
    print(f"   下限 {args.min:.0f}% · 达标 {len(ok)} 个文件 · 不达标 {len(bad)} 个")
    for item in ok:
        print(f"   {item}")
    for item in bad:
        print(f"   [不达标] {item}")
    print(f"   结果：{'通过' if not bad else '不达标'}")
    return 1 if (args.strict and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
