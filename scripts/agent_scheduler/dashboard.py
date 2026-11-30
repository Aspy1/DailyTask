# ruff: noqa: ANN002, ANN202
"""并发调度看板：只读 state / 结果.csv / 决策台账 / 波次报告，起一个本地网页。

单独运行：
    python dashboard.py --state state-wave3.json --port 8765

调度器加 `--dashboard-port 8765` 会自动在后台线程拉起同一块看板。
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import json
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WORKSPACE = Path(r"D:\ClaudeCoding\星驰docker\workspace\日程规划")
STATE_DIR = WORKSPACE / "复盘记录" / "调度"


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _result_counts(job_dir: Path) -> dict[str, int]:
    counts = {"fixed": 0, "blocked": 0, "skip": 0, "other": 0}
    path = WORKSPACE / job_dir / "结果.csv"
    if not path.exists():
        return counts
    try:
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return counts
    for line in lines[1:]:
        if not line.strip():
            continue
        status = line.split(",", 1)[1].strip().split(",", 1)[0] if "," in line else ""
        counts[status if status in counts else "other"] += 1
    return counts


def _last_progress(job_dir: Path) -> str:
    path = WORKSPACE / job_dir / "接力" / "交接.md"
    if not path.exists():
        return ""
    try:
        lines = [line.strip() for line in path.read_text(
            encoding="utf-8", errors="replace").splitlines() if line.strip()]
    except OSError:
        return ""
    for line in reversed(lines):
        if line not in {"DONE", "# 交接文档"}:
            return line[:120]
    return ""


def _elapsed(started: str) -> str:
    if not started:
        return ""
    now = datetime.now()
    try:
        # 带上年份再解析：不带年份的格式在 3.14 会报 DeprecationWarning
        start = datetime.strptime(f"{now.year}-{started}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    if start > now:
        # 跨年：日志是 12-31，当前已是 1 月
        start = start.replace(year=now.year - 1)
    minutes = int((now - start).total_seconds() // 60)
    return f"{minutes} 分钟" if minutes < 60 else f"{minutes // 60} 小时 {minutes % 60} 分"


def collect(state_path: Path) -> dict:
    state = _read_json(state_path, {}) or {}
    jobs = state.get("jobs", {})
    counts = {"pending": 0, "running": 0, "done": 0, "failed": 0}
    totals = {"fixed": 0, "blocked": 0, "skip": 0}
    running, pending = [], []
    for job_id, job in jobs.items():
        status = job.get("status", "pending")
        counts[status] = counts.get(status, 0) + 1
        if status == "running":
            row = _result_counts(Path(job["dir"]))
            running.append({
                "id": job_id,
                "files": job.get("files", []),
                "started": job.get("started", ""),
                "elapsed": _elapsed(job.get("started", "")),
                "fixed": row["fixed"],
                "blocked": row["blocked"],
                "progress": _last_progress(Path(job["dir"])),
            })
        elif status == "pending":
            pending.append(job_id)
        for key in totals:
            totals[key] += _result_counts(Path(job["dir"]))[key]
    ledger = []
    ledger_path = state_path.parent / "决策台账.csv"
    if ledger_path.exists():
        for row in csv.DictReader(ledger_path.open(encoding="utf-8-sig")):
            if row.get("status") == "pending":
                ledger.append({"id": row["id"], "kind": row["kind"],
                               "question": row["question"][:120]})
    waves = []
    for path in sorted(state_path.parent.glob("wave-*-report.json")):
        data = _read_json(path, {})
        if data:
            waves.append({"wave": data.get("wave"), "fixed": data.get("fixed", 0),
                          "blocked": data.get("blocked", 0),
                          "gate": (data.get("gate") or {}).get("exit")})
    metrics = _read_json(state_path.parent / "metrics" / "status-latest.json", None)
    return {"time": datetime.now().strftime("%m-%d %H:%M:%S"),
            "state": state_path.name, "counts": counts, "totals": totals,
            "running": sorted(running, key=lambda item: item["id"]),
            "pending": sorted(pending)[:12], "pending_total": len(pending),
            "ledger": ledger, "waves": waves, "metrics": metrics,
            "idle": bool(state.get("idle")), "probe": state.get("probe") or {}}


def _metric_html(metrics: dict | None) -> str:
    if not metrics:
        return ("<h2>运行指标</h2><div class='muted'>还没有采样"
                "（先运行 <code>relay_metrics.py --watch</code>）</div>")
    speed = metrics.get("speed") or {}
    ttft = metrics.get("ttft") or {}
    reconnects = metrics.get("reconnects") or {}
    advice = metrics.get("advice") or {}
    p50 = ttft.get("p50")
    p90 = ttft.get("p90")
    eta = advice.get("eta_minutes")
    reasons = "".join(f"<div class='muted'>· {item}</div>" for item in advice.get("reasons", []))
    top = "".join(
        f"<tr><td>{item['reason']}</td><td>{item['count']}</td></tr>"
        for item in (reconnects.get("top") or [])[:5])
    return f"""<h2>运行指标 <span class="pill">窗口 {metrics.get('window_min', '?')} 分钟</span></h2>
