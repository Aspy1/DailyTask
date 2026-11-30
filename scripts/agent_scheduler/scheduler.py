# ruff: noqa: PLR0912, PLR0913, S602, S603, S607
"""并发调度器 v2：波次、门禁、提醒、硬停。

用法（波次模式）：
    python scheduler.py --manifest jobs.json --state state.json --log scheduler.log \
        --min 8 --max 16 --wave --wave-size 16 \
        --gate-cmd "cd D:/ClaudeCoding/日程规划 && .venv/Scripts/python.exe scripts/ci_local.py --keep-going" \
        --remind-every 1800 --remind-dir 提醒 --alert-file ALERT.md --pause-file PAUSE

行为：
- 按 manifest 派活；同一时刻两个 job 不能共用文件；
- 每 wave-size 个 job 为一波；一波全部结束 → 写 wave-<n>-report.json，可选跑门禁，然后退出；
- 每 remind-every 秒写一份提醒（含边界检查清单）；
- 触发硬停条件 → 写 ALERT.md 并停止派新活（已在跑的继续）。
"""
import argparse
import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import decisions
import probe

ROOT = Path(r"D:\ClaudeCoding\星驰docker")
WORKSPACE = ROOT / "workspace" / "日程规划"
RUNNER = Path(__file__).resolve().with_name("run-job.ps1")
CREATE_NO_WINDOW = 0x08000000

BOUNDARY = """## 边界检查清单

1. 单 job ≤6 条
2. 只改清单内源码；仅允许新建 tests/test_stage_b_<job>.py
3. 不改公共接口 / schema
4. 数据写入/并发文件只出方案（base.py、actions*.py、data_manager、git_sync）
5. 新测试必须有断言
6. 不新增 log-only 块
7. 不把函数推到 radon C 级
8. __init__ 不再变长
9. 不 commit / 不 push / 不联网 / 不读 data/
10. 拿不准标 blocked
"""


def now() -> str:
    return datetime.now().strftime("%m-%d %H:%M:%S")


