#!/usr/bin/env python
"""从治理登记表生成规则矩阵；--check 只比较，不改文件。"""

from __future__ import annotations

import argparse
from pathlib import Path

if __package__:
    from .check_rules_consistency import load_rules, validate_rules
else:
    from check_rules_consistency import load_rules, validate_rules

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "scripts/governance_rules.json"
MATRIX = ROOT / "MD-files/RULES_MATRIX.md"
START = "<!-- BEGIN GENERATED RULES: gen_rules_matrix.py -->"
END = "<!-- END GENERATED RULES -->"


def cell(value: str) -> str:
    return value.replace("|", "&#124;").replace("\n", " ")


def render(rules: list[dict]) -> str:
    lines = [START, "", "由 gen_rules_matrix.py 生成，勿手改。", ""]
    categories = sorted({r["category"] for r in rules})
    for category in categories:
        lines += [f"## {category}", "",
                  "| 编号 | 规则 | 检查点 | mode | 级别 | 备注 |",
                  "|---|---|---|---|---|---|"]
        for rule in sorted(rules, key=lambda r: r["id"]):
            if rule["category"] != category:
                continue
            checkpoint = "；".join(rule["enforced_by"])
            if rule["mode"] == "model":
                checkpoint = f"MD-files/MODEL_REVIEW_RULES.md::{rule['id']}"
            values = [rule["id"], rule["title"], checkpoint or "—", rule["mode"], rule["level"], rule.get("notes", "")]
            lines.append("| " + " | ".join(cell(v) for v in values) + " |")
        lines.append("")
    lines.append(END)
    return "\n".join(lines)


def update_matrix(text: str, rules: list[dict]) -> str:
    if text.count(START) != 1 or text.count(END) != 1:
        raise ValueError("矩阵必须恰有一对生成区标记")
    if text.index(END) < text.index(START):
        raise ValueError("矩阵生成区结束标记不能位于开始标记前")
    prefix, _, rest = text.partition(START)
    _, _, suffix = rest.partition(END)
    return prefix + render(rules) + suffix


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="生成区不一致时退出 1，不写入")
    args = parser.parse_args(argv)
    try:
        rules = load_rules(REGISTRY)
        errors = validate_rules(rules, root=ROOT)
        if errors:
            raise ValueError("；".join(errors))
        original = MATRIX.read_text(encoding="utf-8")
        generated = update_matrix(original, rules)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"规则矩阵生成失败：{exc}")
        return 1
    if args.check:
        if original != generated:
            print("规则矩阵已过期：请运行 scripts/gen_rules_matrix.py")
            return 1
    elif original != generated:
        MATRIX.write_text(generated, encoding="utf-8")
    print(f"规则矩阵一致：{len(rules)} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
