"""心跳探测的判定逻辑：命令输出 + 模型回复三者缺一不可。"""

import json

from scripts.agent_scheduler import probe


def _line(item: dict) -> str:
    return json.dumps({"type": "item.completed", "item": item}, ensure_ascii=False)


def test_probe_passes_only_when_model_sees_tool_output(tmp_path) -> None:
    path = tmp_path / "round-01.jsonl"
    path.write_text("\n".join([
        _line({"type": "command_execution", "command": "pwd", "aggregated_output": "/workspace\n"}),
        _line({"type": "command_execution", "command": "echo CODEX_PROBE_OK",
               "aggregated_output": "CODEX_PROBE_OK\n"}),
        _line({"type": "agent_message", "text": "/workspace\nCODEX_PROBE_OK"}),
    ]), encoding="utf-8")
    ok, reason = probe.parse_probe_log(path)
    assert ok, reason


def test_probe_fails_when_model_claims_no_output(tmp_path) -> None:
    path = tmp_path / "round-01.jsonl"
    path.write_text("\n".join([
        _line({"type": "command_execution", "command": "pwd", "aggregated_output": "/workspace\n"}),
        _line({"type": "command_execution", "command": "echo CODEX_PROBE_OK",
               "aggregated_output": "CODEX_PROBE_OK\n"}),
        _line({"type": "agent_message", "text": "命令没有返回结果"}),
    ]), encoding="utf-8")
    ok, reason = probe.parse_probe_log(path)
    assert not ok
    assert "模型回复" in reason


def test_probe_fails_without_log(tmp_path) -> None:
    ok, reason = probe.parse_probe_log(tmp_path / "missing.jsonl")
    assert not ok and "round-01" in reason