class Scheduler:
    def __init__(self, manifest: Path, state: Path, log_path: Path, lo: int, hi: int,
                 wave: bool, wave_size: int, gate_cmd: str | None,
                 remind_every: int, remind_dir: Path | None,
                 alert_file: Path | None, pause_file: Path | None,
                 dry_run: bool = False, ratio_alert: bool = True,
                 dashboard_port: int = 0,
                 idle_probe: bool = False, probe_interval: int = 300,
                 probe_timeout: int = 180, runner: Path | None = None) -> None:
        self.manifest = manifest
        self.state_path = state
        self.log_path = log_path
        self.lo = lo
        self.hi = hi
        self.wave = wave
        self.wave_size = wave_size
        self.gate_cmd = gate_cmd
        self.remind_every = remind_every
        self.remind_dir = remind_dir
        self.alert_file = alert_file
        self.pause_file = pause_file
        self.dry_run = dry_run
        self.ratio_alert = ratio_alert
        self.dashboard_port = dashboard_port
        self.runner = runner or RUNNER
        self.idle_probe = idle_probe
        self.probe_interval = max(30, probe_interval)
        self.probe_timeout = probe_timeout
        self.idle = idle_probe
        self.last_probe = 0.0
        self.zero_outputs = 0
        self.probe_info: dict = {}
        self.procs: dict[str, subprocess.Popen] = {}
        self.key = self._load_key()
        self.order = self._load_manifest()
        self.jobs = self._load_state()
        self.baseline_changed = self._changed_files()
        self.decisions = decisions.DecisionLog(self.state_path.parent / "决策台账.csv")
        self.last_remind = time.monotonic()
        self.paused = False
        self.wave_index = self._next_wave_index()
        self.wave_members: set[str] = set()
        self.wave_launched = 0

    # ── 载入 ──────────────────────────────────────────────
    def _load_key(self) -> str:
        db = Path.home() / ".cc-switch" / "cc-switch.db"
        con = sqlite3.connect(db)
        row = con.execute(
            "select settings_config from providers "
            "where app_type='codex' and website_url like '%xingchi%'").fetchone()
        con.close()
        return json.loads(row[0])["auth"]["OPENAI_API_KEY"]

    def _load_manifest(self) -> list[dict]:
        return json.loads(self.manifest.read_text(encoding="utf-8"))["jobs"]

    def _load_state(self) -> dict[str, dict]:
        data = {"jobs": {}}
        if self.state_path.exists():
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        for job in self._load_manifest():
            data["jobs"].setdefault(job["id"], {
                "id": job["id"], "status": "pending", "attempts": 0, "pid": None,
                "files": job["files"], "dir": job["dir"],
                "priority": job.get("priority", 0),
                "started": None, "finished": None,
            })
        return data["jobs"]

    def _next_wave_index(self) -> int:
        reports = list(self.state_path.parent.glob("wave-*-report.json"))
        return len(reports) + 1

    def _save(self) -> None:
        self.state_path.write_text(
            json.dumps({"jobs": self.jobs, "idle": self.idle,
                        "probe": self.probe_info}, ensure_ascii=False, indent=1),
            encoding="utf-8")

    # ── 日志 / 提醒 / 告警 ────────────────────────────────
    def log(self, message: str) -> None:
        line = f"[{now()}] {message}"
        print(line, flush=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def _stats(self) -> tuple[dict[str, int], int, int]:
        status = {"pending": 0, "running": 0, "done": 0, "failed": 0}
        for job in self.jobs.values():
            status[job["status"]] = status.get(job["status"], 0) + 1
        fixed = blocked = 0
        for job in self.jobs.values():
            path = WORKSPACE / job["dir"] / "结果.csv"
            if not path.exists():
                continue
            try:
                lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines[1:]:
                parts = line.split(",")
                if len(parts) > 1:
                    if parts[1].strip() == "fixed":
                        fixed += 1
                    elif parts[1].strip() == "blocked":
                        blocked += 1
        return status, fixed, blocked

    def _remind(self, force: bool = False) -> None:
        if not self.remind_dir:
            return
        if not force and (not self.remind_every
                          or time.monotonic() - self.last_remind < self.remind_every):
            return
        self.last_remind = time.monotonic()
        status, fixed, blocked = self._stats()
        changed = self._changed_files()
        out_of_scope = sorted(x for x in (changed - self.baseline_changed) if not self._is_allowed(x))
        lines = [f"# 调度提醒 {now()}", "",
                 f"- 波次：{self.wave_index}（本轮已派 {self.wave_launched}/{self.wave_size}）",
                 f"- 状态：{status}",
                 f"- 结果：fixed {fixed} / blocked {blocked}",
                 f"- 工作区改动文件：{len(changed)}",
                 f"- 越界文件：{len(out_of_scope)}"]
        if out_of_scope[:10]:
            lines.append("  - " + "、".join(out_of_scope[:10]))
        if blocked and fixed + blocked:
            lines.append(f"- blocked 比例：{blocked / (fixed + blocked):.0%}")
        pending = self.decisions.pending()
        lines.append(f"- 待决策：{len(pending)} 条（已记入 `决策台账.csv`，**不必现在看**）")
        for row in pending[:5]:
            lines.append(f"  - {row['id']} {row['question'][:80]}")
        lines += ["", "## 需要你做什么", ""]
        if out_of_scope:
            lines.append("- 越界文件已记账；有空时决定允许还是回退。")
        if blocked > fixed:
            lines.append("- blocked 多于 fixed，已记账；可稍后调整任务书。")
        if status["pending"] == 0 and status["running"] == 0:
            lines.append("- 本波结束：同步、跑门禁、回退失败项。")
        else:
            lines.append("- 无需操作；等本波结束。")
        lines.append("- 所有决策项都在 `决策台账.csv`，可以攒着一起看。")
        lines += ["", BOUNDARY]
        path = self.remind_dir / f"{datetime.now():%m%d-%H%M}-wave{self.wave_index}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.log(f"已写提醒 {path.name}")

    def _alert(self, reason: str) -> None:
        if getattr(self, "_alerted", False):
            return
        self._alerted = True
        self.paused = True
        if self.alert_file:
            self.alert_file.write_text(f"# 调度告警 {now()}\n\n{reason}\n", encoding="utf-8")
        did = self.decisions.add(
            "alert", reason,
            context=f"波次 {self.wave_index}；已暂停派新活",
            options="处理后在 决策台账.csv 标记 answered，并删除 PAUSE/ALERT 后重启调度",
            wave=self.wave_index)
        self.log(f"硬停：{reason}（决策台账 {did}）")

    def _changed_files(self) -> set[str]:
        out = subprocess.run(["git", "status", "--porcelain", "--", "src", "scripts", "tests", "plugins"],
                             cwd=WORKSPACE, capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout
        return {line[3:].strip().strip('"') for line in out.splitlines() if line.strip()}

    def _allowed_files(self) -> set[str]:
        allowed = set()
        extra = {j["id"]: set(j.get("extra_files", [])) for j in self.order}
        for job in self.jobs.values():
            allowed |= set(job["files"])
            allowed |= extra.get(job["id"], set())
        return allowed

    def _is_allowed(self, path: str) -> bool:
        return path.startswith("tests/test_stage_b_") or path in self._allowed_files()

    # ── 进程 ──────────────────────────────────────────────
    def _pid_alive(self, pid: int | None) -> bool:
        if not pid:
            return False
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                             capture_output=True, text=True, errors="replace")
        return str(pid) in out.stdout

    def _handoff_done(self, job_dir: Path) -> bool:
        path = WORKSPACE / job_dir / "接力" / "交接.md"
        if not path.exists():
            return False
        text = path.read_text(encoding="utf-8", errors="replace")[:800]
        return "状态: 完成" in text or "状态：完成" in text

    def _result_rows(self, job_dir: Path) -> int:
        path = WORKSPACE / job_dir / "结果.csv"
        if not path.exists():
            return 0
        try:
            lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            return 0
        return max(0, len([line for line in lines[1:] if line.strip()]))

    def _finish(self, job_id: str, ok: bool, reason: str) -> None:
        job = self.jobs[job_id]
        job["finished"] = now()
        if ok:
            job["status"] = "done"
            rows = self._result_rows(Path(job["dir"]))
            self.log(f"{job_id} 完成（结果行 {rows}）")
            if self.idle_probe:
                if rows == 0:
                    self.zero_outputs += 1
                    if self.zero_outputs >= 3 and not self.idle:
                        self.idle = True
                        self.log(f"连续 {self.zero_outputs} 个 job 零产出，进入闲置探测")
                        self.decisions.add(
                            "idle", "连续零产出，暂停派活",
                            context=f"最近 {self.zero_outputs} 个完成 job 结果为空",
                            options="心跳通过后自动恢复；也可人工检查",
                            wave=self.wave_index)
                else:
                    self.zero_outputs = 0
        else:
            job["attempts"] += 1
            if job["attempts"] < 2:
                job["status"] = "pending"
                self.log(f"{job_id} 未完成（{reason}），重试一次")
            else:
                job["status"] = "failed"
                self.decisions.add("job-failed", f"{job_id} 连续失败",
                                   context=f"原因：{reason}；目录 {job['dir']}",
                                   options="补跑 / 跳过 / 拆小任务",
                                   wave=self.wave_index)
                self.log(f"{job_id} 失败（{reason}），不再重试")
        self.procs.pop(job_id, None)
        self._save()

    def _reap(self) -> None:
        for job_id, job in list(self.jobs.items()):
            if job["status"] != "running":
                continue
            proc = self.procs.get(job_id)
            if proc is not None:
                code = proc.poll()
                if code is None:
                    continue
                self._finish(job_id, code == 0 and self._handoff_done(Path(job["dir"])), f"exit {code}")
            elif not self._pid_alive(job.get("pid")):
                self._finish(job_id, self._handoff_done(Path(job["dir"])), "进程已退出")

    def _launch(self, job: dict) -> None:
        env = os.environ.copy()
        env["RELAY_KEY"] = self.key
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
               "-File", str(self.runner), "-JobDir", job["dir"], "-Name", f"xj{job['id']}"]
        proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=CREATE_NO_WINDOW)
        self.procs[job["id"]] = proc
        job.update(status="running", pid=proc.pid, started=now())
        self._save()
        self.log(f"{job['id']} 启动 pid={proc.pid} 文件 {len(job['files'])} 个")

    def _pick(self) -> list[dict]:
        running = [j for j in self.jobs.values() if j["status"] == "running"]
        locked = set()
        for job in running:
            locked |= set(job["files"])
        pending = [j for j in self.jobs.values() if j["status"] == "pending"
                   and j["id"] not in self.wave_members]
        pending.sort(key=lambda j: (-j.get("priority", 0), j["id"]))
        picked = []
        for job in pending:
            if len(running) + len(picked) >= self.hi:
                break
            if self.wave and self.wave_launched + len(picked) >= self.wave_size:
                break
            if set(job["files"]) & locked:
                continue
            picked.append(job)
            locked |= set(job["files"])
        return picked

    def _write_wave_report(self) -> None:
        members = [self.jobs[j] for j in sorted(self.wave_members)]
        status, fixed, blocked = self._stats()
        changed = self._changed_files()
        report = {
            "wave": self.wave_index,
            "time": now(),
            "jobs": [{"id": j["id"], "status": j["status"], "files": j["files"]} for j in members],
            "status": status, "fixed": fixed, "blocked": blocked,
            "changed_files": sorted(changed),
            "out_of_scope": sorted(x for x in (changed - self.baseline_changed) if not self._is_allowed(x)),
            "pending_decisions": [r["id"] for r in self.decisions.pending()],
            "gate": None,
        }
        if self.gate_cmd:
            self.log("运行门禁…")
            proc = subprocess.run(self.gate_cmd, shell=True, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace")
            report["gate"] = {"exit": proc.returncode, "tail": (proc.stdout or "")[-4000:]}
            if proc.returncode != 0:
                self.decisions.add("gate", f"波次 {self.wave_index} 门禁失败",
                                   context=(proc.stdout or "")[-800:],
                                   options="归因到文件后回退，或修门禁",
                                   wave=self.wave_index)
            self.log(f"门禁 exit={proc.returncode}")
        path = self.state_path.parent / f"wave-{self.wave_index:02d}-report.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        self.log(f"波次报告 {path.name}")

    def _probe_if_due(self, running: int) -> None:
        """闲置且没有任务在跑时，按间隔探测；通过才恢复派活。"""
        if running:
            return
        if time.monotonic() - self.last_probe < self.probe_interval:
            return
        self.last_probe = time.monotonic()
        ok, reason = probe.run_probe(self.probe_timeout, self.key)
        self.probe_info = {"time": now(), "ok": ok, "reason": reason}
        self.log(("心跳通过：" if ok else "心跳失败：") + reason)
        self._save()
        if ok:
            self.idle = False
            self.zero_outputs = 0
            self.log("心跳恢复，继续派活")

    def run(self) -> int:
        if self.dashboard_port:
            import dashboard
            dashboard.serve(self.dashboard_port, self.state_path)
            self.log(f"看板 http://127.0.0.1:{self.dashboard_port}/")
        self.log(f"调度 v2：wave={self.wave} size={self.wave_size} "
                 f"min={self.lo} max={self.hi} jobs={len(self.jobs)}")
        # 已有的 running 算入本波；历史 failed 记入决策台账
        for job_id, job in self.jobs.items():
            if job["status"] == "running":
                self.wave_members.add(job_id)
            elif job["status"] == "failed":
                self.decisions.add("job-failed", f"{job_id} 连续失败",
                                   context=f"目录 {job['dir']}",
                                   options="补跑 / 跳过 / 拆小任务",
                                   wave=self.wave_index)
        self.wave_launched = len(self.wave_members)
        while True:
            self._reap()
            running = sum(1 for j in self.jobs.values() if j["status"] == "running")
            if self.pause_file and self.pause_file.exists():
                self.paused = True
            if self.idle and not self.paused:
                self._probe_if_due(running)
            if not self.paused and not self.idle:
                picked = self._pick()
                for job in picked:
                    if self.dry_run:
                        self.log(f"[dry] 可启动 {job['id']}")
                    else:
                        self._launch(job)
                        self.wave_members.add(job["id"])
                        self.wave_launched += 1
            _status, fixed, blocked = self._stats()
            if self.ratio_alert and fixed + blocked >= 10 and blocked / (fixed + blocked) > 0.6:
                self._alert(f"blocked 比例 {blocked/(fixed+blocked):.0%} 超过 60%")
            changed = self._changed_files()
            out = sorted(x for x in (changed - self.baseline_changed) if not self._is_allowed(x))
            if out:
                self._alert("越界文件：" + "、".join(out[:5]))
            self._remind()
            running = sum(1 for j in self.jobs.values() if j["status"] == "running")
            pending = sum(1 for j in self.jobs.values() if j["status"] == "pending"
                          and j["id"] not in self.wave_members)
            if self.wave and running == 0 and (self.wave_launched >= self.wave_size or not pending):
                break
            if not self.wave and running == 0 and not pending:
                break
            if self.dry_run:
                break
            time.sleep(10)
        self._remind(force=True)
        if self.wave:
            self._write_wave_report()
        self.log("调度结束")
        return 0


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument("--min", dest="lo", type=int, default=8)
    parser.add_argument("--max", dest="hi", type=int, default=16)
    parser.add_argument("--wave", action="store_true")
    parser.add_argument("--wave-size", type=int, default=16)
    parser.add_argument("--gate-cmd", default=None)
    parser.add_argument("--remind-every", type=int, default=0)
    parser.add_argument("--remind-dir", type=Path, default=None)
    parser.add_argument("--alert-file", type=Path, default=None)
    parser.add_argument("--pause-file", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-ratio-alert", action="store_true")
    parser.add_argument("--dashboard-port", type=int, default=0)
    parser.add_argument("--runner", type=Path, default=RUNNER)
    parser.add_argument("--idle-probe", action="store_true",
                        help="闲置时先心跳探测，通过才派活；连续零产出自动进入闲置")
    parser.add_argument("--probe-interval", type=int, default=300,
                        help="心跳间隔秒数（默认 300）")
    parser.add_argument("--probe-timeout", type=int, default=180,
                        help="单次心跳超时秒数（默认 240）")
    args = parser.parse_args()
    args.log.parent.mkdir(parents=True, exist_ok=True)
    Scheduler(args.manifest, args.state, args.log, args.lo, args.hi,
              args.wave, args.wave_size, args.gate_cmd,
              args.remind_every, args.remind_dir, args.alert_file,
              args.pause_file, args.dry_run, not args.no_ratio_alert,
              args.dashboard_port, args.idle_probe, args.probe_interval,
              args.probe_timeout, args.runner).run()


if __name__ == "__main__":
    main()
