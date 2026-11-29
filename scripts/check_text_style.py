"""界面文案风格门禁：机械可判定的子集，判断类交给 ux-writer。

扫描 `src/i18n/zh-CN.d/*.json`（656 条用户可见文案），规则来自界面文案规范：

- 指示词/旁白：点击、点这里、此处、下方、右侧
- 按钮写成句子：到这里、即可、就会、不要就
- 符号当词：✓ ✗ → ⏳ ✅ ❌
- 自夸：强大、一键、极致、完美、无缝
- 漏底：Mock、演示数据、后端还没、已更新为
- 公文腔：尚未、暂未、未能、请稍后重试
- tooltip 过长：key 含 tooltip 且超过 30 字

用法：
    python scripts/check_text_style.py            # 只报告
    python scripts/check_text_style.py --strict   # 基线外新增/基线过期退出 1
    python scripts/check_text_style.py --write-baseline
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG_DIR = ROOT / "src" / "i18n" / "zh-CN.d"
BASELINE = ROOT / "scripts" / "text_style_baseline.json"

RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("DEICTIC", re.compile(r"点击|点这里|点此|此处|下方|右侧"), "指示词指路：控件自己就是位置"),
    ("BUTTON-SENTENCE", re.compile(r"到这里|即可|就能|就会|不要就"), "把按钮写成了句子"),
    ("SYMBOL-WORD", re.compile(r"[✓✗→⏳✅❌]"), "符号当词/图标用"),
    ("SELF-PRAISE", re.compile(r"强大|一键|极致|完美|无缝|轻松搞定|轻松掌控"), "自夸式表述"),
    ("LEAK", re.compile(r"Mock|mock|演示数据|后端还没|已更新为|TODO|FIXME"), "开发过程/实现细节漏进界面"),
    ("OFFICIALESE", re.compile(r"尚未|暂未|未能|请稍后重试"), "公文腔"),
]

TOOLTIP_MAX = 30


def iter_texts(root: Path = CATALOG_DIR) -> list[tuple[str, str]]:
    """读取分片目录，返回 (key, value)；同一 key 只保留第一次。"""
    seen: dict[str, str] = {}
    for path in sorted(root.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"{path.name} 不是 JSON 对象")
        for key, value in payload.items():
            if isinstance(value, str) and key not in seen:
                seen[key] = value
    return sorted(seen.items())


def scan_text(key: str, value: str) -> list[tuple[str, str]]:
    """单条文案的机械问题；返回 [(rule, message)]。"""
    hits: list[tuple[str, str]] = []
    for rule, pattern, message in RULES:
        if pattern.search(value):
            hits.append((rule, message))
    if "tooltip" in key.lower() and len(value) > TOOLTIP_MAX:
        hits.append(("TOOLTIP-LONG", f"超过 {TOOLTIP_MAX} 字（{len(value)}）"))
    return hits


def scan_catalogs(root: Path = CATALOG_DIR) -> tuple[list[str], list[str], list[str]]:
    """返回 (问题, 重复文案提示, 统计)。问题格式：`RULE|key|value`。"""
    problems: list[str] = []
    values: dict[str, list[str]] = defaultdict(list)
    for key, value in iter_texts(root):
        for rule, _message in scan_text(key, value):
            problems.append(f"{rule}|{key}|{value}")
        if len(value) >= 8:
            values[value].append(key)
    duplicates = [f"{value}|{'、'.join(keys)}" for value, keys in sorted(values.items())
                  if len(keys) > 1]
    return problems, duplicates, []


def load_baseline() -> set[str]:
    if not BASELINE.exists():
        return set()
    payload = json.loads(BASELINE.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("文案基线 version 必须为 1")
    items = payload.get("items")
    if not isinstance(items, list) or any(not isinstance(item, str) for item in items):
        raise ValueError("文案基线 items 必须是字符串列表")
    return set(items)


def write_baseline(items: list[str]) -> None:
    BASELINE.write_text(
        json.dumps({"version": 1, "items": sorted(items)}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")


def _print_counts(problems: list[str], baseline: set[str]) -> None:
    by_rule: dict[str, int] = defaultdict(int)
    for item in problems:
        by_rule[item.split("|", 1)[0]] += 1
    print(f"扫描文案 {len(iter_texts())} 条；问题 {len(problems)} 条；基线 {len(baseline)} 条")
    for rule in sorted(by_rule):
        print(f"   {rule:<16} {by_rule[rule]:>3}")


def _print_new(new: list[str]) -> None:
    if not new:
        return
    print(f"   新增 {len(new)} 条：")
    for item in new[:30]:
        rule, key, value = item.split("|", 2)
        print(f"      [{rule}] {key} = {value[:60]}")
    if len(new) > 30:
        print(f"      ……另有 {len(new) - 30} 条")


def _print_stale(stale: list[str]) -> None:
    if not stale:
        return
    print(f"   基线过期 {len(stale)} 条（已修好，请从基线删除）：")
    for item in stale[:10]:
        print(f"      {item[:100]}")


def _print_duplicates(duplicates: list[str]) -> None:
    if not duplicates:
        return
    print(f"   重复文案提示 {len(duplicates)} 组（仅报告，不计违规）：")
    for item in duplicates[:10]:
        print(f"      {item[:100]}")


def render(problems: list[str], duplicates: list[str], baseline: set[str]) -> tuple[int, int]:
    new = [item for item in problems if item not in baseline]
    stale = sorted(baseline - set(problems))
    print("—— 文案风格 ——")
    _print_counts(problems, baseline)
    _print_new(new)
    _print_stale(stale)
    _print_duplicates(duplicates)
    return len(new), len(stale)


def _run(args: argparse.Namespace) -> int:
    problems, duplicates, _stats = scan_catalogs()
    if args.write_baseline:
        write_baseline(problems)
        print(f"已写入 {BASELINE.name}：{len(problems)} 条")
        return 0
    try:
        baseline = load_baseline()
    except (OSError, ValueError) as exc:
        print(f"基线读取失败（不是通过）：{exc}")
        return 2 if args.strict else 0
    new, stale = render(problems, duplicates, baseline)
    if not BASELINE.exists():
        print("   基线文件缺失（首次请跑 --write-baseline）")
        return 1 if args.strict else 0
    ok = not (new or stale)
    print(f"   结果：{'通过' if ok else f'新增 {new} 条、过期 {stale} 条'}")
    return 0 if ok or not args.strict else 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="新增或基线过期时退出 1")
    parser.add_argument("--write-baseline", action="store_true", help="按当前状态重写基线")
    return _run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
