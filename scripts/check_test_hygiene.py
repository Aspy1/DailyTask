#!/usr/bin/env python
"""测试卫生门禁：测试必须能失败、不能联网、不能靠 sleep 蒙混。

**为什么需要它**：覆盖率只证明"代码被执行过"，不证明"断言过"。本脚本用 AST 抓四类
会让测试变成摆设的写法：

    NO-ASSERT   测试函数里没有 assert / pytest.raises / pytest.warns / pytest.fail
    SLEEP       测试函数里 `time.sleep(...)` 或 `asyncio.sleep(...)`（应 mock 或用事件同步）
    NETWORK     测试里出现 requests / httpx / urllib.request / socket（测试必须离线）
    BARE-EXCEPT `except:` 或 `except Exception: pass`（吞掉失败，测试会假绿）

存量用 `scripts/test_hygiene_baseline.json` 记账：**只许减不许加**。
修好一条就从基线里删掉（`--write-baseline` 会按当前状态重写）。

用法：
    .venv\\Scripts\\python.exe scripts/check_test_hygiene.py            # 只报告
    .venv\\Scripts\\python.exe scripts/check_test_hygiene.py --strict   # 有新违规退出 1
    .venv\\Scripts\\python.exe scripts/check_test_hygiene.py --write-baseline
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
BASELINE = Path(__file__).resolve().parent / "test_hygiene_baseline.json"

NET_PREFIXES = ("requests", "httpx", "urllib.request", "urllib3", "socket", "aiohttp")
CATEGORIES = ("no_assert", "sleep", "network", "bare_except")


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def dotted(node: ast.AST) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def has_assertion(node: ast.AST) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Assert):
            return True
        if isinstance(sub, ast.Call):
            name = dotted(sub.func)
            if name.startswith(("pytest.raises", "pytest.warns", "pytest.fail", "self.assert")):
                return True
    return False


def scan_function(node: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, bool]:
    found = {"no_assert": not has_assertion(node), "sleep": False, "network": False,
             "bare_except": False}
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            name = dotted(sub.func)
            if name.endswith(("time.sleep", "asyncio.sleep")):
                found["sleep"] = True
            if name.startswith(NET_PREFIXES):
                found["network"] = True
        if isinstance(sub, ast.ExceptHandler):
            is_bare = sub.type is None
            only_pass = len(sub.body) == 1 and isinstance(sub.body[0], ast.Pass)
            if is_bare or only_pass:
                found["bare_except"] = True
    return found


def scan_file(path: Path, hits: dict[str, list[str]]) -> None:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.name.startswith("test"):
            continue
        for key, bad in scan_function(node).items():
            if bad:
                hits[key].append(f"{rel(path)}::{node.name}")


def collect() -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {key: [] for key in CATEGORIES}
    for path in sorted(TESTS.rglob("test_*.py")):
        scan_file(path, hits)
    return hits


def load_baseline() -> dict[str, list[str]]:
    if not BASELINE.exists():
        return {}
    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    return {k: list(v) for k, v in data.items() if isinstance(v, list)}


def write_baseline(hits: dict[str, list[str]]) -> None:
    BASELINE.write_text(json.dumps(hits, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    print(f"已写入 {BASELINE.name}：{sum(len(v) for v in hits.values())} 条")


def report(hits: dict[str, list[str]], baseline: dict[str, list[str]]) -> int:
    """打印四类对比，返回新增条目数。"""
    new_total = 0
    for key in CATEGORIES:
        current = sorted(hits.get(key, []))
        old = set(baseline.get(key, []))
        new = [item for item in current if item not in old]
        fixed = sorted(old - set(current))
        new_total += len(new)
        print(f"   {key:<11} 存量 {len(old):>3} · 当前 {len(current):>3} · 新增 {len(new):>2}"
              + (f" · 已修 {len(fixed)}" if fixed else ""))
        for item in new[:15]:
            print(f"          {item}")
        if len(new) > 15:
            print(f"          ……另有 {len(new) - 15} 条")
    return new_total


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="出现基线外的新违规时退出 1（CI）")
    ap.add_argument("--write-baseline", action="store_true", help="按当前状态重写基线")
    args = ap.parse_args(argv)

    hits = collect()
    if args.write_baseline:
        write_baseline(hits)
        return 0

    print("── 测试卫生 ──")
    new_total = report(hits, load_baseline())
    if not BASELINE.exists():
        print("   基线文件缺失（首次请跑 --write-baseline）")
        return 1 if args.strict else 0
    print(f"   结果：{'通过' if new_total == 0 else f'新增 {new_total} 条违规'}")
    return 1 if (args.strict and new_total) else 0


if __name__ == "__main__":
    sys.exit(main())
