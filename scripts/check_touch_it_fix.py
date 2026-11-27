#!/usr/bin/env python
"""改了含存量违规的文件，就要顺手把该文件的违规清掉（touch-it-fix-it）。

**为什么需要它**：测试卫生用棘轮记账，只挡"新增"。结果是老文件里的
`except: pass`、`sleep`、无断言测试会一直躺着——只要没人动那个文件。
本脚本把"遇到再修复"变成硬约束：

    本次改动涉及的测试文件，如果它在 `test_hygiene_baseline.json` 里还有存量条目，
    就必须先把该文件的条目清零，否则不通过。

用法：
    .venv\\Scripts\\python.exe scripts/check_touch_it_fix.py            # 只报告
    .venv\\Scripts\\python.exe scripts/check_touch_it_fix.py --strict   # 有未清理文件退出 1
    .venv\\Scripts\\python.exe scripts/check_touch_it_fix.py --base origin/master
"""

from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = Path(__file__).resolve().parent / "test_hygiene_baseline.json"


def git_changed_files(base: str) -> set[str]:
    """已跟踪的改动 + 未跟踪的新文件；取不到 git 时返回空集。"""
    changed: set[str] = set()
    try:
        diff = subprocess.run(["git", "diff", "--name-only", base], cwd=ROOT,  # noqa: S603, S607
                              capture_output=True, text=True, encoding="utf-8", check=False)
        untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=ROOT,  # noqa: S607
                                   capture_output=True, text=True, encoding="utf-8", check=False)
    except OSError:
        return set()
    for output in (diff.stdout, untracked.stdout):
        changed.update(line.strip().replace("\\", "/") for line in output.splitlines() if line.strip())
    return changed


def baseline_files() -> Counter[str]:
    if not BASELINE.exists():
        return Counter()
    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    files: Counter[str] = Counter()
    for entries in data.values():
        for entry in entries:
            files[entry.split("::", 1)[0]] += 1
    return files


def report(baseline: Counter[str], changed: set[str]) -> list[tuple[str, int]]:
    offenders = sorted((path, count) for path, count in baseline.items() if path in changed)
    print("── 碰了就修 ──")
    print(f"   改动文件 {len(changed)} 个；其中带存量测试卫生违规的 {len(offenders)} 个")
    for path, count in offenders:
        print(f"   {path}：{count} 条存量（except: pass / sleep / 无断言 / 联网）")
    if offenders:
        print("   处理方式：先把这些文件的存量清掉（删掉对应条目后重跑 --write-baseline），再提交")
    return offenders


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="HEAD", help="对比基线（默认 HEAD，即工作区改动）")
    ap.add_argument("--strict", action="store_true", help="存在未清理文件时退出 1")
    args = ap.parse_args(argv)

    baseline = baseline_files()
    if not baseline:
        print("── 碰了就修 ──")
        print("   基线为空，无需检查")
        return 0

    changed = git_changed_files(args.base)
    if not changed:
        print("── 碰了就修 ──")
        print("   没有检测到改动（或不在 git 仓库），跳过")
        return 0

    offenders = report(baseline, changed)
    print(f"   结果：{'通过' if not offenders else '未清理'}")
    return 1 if (args.strict and offenders) else 0


if __name__ == "__main__":
    sys.exit(main())
