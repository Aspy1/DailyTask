# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-042 study target regressions; await host environment verification."""

import json

import pytest

from src.models.study import MAX_MINUTES
from src.services import ai_verify, ai_verify_study


def _write_target(sandbox, target="2027-12-25", goal=300) -> None:
    (sandbox / "study.json").write_text(json.dumps({
        "target_date": target, "daily_goal_minutes": goal,
    }), encoding="utf-8")


@pytest.mark.parametrize("goal", [
    "bad", "", "0", "-1", str(MAX_MINUTES + 1), "1.5", True,
    float("inf"), None,
])
def test_target_rejects_invalid_goal_or_preserves_omission(sandbox, goal) -> None:
    _write_target(sandbox)
    status, _ = ai_verify_study._check_study_set_target(
        {"target": "2026-12-25", "goal": 300},
        {"date": "2027-12-25", "daily_goal": goal}, sandbox,
    )
    assert status == (ai_verify.VERIFIED if goal is None else ai_verify.UNVERIFIED)


@pytest.mark.parametrize("target", [
    None, "", "bad", "2026-02-30", "1999-12-31", "2101-01-01",
])
def test_target_rejects_invalid_or_out_of_range_date(sandbox, target) -> None:
    _write_target(sandbox, target=target)
    assert ai_verify_study._check_study_set_target(
        {"target": "2026-12-25", "goal": 300}, {"date": target}, sandbox,
    )[0] == ai_verify.UNVERIFIED


@pytest.mark.parametrize("suffix", ["", " --daily-goal 300"])
def test_target_existing_state_is_noop(sandbox, suffix) -> None:
    _write_target(sandbox)
    command = "python scripts/actions.py study_set_target --date 2027-12-25" + suffix
    before = ai_verify.observe(command, sandbox)
    assert ai_verify.check(command, before, "OK study_set_target", sandbox)[0] == ai_verify.NOOP


@pytest.mark.parametrize("before", [
    {"target": "2026-12-25", "goal": 300},
    {"target": "2027-12-25", "goal": 120},
])
def test_target_date_or_goal_change_is_verified(sandbox, before) -> None:
    _write_target(sandbox)
    assert ai_verify_study._check_study_set_target(
        before, {"date": "2027-12-25", "daily_goal": "300"}, sandbox,
    )[0] == ai_verify.VERIFIED


def test_target_omitted_goal_checks_only_requested_date(sandbox) -> None:
    _write_target(sandbox)
    assert ai_verify_study._check_study_set_target(
        {"target": "2027-12-25", "goal": 120}, {"date": "2027-12-25"}, sandbox,
    )[0] == ai_verify.NOOP


def test_target_timestamp_matches_command_date_normalization(sandbox) -> None:
    _write_target(sandbox)
    assert ai_verify_study._check_study_set_target(
        {"target": "2026-12-25", "goal": 300},
        {"date": " 2027-12-25T12:30:00 "}, sandbox,
    )[0] == ai_verify.VERIFIED


@pytest.mark.parametrize("target, goal", [("2026-12-25", 300), ("2027-12-25", 120)])
def test_target_date_or_goal_mismatch_is_reported(sandbox, target, goal) -> None:
    _write_target(sandbox, target, goal)
    assert ai_verify_study._check_study_set_target(
        {"target": "2026-12-25", "goal": 120},
        {"date": "2027-12-25", "daily_goal": "300"}, sandbox,
    )[0] == ai_verify.MISMATCH


@pytest.mark.parametrize("goal", [None, "bad", True, float("inf")])
def test_target_corrupt_stored_goal_is_unverified(sandbox, goal) -> None:
    _write_target(sandbox, goal=goal)
    assert ai_verify_study._check_study_set_target(
        {"target": "2026-12-25", "goal": 300},
        {"date": "2027-12-25", "daily_goal": "300"}, sandbox,
    )[0] == ai_verify.UNVERIFIED
