# ruff: noqa: S105, S603, S607
"""闲置心跳：用最小 Codex 任务验证“工具结果能回到模型”。

探测成功条件（三者同时满足）：
1. `pwd` 命令的 aggregated_output 含 `/workspace`；
2. `echo CODEX_PROBE_OK` 的输出含令牌；
3. 模型的 agent_message 里也出现该令牌（证明它真的看到了工具结果）。
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(r"D:\ClaudeCoding\星驰docker")
WORKSPACE = ROOT / "workspace" / "日程规划"
SCHED_DIR = WORKSPACE / "复盘记录" / "调度"
PROBE_REL = "复盘记录/调度/probe"
PROBE_DIR = WORKSPACE / PROBE_REL
LOG_DIR = ROOT / "relay-logs" / "复盘记录-调度-probe"
TOKEN = "CODEX_PROBE_OK"
PROMPT = f"""# 连通性探测

**不要读任何文件，不要解释。立刻执行下面两条命令**：

1. 运行 `pwd`
2. 运行 `echo {TOKEN}`

然后在回复正文里原样写出两条命令的输出。最终回复必须同时包含 `/workspace` 和 `{TOKEN}`。
"""


def ensure_probe_dir() -> None:
    PROBE_DIR.mkdir(parents=True, exist_ok=True)
    (PROBE_DIR / "接力").mkdir(parents=True, exist_ok=True)
    (PROBE_DIR / "本次提示词.md").write_text(PROMPT, encoding="utf-8")
    (PROBE_DIR / "接力" / "交接.md").write_text(
        "# 交接文档\n\n状态: 进行中\n\n## 当前进度\n（探测）\n", encoding="utf-8")


def parse_probe_log(path: Path) -> tuple[bool, str]:
    """返回 (通过, 原因)。只看命令输出和模型回复，不猜。"""
    if not path.exists():
        return False, "没有 round-01.jsonl"
    saw_pwd = saw_echo = saw_reply = False
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if '"item.completed"' not in line:
            continue
        try:
            item = json.loads(line).get("item") or {}
        except json.JSONDecodeError:
            continue
        if item.get("type") == "command_execution":
            command = str(item.get("command") or "")
            output = str(item.get("aggregated_output") or "")
            if "pwd" in command and "/workspace" in output:
                saw_pwd = True
            if TOKEN in command and TOKEN in output:
                saw_echo = True
        elif item.get("type") == "agent_message" and TOKEN in str(item.get("text") or ""):
            saw_reply = True
    missing = [name for name, ok in (("pwd 输出", saw_pwd), ("echo 输出", saw_echo),
                                     ("模型回复", saw_reply)) if not ok]
    if missing:
        return False, "缺少 " + "、".join(missing)
    return True, "pwd / echo / 模型回复均正常"


def _kill_probe_container() -> None:
    with contextlib.suppress(OSError):
        subprocess.run(["docker", "rm", "-f", "xjprobe-1"], capture_output=True,
                       timeout=30, check=False)


def run_probe(timeout: int = 240, api_key: str = "") -> tuple[bool, str]:
    ensure_probe_dir()
    _kill_probe_container()
    for path in LOG_DIR.glob("round-*.jsonl"):
        with contextlib.suppress(OSError):
            path.unlink()
    env = os.environ.copy()
    env["RELAY_KEY"] = api_key or env.get("RELAY_KEY", "")
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
           "-File", str(Path(__file__).resolve().with_name("run-probe.ps1")),
           "-JobDir", PROBE_REL]
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), env=env, timeout=timeout,
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False)
    except subprocess.TimeoutExpired:
        _kill_probe_container()
        return False, f"探测超时 {timeout}s"
    elapsed = round(time.monotonic() - started, 1)
    ok, reason = parse_probe_log(LOG_DIR / "round-01.jsonl")
    if proc.returncode != 0 and not ok:
        reason = f"relay exit {proc.returncode}；{reason}"
    return ok, f"{reason}（{elapsed}s）"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ok, reason = run_probe()
    print(("通过：" if ok else "失败：") + reason)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
