# ruff: noqa: ANN201
"""w3-015 regressions; project tests await host environment verification."""

import json
import logging
from copy import deepcopy
from unittest.mock import Mock

import pytest

from src.models.course_rules import is_active_week
from src.services import hermes_gateway


@pytest.mark.parametrize("state", ["running", "degraded"])
@pytest.mark.parametrize("failure", [OSError("native query failed"), PermissionError("access denied")])
def test_gateway_native_query_failure_is_offline_with_diagnostic(sandbox, monkeypatch, caplog, state, failure):
    (sandbox / "gateway_state.json").write_text(json.dumps({
        "pid": 123, "start_time": 100, "gateway_state": state,
    }), encoding="utf-8")
    probe = Mock(side_effect=failure)
    monkeypatch.setattr(hermes_gateway, "_running_process_birth", probe)
    with caplog.at_level(logging.WARNING, logger=hermes_gateway.__name__):
        assert hermes_gateway.gateway_online(sandbox) is False
    probe.assert_called_once_with(123)
    assert any(record.exc_info and record.exc_info[1] is failure for record in caplog.records)


@pytest.mark.parametrize("state", ["running", "degraded"])
@pytest.mark.parametrize("birth,expected", [(100, True), (101, False), (None, False)])
def test_gateway_serving_state_still_requires_matching_process(sandbox, monkeypatch, state, birth, expected):
    (sandbox / "gateway_state.json").write_text(json.dumps({
        "pid": 123, "start_time": 100, "gateway_state": state,
    }), encoding="utf-8")
    probe = Mock(return_value=birth)
    monkeypatch.setattr(hermes_gateway, "_running_process_birth", probe)
    assert hermes_gateway.gateway_online(sandbox) is expected
    probe.assert_called_once_with(123)


@pytest.mark.parametrize("payload", [
    "{", "[]", "null", "x" * (hermes_gateway._MAX_STATE_BYTES + 1),
    '{"pid": 123, "start_time": 100, "gateway_state": "starting"}',
    '{"pid": true, "start_time": 100, "gateway_state": "running"}',
    '{"pid": 0, "start_time": 100, "gateway_state": "running"}',
    '{"pid": 4294967296, "start_time": 100, "gateway_state": "running"}',
    '{"pid": 123, "start_time": true, "gateway_state": "degraded"}',
], ids=["brace", "empty_list", "null", "oversize", "starting",
        "bool_pid", "zero_pid", "big_pid", "bool_time"])
def test_gateway_bad_state_does_not_query_native_process(sandbox, monkeypatch, payload):
    (sandbox / "gateway_state.json").write_text(payload, encoding="utf-8")
    probe = Mock(return_value=100)
    monkeypatch.setattr(hermes_gateway, "_running_process_birth", probe)
    assert hermes_gateway.gateway_online(sandbox) is False
    probe.assert_not_called()


def test_gateway_missing_state_does_not_query_native_process(sandbox, monkeypatch):
    probe = Mock(return_value=100)
    monkeypatch.setattr(hermes_gateway, "_running_process_birth", probe)
    assert hermes_gateway.gateway_online(sandbox) is False
    probe.assert_not_called()


@pytest.mark.parametrize("course", [{}, {"weeks": None}, {"weeks": {}}])
@pytest.mark.parametrize("week", [1, 20, 21])
def test_wholly_unspecified_week_ranges_keep_legacy_behavior(course, week):
    before = deepcopy(course)
    assert is_active_week(course, week) is True
    assert course == before


@pytest.mark.parametrize("weeks,week,expected", [
    ({"start": 2, "end": 4}, 1, False),
    ({"start": 2, "end": 4}, 2, True),
    ({"start": 2, "end": 4}, 4, True),
    ({"start": 2, "end": 4}, 5, False),
    ({"start": " 2 ", "end": "4"}, 2, True),
    ({"start": 2.0, "end": 4.0}, 4, True),
    ({"start": 1, "end": 1}, 1, True),
    ({"start": 21, "end": 25}, 25, True),
])
def test_explicit_week_ranges_remain_closed_and_do_not_mutate_input(weeks, week, expected):
    course = {"weeks": weeks}
    before = deepcopy(course)
    assert is_active_week(course, week) is expected
    assert course == before


@pytest.mark.parametrize("weeks", [[], [1], "bad", "", 0, 1, False])
def test_week_ranges_reject_explicit_non_objects(weeks):
    with pytest.raises(ValueError, match="weeks"):
        is_active_week({"weeks": weeks}, 2)


@pytest.mark.parametrize("endpoint", ["start", "end"])
@pytest.mark.parametrize("value", [
    0, -1, None, True, False, "bad", 1.5, [], {},
    float("inf"), float("-inf"), float("nan"),
])
def test_week_ranges_reject_invalid_endpoints_with_field_diagnostic(endpoint, value):
    weeks = {"start": 1, "end": 4, endpoint: value}
    with pytest.raises(ValueError, match="weeks"):
        is_active_week({"weeks": weeks}, 2)


@pytest.mark.parametrize("weeks", [{"start": 1}, {"end": 4}, {"start": 3, "end": 2}])
def test_week_ranges_reject_partial_or_reversed_intervals(weeks):
    with pytest.raises(ValueError, match="weeks"):
        is_active_week({"weeks": weeks}, 2)
