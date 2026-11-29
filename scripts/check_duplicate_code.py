"""重复代码报告器（P1 只报告）：≥8 个归一化保留行且 ≥160 字符，100% 文本相等。

口径（与 C-08 勘察一致）：
- 逐行 strip；跳过空行与 `#` / `//` 开头的行；
- 只比较连续保留行；同文件也比；
- 归一化文本 100% 相等；子组被更大的组完全覆盖时丢弃。

用法：
    python scripts/check_duplicate_code.py --report
    python scripts/check_duplicate_code.py --report --json duplicate.json
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASELINE = ROOT / "scripts" / "duplicate_code_baseline.json"
SCANNER_VERSION = 1
MIN_LINES = 8
MIN_CHARS = 160
SKIP_DIRS = {"__pycache__", ".venv", ".git", "build", "dist", "htmlcov"}


@dataclass(frozen=True)
class Occurrence:
    file: str
    start: int      # 物理行号（报告用）
    index: int      # 保留行下标（判重/合并用）
    lines: int

    def as_dict(self) -> dict:
        return {"file": self.file, "line": self.start, "end_line": self.start + self.lines - 1}


@dataclass(frozen=True)
class Clone:
    content: str
    occurrences: tuple[Occurrence, ...]

    @property
    def chars(self) -> int:
        return sum(len(line) for line in self.content.splitlines())

    @property
    def lines(self) -> int:
        return len(self.content.splitlines())

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.content.encode("utf-8")).hexdigest()[:16]


def retained_lines(path: Path) -> list[tuple[int, str]]:
    """(原始行号, strip 后的行)；跳过空行与注释行。"""
    out: list[tuple[int, str]] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        out.append((number, line))
    return out


def iter_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for base in ("src", "scripts", "plugins"):
        for path in sorted((root / base).rglob("*.py")):
            if not any(part in SKIP_DIRS for part in path.parts):
                files.append(path)
    if (root / "main.py").exists():
        files.append(root / "main.py")
    return files


def _windows(lines: list[tuple[int, str]]) -> dict[str, list[int]]:
    groups: dict[str, list[int]] = {}
    for start in range(len(lines) - MIN_LINES + 1):
        content = "\n".join(line for _number, line in lines[start:start + MIN_LINES])
        groups.setdefault(content, []).append(start)
    return groups


def _extend(all_lines: dict[str, list[tuple[int, str]]], starts: list[tuple[str, int]],
            content: str) -> tuple[str, list[tuple[str, int]]]:
    base = content.splitlines()
    while True:
        length = len(base)
        next_lines = []
        for name, start in starts:
            index = start + length
            if index >= len(all_lines[name]):
                return "\n".join(base), starts
            next_lines.append(all_lines[name][index][1])
        if len(set(next_lines)) != 1:
            return "\n".join(base), starts
        base.append(next_lines[0])


def _merge_overlaps(occurrences: list[Occurrence]) -> list[Occurrence]:
    kept: list[Occurrence] = []
    for item in sorted(occurrences, key=lambda occ: (occ.file, occ.index)):
        if kept and kept[-1].file == item.file and item.index < kept[-1].index + kept[-1].lines:
            continue
        kept.append(item)
    return kept


def _covered(small: Clone, big: Clone) -> bool:
    if big.lines < small.lines:
        return False
    for occ in small.occurrences:
        if not any(item.file == occ.file
                   and item.index <= occ.index
                   and occ.index + occ.lines <= item.index + item.lines
                   for item in big.occurrences):
            return False
    return True


def _collect_lines(files: list[Path], root: Path) -> dict[str, list[tuple[int, str]]]:
    all_lines: dict[str, list[tuple[int, str]]] = {}
    for path in files:
        try:
            lines = retained_lines(path)
        except (OSError, UnicodeError):
            continue
        if len(lines) >= MIN_LINES:
            all_lines[path.relative_to(root).as_posix()] = lines
    return all_lines


def _windows_by_content(all_lines: dict[str, list[tuple[int, str]]]) -> dict[str, list[tuple[str, int]]]:
    by_content: dict[str, list[tuple[str, int]]] = {}
    for name, lines in all_lines.items():
        for content, starts in _windows(lines).items():
            by_content.setdefault(content, []).extend((name, start) for start in starts)
    return by_content


def _extend_candidates(
        by_content: dict[str, list[tuple[str, int]]],
        all_lines: dict[str, list[tuple[int, str]]]) -> dict[str, tuple[str, list[tuple[str, int]]]]:
    candidates: dict[str, tuple[str, list[tuple[str, int]]]] = {}
    for content, starts in by_content.items():
        if len(starts) < 2:
            continue
        content_ext, starts_ext = _extend(all_lines, starts, content)
        key = hashlib.sha256(content_ext.encode("utf-8")).hexdigest()
        if key not in candidates or len(starts_ext) > len(candidates[key][1]):
            candidates[key] = (content_ext, starts_ext)
    return candidates


def _to_clones(candidates: dict[str, tuple[str, list[tuple[str, int]]]],
               all_lines: dict[str, list[tuple[int, str]]]) -> list[Clone]:
    clones: list[Clone] = []
    for content, starts in candidates.values():
        occurrences = _merge_overlaps([
            Occurrence(name, all_lines[name][start][0], start, len(content.splitlines()))
            for name, start in starts])
        if len(occurrences) < 2:
            continue
        clone = Clone(content, tuple(occurrences))
        if clone.chars >= MIN_CHARS:
            clones.append(clone)
    return clones


def _drop_subsumed(clones: list[Clone]) -> list[Clone]:
    kept: list[Clone] = []
    for clone in sorted(clones, key=lambda item: (-item.lines, -item.chars)):
        if any(_covered(clone, big) for big in kept):
            continue
        kept.append(clone)
    return kept


def scan_files(files: list[Path], root: Path) -> list[Clone]:
    all_lines = _collect_lines(files, root)
    by_content = _windows_by_content(all_lines)
    candidates = _extend_candidates(by_content, all_lines)
    return _drop_subsumed(_to_clones(candidates, all_lines))


def clone_identity(clone: Clone) -> str:
    """身份 = 行数 + 字符数 + 出现位置；不用十六进制哈希，避免密钥扫描误报。"""
    occurrences = "|".join(sorted(f"{occ.file}:{occ.start}:{occ.lines}"
                                  for occ in clone.occurrences))
    return f"{clone.lines}|{clone.chars}|{occurrences}"


def load_baseline(path: Path) -> set[str]:
    if not path.exists():
        return set()
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("重复代码基线 version 必须为 1")
    groups = payload.get("groups")
    if not isinstance(groups, list):
        raise ValueError("重复代码基线 groups 必须是列表")
    current = set()
    for group in groups:
        occurrences = "|".join(sorted(f"{occ['file']}:{occ['line']}:{occ['lines']}"
                                      for occ in group["occurrences"]))
        current.add(f"{group['lines']}|{group['chars']}|{occurrences}")
    return current


def write_baseline(path: Path, clones: list[Clone]) -> None:
    groups = [{"lines": clone.lines, "chars": clone.chars,
               "occurrences": [{"file": occ.file, "line": occ.start,
                                "index": occ.index, "lines": occ.lines}
                               for occ in clone.occurrences]}
              for clone in sorted(clones, key=clone_identity)]
    path.write_text(json.dumps({"version": 1, "scanner_version": SCANNER_VERSION,
                                "min_lines": MIN_LINES, "min_chars": MIN_CHARS,
                                "groups": groups}, ensure_ascii=False, indent=1) + "\n",
                    encoding="utf-8")


def input_hash(files: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def render(clones: list[Clone], files: list[Path]) -> str:
    lines = ["# 重复代码报告", "",
             f"扫描器 v{SCANNER_VERSION}；阈值 ≥{MIN_LINES} 行且 ≥{MIN_CHARS} 字符；"
             f"输入 {len(files)} 个文件，哈希 {input_hash(files)}。", "",
             f"候选组：**{len(clones)}**；出现位置：**{sum(len(c.occurrences) for c in clones)}**。", ""]
    for index, clone in enumerate(sorted(clones, key=lambda item: -item.chars), 1):
        lines += [f"## D{index:03d}（{clone.lines} 行 / {clone.chars} 字符 / {clone.digest}）", ""]
        for occ in clone.occurrences:
            lines.append(f"- `{occ.file}:{occ.start}`")
        lines.append("")
    return "\n".join(lines)


def _print_delta(label: str, items: list[str]) -> None:
    if not items:
        return
    print(f"   {label} {len(items)} 组：")
    for item in items[:10]:
        print(f"      {item[:120]}")


def _compare_baseline(clones: list[Clone], path: Path, strict: bool) -> int:
    try:
        baseline = load_baseline(path)
    except (OSError, ValueError) as exc:
        print(f"基线读取失败（不是通过）：{exc}")
        return 2 if strict else 0
    current = {clone_identity(clone) for clone in clones}
    new = sorted(current - baseline)
    stale = sorted(baseline - current)
    _print_delta("新增", new)
    _print_delta("基线过期", stale)
    ok = not (new or stale)
    print(f"   基线对照：{'通过' if ok else f'新增 {len(new)}、过期 {len(stale)}'}")
    return 0 if ok or not strict else 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="只报告（默认）")
    parser.add_argument("--json", type=Path, help="同时写 JSON")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--strict", action="store_true", help="基线外新增/过期退出 1")
    parser.add_argument("--write-baseline", action="store_true")
    args = parser.parse_args(argv)
    files = iter_files(args.root)
    try:
        clones = scan_files(files, args.root)
    except (OSError, UnicodeError) as exc:
        print(f"扫描失败（不是通过）：{exc}")
        return 2
    if args.write_baseline:
        write_baseline(args.baseline, clones)
        print(f"已写入 {args.baseline.name}：{len(clones)} 组")
        return 0
    print(render(clones, files))
    if args.json:
        payload = {
            "scanner_version": SCANNER_VERSION,
            "min_lines": MIN_LINES, "min_chars": MIN_CHARS,
            "files": len(files), "input_hash": input_hash(files),
            "groups": [{"id": f"D{index:03d}", "lines": clone.lines,
                        "chars": clone.chars, "digest": clone.digest,
                        "occurrences": [occ.as_dict() for occ in clone.occurrences]}
                       for index, clone in enumerate(sorted(clones, key=lambda item: -item.chars), 1)],
        }
        args.json.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n",
                             encoding="utf-8")
    return _compare_baseline(clones, args.baseline, args.strict)


if __name__ == "__main__":
    sys.exit(main())
