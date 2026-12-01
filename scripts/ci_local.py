"""本地跑一遍 CI 的全部检查（替代 GitHub Actions，节省分钟额度）。

`.github/workflows/ci.yml` 在 Windows 3.12/3.14 调用同一入口；默认包含锁文件漏洞审计。
离线可显式 --no-audit，跳过的结果不代表完整 CI 全绿。

用法：
    .venv\\Scripts\\python.exe scripts/ci_local.py            # 全跑，遇错停
    .venv\\Scripts\\python.exe scripts/ci_local.py --keep-going  # 全跑，跑完再汇总
    .venv\\Scripts\\python.exe scripts/ci_local.py --no-audit   # 离线显式跳过漏洞审计

退出码：全绿 0；任何一项失败 1。
"""

import argparse
import contextlib
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def _steps(with_audit: bool = True, commit_msg_file: str | None = None) -> list[tuple[str, list[str]]]:
    """与 `.github/workflows/ci.yml` **同一组**命令、同样的参数（审计 2026-11-21 P1：
    两套入口参数不一致时，"本地全绿"证明不了 CI 全绿）。"""
    steps = [
        ("编译检查", [PY, "-m", "compileall", "-q", "main.py", "src", "scripts", "plugins", "tests"]),
        ("循环依赖", [PY, "scripts/check_import_cycles.py", "--strict",
                    "--baseline", "scripts/import_cycles_baseline.json"]),
        ("公开入口", [PY, "scripts/check_public_api.py", "--strict",
                    "--policy", "scripts/public_api_policy.json",
                    "--baseline", "scripts/public_api_baseline.json"]),
        ("重复代码", [PY, "scripts/check_duplicate_code.py", "--strict",
                  "--baseline", "scripts/duplicate_code_baseline.json"]),
        ("ruff", [PY, "-m", "ruff", "check", "main.py", "src", "scripts", "plugins", "tests"]),
        ("UI 令牌门禁", [PY, "scripts/check_ui_tokens.py", "--strict", "--check-px"]),
        ("工程规范门禁", [PY, "scripts/check_quality.py", "--strict"]),
        ("文档引用一致", [PY, "scripts/check_docs_refs.py", "--strict"]),
        ("文案风格", [PY, "scripts/check_text_style.py", "--strict"]),
        ("治理规则覆盖", [PY, "scripts/governance_report.py", "--strict"]),
        ("测试卫生", [PY, "scripts/check_test_hygiene.py", "--strict"]),
        ("碰了就修", [PY, "scripts/check_touch_it_fix.py", "--strict"]),
        ("合成数据验收", [PY, "scripts/acceptance_check.py"]),
        ("依赖一致性", [PY, "-m", "pip", "check"]),
        ("pytest", [PY, "-m", "pytest", "-q",
                    "--cov=src", "--cov=scripts", "--cov-fail-under=50",
                    "--cov-report=json:coverage.json"]),
        ("变更行覆盖", [PY, "scripts/check_diff_coverage.py", "--strict"]),
    ]
    if commit_msg_file is not None:
        steps.append(("提交信息", [PY, "scripts/check_commit_msg.py", commit_msg_file]))
    if with_audit:
        steps.append(("依赖漏洞审计",
                      [PY, "-m", "pip_audit", "-r", "requirements.lock.txt"]))
    return steps


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep-going", action="store_true", help="一个失败也继续跑后面的")
    parser.add_argument("--commit-msg-file", help="额外校验 Git 提交信息文件")
    audit = parser.add_mutually_exclusive_group()
    audit.add_argument("--audit", dest="audit", action="store_true", default=True,
                       help="运行 pip-audit（默认；保留旧参数兼容）")
    audit.add_argument("--no-audit", dest="audit", action="store_false", help="离线显式跳过 pip-audit")
    args = parser.parse_args()
    if not args.audit:
        print("依赖漏洞审计已显式跳过（--no-audit）；本次不代表完整 CI 全绿", flush=True)

    failed: list[str] = []
    for name, cmd in _steps(args.audit, args.commit_msg_file):
        started = time.monotonic()
        print(f"\n── {name} ──", flush=True)
        code = subprocess.run(cmd, cwd=ROOT).returncode  # noqa: S603 —— 参数全是本文件写死的
        took = time.monotonic() - started
        status = "通过" if code == 0 else f"失败（exit {code}）"
        print(f"   {name}: {status} · {took:.1f}s", flush=True)
        if code != 0:
            failed.append(name)
            if not args.keep_going:
                break

    print("\n== 汇总 ==")
    if failed:
        print("失败：" + "、".join(failed))
        sys.exit(1)
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
