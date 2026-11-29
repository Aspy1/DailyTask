"""公开入口检查（P1 只报告）：私有符号、facade 旁路、方向例外。

规则：
- R1：跨模块导入私有符号（`from m import _x`、`m._x`）；
- R2：`src.i18n` 已声明 facade，外部不得直接依赖 `src.i18n.loader`；
- R3：`src.services -> scripts.actions_core` 只允许白名单里的 (调用方, 符号)。

用法：
    python scripts/check_public_api.py                 # 报告
    python scripts/check_public_api.py --strict        # 基线外新增/过期退出 1
    python scripts/check_public_api.py --write-baseline
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_POLICY = ROOT / "scripts" / "public_api_policy.json"
DEFAULT_BASELINE = ROOT / "scripts" / "public_api_baseline.json"


@dataclass(frozen=True)
class Finding:
    rule: str
    caller: str
    target: str
    symbol: str
    line: int

    def identity(self) -> str:
        return f"{self.rule}|{self.caller}|{self.target}|{self.symbol}"


def _module_of(path: Path, root: Path) -> tuple[str, list[str]]:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts), parts


def _resolve(module: str, level: int, parts: list[str]) -> str:
    if not level:
        return module
    base = parts[:-1]
    if level > 1:
        base = base[: len(base) - (level - 1)]
    return ".".join(base + ([module] if module else []))


def _add_import_aliases(aliases: dict[str, str], node: ast.Import) -> None:
    for alias in node.names:
        aliases[alias.asname or alias.name.split(".")[0]] = alias.name


def _add_from_aliases(aliases: dict[str, str], node: ast.ImportFrom,
                      parts: list[str], modules: frozenset[str]) -> None:
    src = _resolve(node.module or "", node.level, parts)
    for alias in node.names:
        target = f"{src}.{alias.name}" if src else alias.name
        if alias.name != "*" and target in modules:
            aliases[alias.asname or alias.name] = target


def _imported_aliases(tree: ast.AST, parts: list[str],
                      modules: frozenset[str] = frozenset()) -> dict[str, str]:
    """本地名 -> 绝对模块名；只把确实指向模块的名字当别名。"""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            _add_import_aliases(aliases, node)
        elif isinstance(node, ast.ImportFrom):
            _add_from_aliases(aliases, node, parts, modules)
    return aliases


def _inside_facade(module: str, package: str) -> bool:
    return module == package or module.startswith(package + ".")


def _check_symbol(findings: list[Finding], module: str, target: str, symbol: str,  # noqa: PLR0913
                  line: int, facades: dict[str, str], directions: list[dict]) -> None:
    if symbol.startswith("_") and not symbol.startswith("__") and target != module:
        findings.append(Finding("R1", module, target, symbol, line))
    if target in facades and not _inside_facade(module, facades[target]):
        findings.append(Finding("R2", module, target, symbol, line))
    _direction(findings, directions, module, target, symbol, line)


def _scan_import_from(findings: list[Finding], node: ast.ImportFrom, module: str,  # noqa: PLR0913
                      parts: list[str], facades: dict[str, str],
                      directions: list[dict]) -> None:
    target = _resolve(node.module or "", node.level, parts)
    if not target:
        return
    for alias in node.names:
        if alias.name != "*":
            _check_symbol(findings, module, target, alias.name, node.lineno,
                          facades, directions)


def _scan_attribute(findings: list[Finding], node: ast.Attribute, module: str,  # noqa: PLR0913
                    aliases: dict[str, str], facades: dict[str, str],
                    directions: list[dict]) -> None:
    target = aliases.get(node.value.id) if isinstance(node.value, ast.Name) else None
    if target and not node.attr.startswith("__"):
        _check_symbol(findings, module, target, node.attr, node.lineno,
                      facades, directions)


def scan_source(source: str, module: str, parts: list[str], policy: dict,
                modules: frozenset[str] = frozenset()) -> list[Finding]:
    """扫描单个文件的 AST，返回违规。"""
    tree = ast.parse(source)
    facades = {item["implementation"]: item["package"] for item in policy.get("facades", [])}
    directions = policy.get("direction_rules", [])
    aliases = _imported_aliases(tree, parts, modules)
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            _scan_import_from(findings, node, module, parts, facades, directions)
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            _scan_attribute(findings, node, module, aliases, facades, directions)
    return findings


def _direction(findings: list[Finding], rules: list[dict], caller: str,  # noqa: PLR0913
               target: str, symbol: str, line: int) -> None:
    for rule in rules:
        if target != rule.get("target_module"):
            continue
        if not any(caller == prefix or caller.startswith(prefix + ".")
                   for prefix in rule.get("caller_packages", [])):
            continue
        allowed = {(item["caller"], name)
                   for item in rule.get("allowed", []) for name in item.get("symbols", [])}
        if (caller, symbol) not in allowed:
            findings.append(Finding(rule.get("id", "R3"), caller, target, symbol, line))


def scan_tree(root: Path, policy: dict) -> list[Finding]:
    findings: list[Finding] = []
    modules: set[str] = set()
    for base in ("src", "scripts", "plugins"):
        for path in sorted((root / base).rglob("*.py")):
            if "__pycache__" not in path.parts:
                modules.add(_module_of(path, root)[0])
    for base in ("src", "scripts", "plugins"):
        for path in sorted((root / base).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            module, parts = _module_of(path, root)
            try:
                source = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            try:
                findings += scan_source(source, module, parts, policy, frozenset(modules))
            except SyntaxError:
                continue
    return findings


def load_policy(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("公开入口策略 version 必须为 1")
    return payload


def load_baseline(path: Path) -> set[str]:
    if not path.exists():
        return set()
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("公开入口基线 version 必须为 1")
    entries = payload.get("entries")
    if not isinstance(entries, list):
        raise ValueError("公开入口基线 entries 必须是列表")
    return {entry["rule"] + "|" + entry["caller"] + "|" + entry["target"] + "|" + entry["symbol"]
            for entry in entries}


def write_baseline(path: Path, findings: list[Finding]) -> None:
    seen: set[str] = set()
    entries = []
    for finding in sorted(findings, key=lambda item: item.identity()):
        if finding.identity() in seen:
            continue
        seen.add(finding.identity())
        entries.append({"rule": finding.rule, "caller": finding.caller,
                        "target": finding.target, "symbol": finding.symbol})
    path.write_text(json.dumps({"version": 1, "entries": entries}, ensure_ascii=False, indent=1) + "\n",
                    encoding="utf-8")


def report(findings: list[Finding], baseline: set[str]) -> tuple[int, int]:
    identities = {f.identity() for f in findings}
    new = sorted(identities - baseline)
    stale = sorted(baseline - identities)
    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding.rule] = counts.get(finding.rule, 0) + 1
    print("—— 公开入口 ——")
    print(f"违规 {len(findings)} 条；基线 {len(baseline)} 条")
    for rule in sorted(counts):
        print(f"   {rule:<4} {counts[rule]:>3}")
    if new:
        print(f"   新增 {len(new)} 条：")
        for item in new[:30]:
            print(f"      {item}")
    if stale:
        print(f"   基线过期 {len(stale)} 条：")
        for item in stale[:10]:
            print(f"      {item}")
    return len(new), len(stale)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="基线外新增/基线过期退出 1")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--write-baseline", action="store_true")
    args = parser.parse_args(argv)
    policy = load_policy(args.policy)
    findings = scan_tree(ROOT, policy)
    if args.write_baseline:
        write_baseline(args.baseline, findings)
        print(f"已写入 {args.baseline.name}：{len(findings)} 条")
        return 0
    try:
        baseline = load_baseline(args.baseline)
    except (OSError, ValueError) as exc:
        print(f"基线读取失败（不是通过）：{exc}")
        return 2 if args.strict else 0
    new, stale = report(findings, baseline)
    ok = not (new or stale)
    print(f"   结果：{'通过' if ok else f'新增 {new} 条、过期 {stale} 条'}")
    return 0 if ok or not args.strict else 1


if __name__ == "__main__":
    sys.exit(main())
