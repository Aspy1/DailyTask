# ruff: noqa: ANN201, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for the fix-005 Hermes receipt boundary."""

import json
import subprocess

import pytest

from scripts.hermes_plugin.tools import BridgeClient


@pytest.fixture
def client(sandbox):
    return BridgeClient(sandbox, sandbox / "python.exe", sandbox / "isolated-data", None)


def _decode(client, action, payload):
    completed = subprocess.CompletedProcess(
        [], 0, json.dumps({"action": action, **payload}), "",
    )
    return json.loads(client._decode_result(action, completed))


@pytest.mark.parametrize(("action", "payload"), [
    ("context", {"ok": True}),
    ("context", {"ok": True, "data": None}),
    ("context", {"ok": True, "data": []}),
    ("context", {"ok": True, "data": "context"}),
    ("context", {"ok": False}),
    ("complete_task", {"ok": False}),
    ("complete_task", {"ok": False, "message": None}),
    ("complete_task", {"ok": False, "message": []}),
    ("complete_task", {"ok": False, "message": "  "}),
    ("context", {"ok": True, "data": {}, "uncertain": True, "retry_safe": False}),
    ("complete_task", {"ok": True, "verification": "verified",
                       "uncertain": True, "retry_safe": False}),
])
def test_incomplete_or_contradictory_receipts_are_rejected(client, action, payload) -> None:
    result = _decode(client, action, payload)
    assert result["ok"] is False
    assert result["error"] == "bridge_output_invalid"
    assert result["uncertain"] is (action != "context")
    assert result["retry_safe"] is (action == "context")


@pytest.mark.parametrize("action", ["context", "complete_task"])
@pytest.mark.parametrize("ok", [False, True])
@pytest.mark.parametrize("flags", [
    {"uncertain": True, "retry_safe": True},
    {"uncertain": True},
    {"uncertain": "false", "retry_safe": False},
    {"uncertain": 0, "retry_safe": False},
    {"uncertain": False, "retry_safe": "false"},
    {"uncertain": False, "retry_safe": 1},
])
def test_invalid_outcome_flags_are_rejected(client, action, ok, flags) -> None:
    payload = {"ok": ok, "data": {}, "message": "Receipt",
               "verification": "verified", **flags}
    result = _decode(client, action, payload)
    assert result["ok"] is False
    assert result["error"] == "bridge_output_invalid"
    assert result["uncertain"] is (action != "context")
    assert result["retry_safe"] is (action == "context")


@pytest.mark.parametrize(("action", "payload"), [
    ("context", {"ok": True, "data": {}}),
    ("context", {"ok": True, "data": {"tasks": []}}),
    ("complete_task", {"ok": True, "verification": "verified"}),
    ("complete_task", {"ok": True, "verification": "verified_noop"}),
    ("complete_task", {"ok": True, "verification": "verified",
                       "uncertain": False, "retry_safe": False}),
    ("context", {"ok": False, "message": "Invalid query", "retry_safe": False}),
    ("complete_task", {"ok": False, "message": "Unknown task"}),
    ("complete_task", {"ok": False, "message": "Query before retrying",
                       "uncertain": True, "retry_safe": False}),
])
def test_valid_receipts_preserve_the_original_payload(client, action, payload) -> None:
    assert _decode(client, action, payload) == {"action": action, **payload}