<div class="cards">
<div class="card"><div class="n">{speed.get('decode_tps') if speed.get('decode_tps') is not None else '—'}</div><div class="k">输出 tok/s（模型）</div></div>
<div class="card"><div class="n">{speed.get('wall_tps') if speed.get('wall_tps') is not None else '—'}</div><div class="k">输出 tok/s（含工具）</div></div>
<div class="card"><div class="n">{f'{p50 / 1000:.1f}s' if p50 is not None else '—'}</div><div class="k">首字 P50 · P90 {f'{p90 / 1000:.1f}s' if p90 is not None else '—'}</div></div>
<div class="card"><div class="n">{reconnects.get('count', 0)}</div><div class="k">重连 · {reconnects.get('per_hour', '—')}/小时</div></div>
<div class="card"><div class="n">{eta if eta is not None else '—'}</div><div class="k">预计剩余（分钟）</div></div>
</div>
<div class="card" style="margin-bottom:14px"><b>建议并发 {advice.get('concurrency', '—')}</b>
· 挂机 {advice.get('unattended_hours', '—')} 小时 · 每 {advice.get('checkpoint_minutes', '—')} 分钟检查点
{reasons}</div>
<div class="sub" style="margin-bottom:10px">本次累计：{(metrics.get('run') or {}).get('turns', 0)} turn · {(metrics.get('run') or {}).get('output_tokens', 0)} 输出 token · 重连 {(metrics.get('run') or {}).get('reconnects', 0)}（并发上限 {(metrics.get('run') or {}).get('concurrency_limit', 0)}）</div>
<table><tr><th>重连原因</th><th>次数</th></tr>{top or "<tr><td colspan=2 class='muted'>窗口内没有重连</td></tr>"}</table>"""


def _idle_html(data: dict) -> str:
    if not data.get("idle"):
        return ""
    probe = data.get("probe") or {}
    reason = probe.get("reason") or "等待首次探测"
    when = probe.get("time") or "—"
    return ("<div class='card' style='margin:12px 0'><b>闲置探测中</b> · 上次 "
            f"{when} · {reason}</div>")


def _html(data: dict) -> str:
    running_rows = "".join(
        f"<tr><td>{r['id']}</td><td>{r['elapsed']}</td>"
        f"<td>{len(r['files'])}</td><td>{r['fixed']}/{r['blocked']}</td>"
        f"<td class='muted'>{''.join('<div>' + f + '</div>' for f in r['files'][:4])}</td>"
        f"<td class='muted'>{r['progress']}</td></tr>" for r in data["running"])
    ledger_rows = "".join(
        f"<tr><td>{row['id']}</td><td>{row['kind']}</td><td>{row['question']}</td></tr>"
        for row in data["ledger"]) or "<tr><td colspan=3 class='muted'>没有待决策项</td></tr>"
    wave_rows = "".join(
        f"<tr><td>{w['wave']}</td><td>{w['fixed']}</td><td>{w['blocked']}</td>"
        f"<td>{'—' if w['gate'] is None else w['gate']}</td></tr>" for w in data["waves"])
    pending_text = "、".join(data["pending"]) or "—"
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="10">
<title>调度看板</title><style>
:root{{color-scheme:dark}}
body{{margin:0;background:#101318;color:#e6e9ef;font:14px/1.5 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}
.wrap{{max-width:1100px;margin:0 auto;padding:24px}}
h1{{font-size:18px;margin:0 0 4px}} .sub{{color:#8b93a1;font-size:12px}}
.cards{{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin:18px 0}}
.card{{background:#181d25;border:1px solid #232a35;border-radius:10px;padding:12px 14px}}
.card .n{{font-size:26px;font-weight:650}} .card .k{{color:#8b93a1;font-size:12px}}
table{{width:100%;border-collapse:collapse;background:#181d25;border:1px solid #232a35;border-radius:10px;overflow:hidden}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid #232a35;vertical-align:top}}
th{{color:#8b93a1;font-weight:500;font-size:12px}}
h2{{font-size:14px;margin:22px 0 8px;color:#c8cfdb}} .muted{{color:#8b93a1;font-size:12px}}
.pill{{display:inline-block;padding:1px 8px;border-radius:999px;background:#1f2a3a;color:#9db8e8;font-size:12px}}
</style></head><body><div class="wrap">
<h1>调度看板 <span class="pill">{data['state']}</span></h1>
<div class="sub">更新于 {data['time']} · 每 10 秒刷新 · 只读</div>
{_idle_html(data)}
<div class="cards">
<div class="card"><div class="n">{data['counts']['running']}</div><div class="k">并行中</div></div>
<div class="card"><div class="n">{data['counts']['pending']}</div><div class="k">排队</div></div>
<div class="card"><div class="n">{data['counts']['done']}</div><div class="k">已完成 job</div></div>
<div class="card"><div class="n">{data['totals']['fixed']}</div><div class="k">fixed</div></div>
<div class="card"><div class="n">{data['totals']['blocked']}</div><div class="k">blocked</div></div>
</div>
{_metric_html(data['metrics'])}
<h2>并行任务（{len(data['running'])}）</h2>
<table><tr><th>job</th><th>已运行</th><th>文件</th><th>fixed/blocked</th><th>文件清单</th><th>最后进度</th></tr>
{running_rows or "<tr><td colspan=6 class='muted'>当前没有运行中的 job</td></tr>"}</table>
<h2>排队（{data['pending_total']}）</h2>
<div class="muted">{pending_text}</div>
<h2>待决策（{len(data['ledger'])}）</h2>
<table><tr><th>id</th><th>类型</th><th>问题</th></tr>{ledger_rows}</table>
<h2>波次记录</h2>
<table><tr><th>波次</th><th>fixed</th><th>blocked</th><th>门禁</th></tr>{wave_rows}</table>
</div></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    state_path = STATE_DIR / "state.json"

    def do_GET(self) -> None:
        data = collect(self.state_path)
        if self.path.startswith("/api.json"):
            body = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
            kind = "application/json; charset=utf-8"
        else:
            body = _html(data).encode("utf-8")
            kind = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        return


def serve(port: int = 8765, state_path: Path | None = None) -> ThreadingHTTPServer:
    _Handler.state_path = state_path or (STATE_DIR / "state.json")
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, default=STATE_DIR / "state.json")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    serve(args.port, args.state)
    print(f"看板：http://127.0.0.1:{args.port}/  （Ctrl+C 停止）")
    with contextlib.suppress(KeyboardInterrupt):
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    main()
