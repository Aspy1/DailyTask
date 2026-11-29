#!/usr/bin/env python
"""从令牌单一真值生成 DESIGN_TOKENS.md 的令牌表。

单一真值：design/tokens.json
产出：design/DESIGN_TOKENS.md 中 `<!-- TOKENS:xxx:BEGIN/END -->` 之间内容

用法：
    .venv\\Scripts\\python.exe scripts/gen_design_tokens.py
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKENS_FILE = ROOT / "design/tokens.json"
DOC_FILE = ROOT / "design/DESIGN_TOKENS.md"

# 颜色令牌的输出顺序（按用途域，见 CODE_STANDARDS Q-H3）
DOMAIN_ORDER = [
    "bg_", "fg_", "border", "divider", "accent",
    "nav_", "sidebar_", "chat_", "status_bar_",
    "card_", "input_", "btn_", "badge_", "table_", "section_",
    "red", "green", "yellow", "orange",
]

SIZE_ORDER = [
    "SIZE_TINY", "SIZE_CAPTION", "SIZE_BODY_S", "SIZE_BODY", "SIZE_BODY_M",
    "SIZE_BODY_L", "SIZE_ICON", "SIZE_SUBTITLE", "SIZE_TITLE", "SIZE_HEADING", "SIZE_FAB",
]

# 间距刻度（4px 网格；命名对齐 radius_sm/md/lg/pill）
SPACING_ORDER = [
    "spacing_none", "spacing_xs", "spacing_sm", "spacing_md", "spacing_lg",
    "spacing_xl", "spacing_xxl", "spacing_xxxl",
]


def _domain_rank(name: str) -> int:
    for i, prefix in enumerate(DOMAIN_ORDER):
        if name.startswith(prefix):
            return i
    return len(DOMAIN_ORDER)


def _color_table(data: dict) -> str:
    light = data["colors"]["light"]
    dark = data["colors"]["dark"]
    notes = data.get("color_notes", {})
    names = sorted(light, key=lambda n: (_domain_rank(n), n))
    lines = ["| Token | 浅色 | 暗色 | 用途 |", "|---|---|---|---|"]
    for name in names:
        lines.append(f"| `{name}` | `{light[name]}` | `{dark.get(name, '—')}` | {notes.get(name, '')} |")
    return "\n".join(lines)


def _ordered_names(values: dict, order: list[str], section: str) -> list[str]:
    missing = set(order).difference(values)
    if missing:
        raise SystemExit(f"{section}: missing required tokens: {', '.join(sorted(missing))}")
    return order + sorted(set(values).difference(order))


def _size_table(data: dict) -> str:
    sizes = data["sizes"]
    notes = data.get("size_notes", {})
    lines = ["| Token | px | 用途 | 字重 | 行高 |", "|---|---|---|---|---|"]
    for name in _ordered_names(sizes, SIZE_ORDER, "sizes"):
        meta = notes.get(name, {})
        lines.append(
            f"| `{name}` | {sizes[name]} | {meta.get('use', '')} "
            f"| {meta.get('weight', '')} | {meta.get('line_height', '')} |"
        )
    return "\n".join(lines)


def _spacing_table(data: dict) -> str:
    spacing = data["spacing"]
    notes = data.get("spacing_notes", {})
    lines = ["| Token | px | 用途 |", "|---|---|---|"]
    for name in _ordered_names(spacing, SPACING_ORDER, "spacing"):
        lines.append(f"| `{name}` | {spacing[name]} | {notes.get(name, {}).get('use', '')} |")
    return "\n".join(lines)


def _control_table(data: dict) -> str:
    """控件规格 + 布局规格（`controls` / `layout`）—— 与颜色/字号同样由真值生成。"""
    lines = ["| Token | px | 用途 |", "|---|---|---|"]
    for section, notes_key in (("controls", "control_notes"),
                               ("layout", "layout_notes")):
        notes = data.get(notes_key, {})
        for name, value in data.get(section, {}).items():
            lines.append(f"| `{name}` | {value} | {notes.get(name, '')} |")
    return "\n".join(lines)


def _motion_table(data: dict) -> str:
    """动效规格（`motion`：时长 / 起点 / 缓动）。

    值有 ms 也有不透明度/枚举名，所以表头写"值"而不是"px"。
    """
    motion = data["motion"]
    notes = data.get("motion_notes", {})
    lines = ["| Token | 值 | 用途 |", "|---|---|---|"]
    for name, value in motion.items():
        lines.append(f"| `{name}` | `{value}` | {notes.get(name, '')} |")
    return "\n".join(lines)


def _surface_table(data: dict) -> str:
    """表面角色（`surfaces`：角色 → **颜色令牌名**）。

    表里给出令牌名与两套模式的**解析值**，但源数据里只存令牌名 —— 角色与色值
    必须分家，否则改一个底色要在两处同步（`surface_notes` 写用途）。
    """
    surfaces = data["surfaces"]
    notes = data.get("surface_notes", {})
    light, dark = data["colors"].get("light", {}), data["colors"].get("dark", {})
    lines = ["| 角色 | 颜色令牌 | 浅色 | 暗色 | 用途 |", "|---|---|---|---|---|"]
    for role, token in surfaces.items():
        for theme, colors in (("light", light), ("dark", dark)):
            if token not in colors:
                raise SystemExit(f"Surface {role}: token {token} missing from {theme}")
        lines.append(f"| `{role}` | `{token}` | `{light[token]}` "
                     f"| `{dark[token]}` | {notes.get(role, '')} |")
    return "\n".join(lines)


def _replace_between(text: str, tag: str, body: str) -> str:
    begin = f"<!-- TOKENS:{tag}:BEGIN -->"
    end = f"<!-- TOKENS:{tag}:END -->"
    if text.count(begin) != 1 or text.count(end) != 1:
        raise SystemExit(f"Invalid or non-unique BEGIN/END markers: {tag}")
    i = text.index(begin) + len(begin)
    j = text.index(end)
    if i > j:
        raise SystemExit(f"END marker precedes BEGIN: {tag}")
    return text[:i] + "\n" + body + "\n" + text[j:]


def _write_doc(doc: str) -> None:
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=DOC_FILE.parent,
            prefix=f".{DOC_FILE.name}.", suffix=".tmp", delete=False,
        ) as temp:
            temp_path = Path(temp.name)
            temp.write(doc)
            temp.flush()
            os.fsync(temp.fileno())
        temp_path.chmod(DOC_FILE.stat().st_mode)
        temp_path.replace(DOC_FILE)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main() -> None:
    data = json.loads(TOKENS_FILE.read_text(encoding="utf-8"))
    doc = DOC_FILE.read_text(encoding="utf-8")

    doc = _replace_between(doc, "surfaces", _surface_table(data))
    doc = _replace_between(doc, "colors", _color_table(data))
    doc = _replace_between(doc, "sizes", _size_table(data))
    doc = _replace_between(doc, "spacing", _spacing_table(data))
    doc = _replace_between(doc, "layout", _control_table(data))
    doc = _replace_between(doc, "motion", _motion_table(data))

    _write_doc(doc)
    # 文件可能被 `--out`/测试指到 ROOT 之外：写盘已经完成，这里再抛 ValueError
    # 会让 CI 误判失败（2026-11-25 复盘 1877）。
    try:
        shown = DOC_FILE.relative_to(ROOT)
    except ValueError:
        shown = DOC_FILE
    print(f"updated {shown}")
    print(f"  colors: {len(data['colors']['light'])} tokens (light) / {len(data['colors']['dark'])} (dark)")
    print(f"  surfaces: {len(data.get('surfaces', {}))} roles")
    print(f"  sizes : {len(data['sizes'])} tokens")
    print(f"  spacing: {len(data['spacing'])} tokens")
    print(f"  controls/layout: {len(data.get('controls', {})) + len(data.get('layout', {}))} tokens")
    print(f"  motion: {len(data.get('motion', {}))} tokens")


if __name__ == "__main__":
    main()
