# ruff: noqa: ANN202
"""跑批运行指标：token 速度、首字延迟、重连、ETA 与并发建议。

数据来源：
- `relay-logs/<job>/relay-metrics.jsonl`（新）：每个 turn 的耗时/首字/token + 重连；
- `relay-logs/<job>/round-NN.jsonl`（旧）：只能回退统计 token 与重连，没有时延。

用法：
    python relay_metrics.py --once
    python relay_metrics.py --watch --interval 60
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(r"D:\ClaudeCoding\星驰docker")
RELAY_ROOT = ROOT / "relay-logs"
WORKSPACE = ROOT / "workspace" / "日程规划"
STATE_DIR = WORKSPACE / "复盘记录" / "调度"
METRICS_DIR = STATE_DIR / "metrics"
CONCURRENCY_LIMIT = "Concurrency limit"
RECONNECT_RE = re.compile(r"Reconnecting\.\.\. (\d+)/(\d+)")
REASON_RE = re.compile(r"Reconnecting\.\.\. \d+/\d+ \((.*)\)\"")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def log_dir_for(job_dir: str) -> Path:
    return RELAY_ROOT / job_dir.replace("/", "-").replace("\\", "-").strip("-")


def read_metrics(log_dir: Path) -> list[dict]:
    """读新的 relay-metrics.jsonl；坏行直接跳过。"""
    path = log_dir / "relay-metrics.jsonl"
    if not path.exists():
        return []
    records = []
    try:
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def read_raw(log_dir: Path, since_ms: int) -> list[dict]:
    """旧日志回退：只有 token 与重连，时间用文件 mtime 近似。"""
    records: list[dict] = []
    for path in sorted(log_dir.glob("round-*.jsonl")):
        try:
            mtime_ms = int(path.stat().st_mtime * 1000)
        except OSError:
            continue
        if mtime_ms < since_ms:
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if '"type":"turn.completed"' in line:
                try:
                    usage = json.loads(line).get("usage") or {}
                except json.JSONDecodeError:
                    continue
                records.append({
                    "type": "turn", "ts": mtime_ms, "approx": True,
                    "duration_ms": None, "ttft_ms": None,
                    "input_tokens": int(usage.get("input_tokens", 0) or 0),
                    "cached_input_tokens": int(usage.get("cached_input_tokens", 0) or 0),
                    "output_tokens": int(usage.get("output_tokens", 0) or 0),
                    "reasoning_output_tokens": int(usage.get("reasoning_output_tokens", 0) or 0),
                })
            elif '"type":"error"' in line and "Reconnecting" in line:
                try:
                    message = str(json.loads(line).get("message", ""))
                except json.JSONDecodeError:
                    message = line
                match = REASON_RE.search(message)
                attempt = RECONNECT_RE.search(message)
                records.append({
                    "type": "reconnect", "ts": mtime_ms, "approx": True,
                    "attempt": int(attempt.group(1)) if attempt else 0,
                    "reason": match.group(1) if match else message[:160],
                })
    return records


def _percentile(values: list[float], ratio: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * ratio)))
    return ordered[index]


def aggregate(records: list[dict], window_seconds: int) -> dict:
    turns = [r for r in records if r.get("type") == "turn"]
    reconnects = [r for r in records if r.get("type") == "reconnect"]
    output_tokens = sum(int(r.get("output_tokens", 0) or 0) for r in turns)
    input_tokens = sum(int(r.get("input_tokens", 0) or 0) for r in turns)
    cached_tokens = sum(int(r.get("cached_input_tokens", 0) or 0) for r in turns)
    timed = [r for r in turns
             if r.get("duration_ms") is not None and int(r["duration_ms"]) > 0]
    model_seconds = 0.0
    model_tokens = 0
    for item in timed:
        model_ms = int(item["duration_ms"]) - int(item.get("tool_ms") or 0)
        if model_ms > 0:
            model_seconds += model_ms / 1000
            model_tokens += int(item.get("output_tokens", 0) or 0)
    firsts = [r for r in records if r.get("type") == "first_token"]
    ttfts = [r["ttft_ms"] for r in firsts
             if r.get("ttft_ms") is not None and r["ttft_ms"] >= 0]
    if not ttfts:
        ttfts = [r["ttft_ms"] for r in turns
                 if r.get("ttft_ms") is not None and r["ttft_ms"] >= 0]
    decode_seconds = model_seconds
    reasons = Counter()
    for item in reconnects:
        reason = str(item.get("reason") or "未知")
        key = CONCURRENCY_LIMIT if CONCURRENCY_LIMIT in reason else reason[:80]
        reasons[key] += 1
    limit_count = sum(1 for item in reconnects if CONCURRENCY_LIMIT in str(item.get("reason", "")))
    return {
        "turns": len(turns),
        "turn_starts": sum(1 for r in records if r.get("type") == "turn_start"),
        "output_tokens": output_tokens,
        "input_tokens": input_tokens,
        "cached_input_tokens": cached_tokens,
        "decode_tps": round(model_tokens / decode_seconds, 1) if decode_seconds else None,
        "wall_tps": round(output_tokens / window_seconds, 2) if window_seconds else None,
        "ttft_ms": {"p50": _percentile(ttfts, 0.5), "p90": _percentile(ttfts, 0.9),
                    "count": len(ttfts)},
        "model_seconds": round(model_seconds, 1),
        "reconnects": {
            "count": len(reconnects),
            "per_100_turns": round(len(reconnects) / len(turns) * 100, 1) if turns else None,
            "per_hour": round(len(reconnects) / (window_seconds / 3600), 2) if window_seconds else None,
            "concurrency_limit": limit_count,
            "limit_share": round(limit_count / len(reconnects), 3) if reconnects else 0.0,
            "top": [{"reason": reason, "count": count}
                    for reason, count in reasons.most_common(5)],
        },
        "approx": any(r.get("approx") for r in records),
    }


def _parse_stamp(value: str, now: datetime) -> datetime | None:
    if not value:
        return None
    try:
        stamp = datetime.strptime(f"{now.year}-{value}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return stamp.replace(year=now.year - 1) if stamp > now else stamp


def job_stats(jobs: dict[str, dict], now: datetime, window_min: int) -> dict:
    completed = []
    for job in jobs.values():
        if job.get("status") != "done":
            continue
        started = _parse_stamp(job.get("started", ""), now)
        finished = _parse_stamp(job.get("finished", ""), now)
        if started and finished and finished >= started:
            completed.append((finished, (finished - started).total_seconds() / 60))
    recent = [minutes for finished, minutes in completed
              if finished >= now - timedelta(minutes=max(window_min * 3, 180))]
    avg_min = sum(recent) / len(recent) if recent else None
    done_window = sum(1 for finished, _minutes in completed
                      if finished >= now - timedelta(minutes=window_min))
    # 完成率用 3 小时窗口：单小时太抖，重试也会让单次时长失真
    rate_minutes = max(window_min, 180)
    done_rate = sum(1 for finished, _minutes in completed
                    if finished >= now - timedelta(minutes=rate_minutes))
    rate = done_rate / (rate_minutes / 60)
    return {"avg_job_minutes": round(avg_min, 1) if avg_min else None,
            "done_in_window": done_window,
            "done_in_3h": done_rate,
            "rate_per_hour": round(rate, 2)}


def advice(metrics: dict, stats: dict, counts: dict, window_min: int) -> dict:
    running = counts.get("running", 0)
    pending = counts.get("pending", 0)
    reconnects = metrics["reconnects"]
    limit_count = reconnects["concurrency_limit"]
    limit_recent = reconnects.get("limit_recent_5m", limit_count)
    per_hour = reconnects["per_hour"] or 0
    suggested = running
    reasons: list[str] = []
    if limit_recent >= 3:
        suggested = max(8, running - 4)
        reasons.append(f"最近 5 分钟并发上限重连 {limit_recent} 次，降到 {suggested}")
    elif limit_recent >= 1:
        reasons.append(f"最近 5 分钟并发上限重连 {limit_recent} 次，先观察不调整")
    elif limit_count:
        reasons.append(f"并发上限重连已恢复（窗口内 {limit_count} 次），维持 {running}")
    elif reconnects["count"] == 0 and pending > running * 3:
        suggested = min(20, running + 2)
        reasons.append(f"窗口内零重连、排队 {pending}，可试加到 {suggested}")
    elif reconnects["count"]:
        reasons.append(f"上游中断 {per_hour:g} 次/小时，未见并发上限；维持 {running}，不因抖动降并发")
    else:
        reasons.append(f"窗口内零重连，维持 {running}")

    avg_min = stats.get("avg_job_minutes")
    rate = stats.get("rate_per_hour")
    eta_min = None
    if rate and stats.get("done_in_3h", 0) >= 2:
        # 完成速率比“最后一次尝试耗时”可靠：重试会让单次时长严重偏低
        eta_min = round(pending / rate * 60)
    elif avg_min and running:
        eta_min = round(pending * avg_min / running)
    hours = None
    if eta_min is not None:
        hours = round(eta_min / 60 * 2) / 2          # 最近 0.5 小时
    unattended = round((hours or 0) + 0.5, 1) if hours is not None else None
    return {"concurrency": suggested, "reasons": reasons,
            "eta_minutes": eta_min, "unattended_hours": unattended,
            "checkpoint_minutes": 30 if (eta_min or 0) > 90 else 60}


def run_totals(jobs: dict[str, dict]) -> dict:
    """本次跑批累计（只统计已接入 relay-metrics 的轮次，不扫旧 JSONL）。"""
    records: list[dict] = []
    for job in jobs.values():
        records.extend(read_metrics(log_dir_for(job.get("dir", ""))))
    turns = [r for r in records if r.get("type") == "turn"]
    reconnects = [r for r in records if r.get("type") == "reconnect"]
    stamps = [int(r["ts"]) for r in records if r.get("ts")]
    return {
        "turns": len(turns),
        "output_tokens": sum(int(r.get("output_tokens", 0) or 0) for r in turns),
        "input_tokens": sum(int(r.get("input_tokens", 0) or 0) for r in turns),
        "reconnects": len(reconnects),
        "concurrency_limit": sum(1 for r in reconnects
                                 if CONCURRENCY_LIMIT in str(r.get("reason", ""))),
        "since": datetime.fromtimestamp(min(stamps) / 1000).strftime("%m-%d %H:%M") if stamps else None,
    }


def collect(state_path: Path, window_min: int = 60, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    state = _read_json(state_path, {}) or {}
    jobs = state.get("jobs", {})
    counts = {"pending": 0, "running": 0, "done": 0, "failed": 0}
    for job in jobs.values():
        status = job.get("status", "pending")
        counts[status] = counts.get(status, 0) + 1
    since_ms = int((now - timedelta(minutes=window_min)).timestamp() * 1000)
    records: list[dict] = []
    for job in jobs.values():
        log_dir = log_dir_for(job.get("dir", ""))
        if not log_dir.exists():
            continue
        fresh = any(path.stat().st_mtime * 1000 >= since_ms
                    for path in log_dir.glob("*.jsonl")) if _safe_list(log_dir) else False
        if not fresh and job.get("status") != "running":
            continue
        found = read_metrics(log_dir)
        if found:
            records.extend(r for r in found if int(r.get("ts", 0) or 0) >= since_ms)
        else:
            records.extend(read_raw(log_dir, since_ms))
    metrics = aggregate(records, window_min * 60)
    recent_ms = int((now - timedelta(minutes=5)).timestamp() * 1000)
    metrics["reconnects"]["limit_recent_5m"] = sum(
        1 for item in records
        if item.get("type") == "reconnect"
        and CONCURRENCY_LIMIT in str(item.get("reason", ""))
        and int(item.get("ts", 0) or 0) >= recent_ms)
    stats = job_stats(jobs, now, window_min)
    result = {"time": now.strftime("%m-%d %H:%M:%S"), "window_min": window_min,
              "state": state_path.name, "counts": counts, "tokens": {
                  "output": metrics["output_tokens"], "input": metrics["input_tokens"],
                  "cached_input": metrics["cached_input_tokens"]},
              "speed": {"decode_tps": metrics["decode_tps"], "wall_tps": metrics["wall_tps"]},
              "ttft": metrics["ttft_ms"], "model_seconds": metrics["model_seconds"],
              "reconnects": metrics["reconnects"],
              "turns": metrics["turns"], "turn_starts": metrics["turn_starts"],
              "approx": metrics["approx"], "run": run_totals(jobs),
              "jobs": stats}
    result["advice"] = advice(metrics, stats, counts, window_min)
    return result


def _safe_list(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def write_snapshot(data: dict, metrics_dir: Path = METRICS_DIR) -> Path:
    metrics_dir.mkdir(parents=True, exist_ok=True)
    latest = metrics_dir / "status-latest.json"
    latest.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    daily = metrics_dir / f"status-{datetime.now():%Y%m%d}.jsonl"
    with daily.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(data, ensure_ascii=False) + "\n")
    return latest


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=STATE_DIR / "state-wave8.json")
    parser.add_argument("--window", type=int, default=60, help="统计窗口（分钟）")
    parser.add_argument("--interval", type=int, default=60, help="watch 采样间隔（秒）")
    parser.add_argument("--once", action="store_true", help="只采一次")
    parser.add_argument("--watch", action="store_true", help="常驻采样")
    args = parser.parse_args(argv)
    while True:
        data = collect(args.state, args.window)
        path = write_snapshot(data)
        print(f"[{data['time']}] {path.name} 输出 {data['speed']['decode_tps']} tok/s "
              f"首字 {data['ttft']['p50']}ms 重连 {data['reconnects']['count']} "
              f"ETA {data['advice']['eta_minutes']}min")
        if args.once or not args.watch:
            return 0
        time.sleep(max(10, args.interval))


if __name__ == "__main__":
    sys.exit(main())
