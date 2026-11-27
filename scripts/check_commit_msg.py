#!/usr/bin/env python
"""检查单行英文提交信息：允许九种前缀，总长不超过 60 个字符。"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MAX_LENGTH = 60
PREFIXES = ("fix", "feat", "docs", "chore", "refactor", "test", "perf", "build", "ci")
SUBJECT = re.compile(rf"^({'|'.join(PREFIXES)}): [A-Za-z0-9][ -~]*$")


def validate_message(message: str) -> list[str]:
    lines = [line for line in message.splitlines() if line.strip() and not line.startswith("#")]
    if len(lines) != 1:
        return ["Commit message must contain one non-comment English line."]
    subject = lines[0]
    errors = []
    if len(subject) > MAX_LENGTH:
        errors.append(f"Commit message exceeds {MAX_LENGTH} characters.")
    if subject != subject.strip() or not SUBJECT.fullmatch(subject):
        errors.append(f"Use one of {', '.join(PREFIXES)}, followed by ': ' and English ASCII text.")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("message_file", nargs="?", type=Path, help="Git commit-msg 传入的消息文件")
    parser.add_argument("--msg", help="提交信息文本；未提供消息来源时从 stdin 读取")
    args = parser.parse_args(argv)
    if args.msg is not None and args.message_file is not None:
        parser.error("--msg and message_file cannot be used together.")
    try:
        if args.msg is not None:
            message = args.msg
        elif args.message_file is not None:
            message = args.message_file.read_text(encoding="utf-8")
        else:
            message = sys.stdin.read()
        errors = validate_message(message)
    except (OSError, UnicodeError) as exc:
        print(f"Cannot read commit message: {exc}")
        return 1
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
