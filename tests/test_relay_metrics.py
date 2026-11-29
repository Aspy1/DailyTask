"""跑批指标：聚合、旧日志回退、并发建议、快照落盘。"""

import json
from datetime import datetime, timedelta

from scripts.agent_scheduler import relay_metrics as rm


def test_aggregate_speed_ttft_and_reconnect_share() -> None:
    records = [
        {"type": "turn", "duration_ms": 10_000, "ttft_ms": 1_000,
         "input_tokens": 100, "cached_input_tokens": 50, "output_tokens": 200},
        {"type": "turn", "duration_ms": 20_000, "ttft_ms": 3_000,
         "input_tokens": 100, "cached_input_tokens": 0, "output_tokens": 400},
        {"type": "reconnect", "reason": "Reconnecting... 1/5 (Concurrency limit exceeded)"},
        {"type": "reconnect", "reason": "Reconnecting... 1/5 (stream closed)"},
    ]
    data = rm.aggregate(records, window_seconds=60)
    assert data["output_tokens"] == 600
    assert data["decode_tps"] == 20.0
    assert data["ttft_ms"]["p50"] == 1000
    assert data["reconnects"]["count"] == 2
    assert data["reconnects"]["concurrency_limit"] == 1
    assert data["reconnects"]["limit_share"] == 0.5


def test_read_metrics_skips_bad_lines(tmp_path) -> None:
    (tmp_path / "relay-metrics.jsonl").write_text(
        '{"type":"turn","ts":1,"output_tokens":5}\nnot json\n{"type":"reconnect","ts":2}\n',
        encoding="utf-8")
    records = rm.read_metrics(tmp_path)
    assert [item["type"] for item in records] == ["turn", "reconnect"]


def test_read_raw_falls_back_to_jsonl(tmp_path) -> None:
    path = tmp_path / "round-01.jsonl"
    path.write_text("\n".join([
        '{"type":"turn.completed","usage":{"input_tokens":10,"cached_input_tokens":2,'
        '"output_tokens":30,"reasoning_output_tokens":5}}',
        '{"type":"error","message":"Reconnecting... 1/5 (Concurrency limit exceeded)"}',
    ]), encoding="utf-8")
    records = rm.read_raw(tmp_path, since_ms=0)
    assert len(records) == 2
    turn = next(item for item in records if item["type"] == "turn")
    assert turn["output_tokens"] == 30
    reconnect = next(item for item in records if item["type"] == "reconnect")
    assert "Concurrency limit" in reconnect["reason"]


def test_collect_recommends_lower_concurrency_on_limit_errors(monkeypatch, tmp_path) -> None:
    log_dir = tmp_path / "logs" / "job"
    log_dir.mkdir(parents=True)
    now_ms = int(datetime.now().timestamp() * 1000)
    lines = [json.dumps({"type": "turn", "ts": now_ms, "duration_ms": 1000,
                         "ttft_ms": 500, "output_tokens": 10}) for _ in range(3)]
    lines += [json.dumps({"type": "reconnect", "ts": now_ms,
                          "reason": "Concurrency limit exceeded"}) for _ in range(3)]
    (log_dir / "relay-metrics.jsonl").write_text("\n".join(lines), encoding="utf-8")
    monkeypatch.setattr(rm, "RELAY_ROOT", tmp_path / "logs")
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"jobs": {
        "w-1": {"status": "running", "dir": "job"},
        "w-2": {"status": "pending", "dir": "job2"},
    }}), encoding="utf-8")
    data = rm.collect(state, window_min=60)
    assert data["reconnects"]["concurrency_limit"] == 3
    assert data["advice"]["concurrency"] == 8
    assert data["speed"]["decode_tps"] == 10.0
    assert data["ttft"]["p50"] == 500


def test_job_stats_and_eta() -> None:
    now = datetime(2026, 11, 29, 22, 0, 0)
    jobs = {}
    for index in range(4):
        started = (now - timedelta(minutes=120 - index * 10)).strftime("%m-%d %H:%M:%S")
        finished = (now - timedelta(minutes=60 - index * 10)).strftime("%m-%d %H:%M:%S")
        jobs[f"w-{index}"] = {"status": "done", "started": started, "finished": finished}
    stats = rm.job_stats(jobs, now, window_min=60)
    assert stats["avg_job_minutes"] == 60.0
    assert stats["done_in_window"] == 4
    assert stats["done_in_3h"] == 4
    assert stats["rate_per_hour"] == 1.33


def test_write_snapshot_appends_and_updates_latest(tmp_path) -> None:
    data = {"time": "11-29 22:00:00", "speed": {"decode_tps": 1.0}}
    latest = rm.write_snapshot(data, tmp_path)
    assert json.loads(latest.read_text(encoding="utf-8"))["time"] == data["time"]
    rm.write_snapshot(data, tmp_path)
    daily = next(tmp_path.glob("status-*.jsonl"))
    assert len(daily.read_text(encoding="utf-8").splitlines()) == 2


def test_decode_tps_only_counts_turns_with_duration() -> None:
    records = [
        {"type": "turn", "output_tokens": 30, "duration_ms": None},
        {"type": "turn", "output_tokens": 5, "duration_ms": 1_000},
    ]
    data = rm.aggregate(records, window_seconds=60)
    assert data["decode_tps"] == 5.0
    assert data["wall_tps"] == 0.58


def test_decode_tps_subtracts_tool_time() -> None:
    records = [{"type": "turn", "output_tokens": 10, "duration_ms": 2_000, "tool_ms": 1_500}]
    data = rm.aggregate(records, window_seconds=60)
    assert data["decode_tps"] == 20.0
    assert data["model_seconds"] == 0.5


def test_advice_ignores_an_old_limit_burst() -> None:
    metrics = {"reconnects": {"count": 10, "concurrency_limit": 10,
                              "limit_recent_5m": 0, "limit_share": 1.0,
                              "per_hour": 10.0}}
    result = rm.advice(metrics, {}, {"running": 16, "pending": 50}, 60)
    assert result["concurrency"] == 16
    assert any("已恢复" in reason for reason in result["reasons"])


def test_advice_lowers_only_on_recent_limit_errors() -> None:
    metrics = {"reconnects": {"count": 10, "concurrency_limit": 10,
                              "limit_recent_5m": 3, "limit_share": 1.0,
                              "per_hour": 10.0}}
    result = rm.advice(metrics, {}, {"running": 16, "pending": 50}, 60)
    assert result["concurrency"] == 12
