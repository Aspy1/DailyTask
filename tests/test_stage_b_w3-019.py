# ruff: noqa: ANN201, ANN202
"""w3-019 plan readback regressions; execution awaits the host environment."""

import json
import shlex

import pytest

from src.services import ai_verify

DAY = "2026-11-02"


def _write_plans(sandbox, plans):
    (sandbox / "daily_logs.json").write_text(
        json.dumps({"_version": 4, "logs": {}, "plans": {DAY: plans}}),
        encoding="utf-8",
    )


def _replace_command(plans):
    return (f"python scripts/actions.py replace_plans --date {DAY} --plans "
            + shlex.quote(json.dumps(plans)))


@pytest.mark.parametrize("contents", [
    None,
    b"{",
    b"\xff",
    b"[]",
    b'{"plans": []}',
    b'{"plans": {"2026-11-02": null}}',
    b'{"plans": {"2026-11-02": [null]}}',
])
def test_replace_empty_target_requires_readable_plan_data(sandbox, contents):
    if contents is not None:
        (sandbox / "daily_logs.json").write_bytes(contents)

    verdict = ai_verify.check_ex(
        _replace_command([]), {"titles": []}, "OK replace_plans", sandbox,
    )

    assert verdict.state == ai_verify.UNVERIFIED, verdict.detail
    assert verdict.checked == 0 and verdict.fields == ()


def test_replace_read_error_does_not_claim_field_coverage(sandbox):
    (sandbox / "daily_logs.json").mkdir()

    verdict = ai_verify.check_ex(
        _replace_command([{"title": "review"}]),
        {"titles": []}, "OK replace_plans", sandbox,
    )

    assert verdict.state == ai_verify.UNVERIFIED, verdict.detail
    assert (verdict.checked, verdict.total, verdict.fields) == (0, 1, ())


@pytest.mark.parametrize("payload", [
    {"plans": {DAY: []}},
    {"plans": {}},
])
def test_replace_empty_target_accepts_readable_empty_day(sandbox, payload):
    (sandbox / "daily_logs.json").write_text(json.dumps(payload), encoding="utf-8")

    verdict = ai_verify.check_ex(
        _replace_command([]), {"titles": []}, "OK replace_plans", sandbox,
    )

    assert verdict.state == ai_verify.VERIFIED, verdict.detail


@pytest.mark.parametrize("stored, expected", [
    ({"title": "review"}, ai_verify.MISMATCH),
    ({"title": "review", "note": None}, ai_verify.VERIFIED),
])
def test_replace_explicit_null_requires_field_presence(sandbox, stored, expected):
    _write_plans(sandbox, [stored])
    command = _replace_command([{"title": "review", "note": None}])

    verdict = ai_verify.check_ex(command, {"titles": []}, "OK replace_plans", sandbox)

    assert verdict.state == expected, verdict.detail
    assert verdict.fields == ("note", "title")
    assert "note" in verdict.detail


def test_replace_checks_later_fields_and_plans_after_first_mismatch(sandbox):
    wanted = [
        {"title": "review", "time_slot": 2, "note": "wanted"},
        {"title": "practice", "course_name": "Math"},
    ]
    _write_plans(sandbox, [
        {"title": "wrong", "time_slot": 1, "note": "wrong"},
        {"title": "other", "course_name": "Physics"},
    ])

    verdict = ai_verify.check_ex(
        _replace_command(wanted), {"titles": []}, "OK replace_plans", sandbox,
    )

    assert verdict.state == ai_verify.MISMATCH, verdict.detail
    assert verdict.checked == verdict.total == 4
    assert verdict.fields == ("course_name", "note", "time_slot", "title")
    for field in verdict.fields:
        assert f"{field}:" in verdict.detail
    assert "第 2 条" in verdict.detail


def test_replace_count_mismatch_still_checks_submitted_fields(sandbox):
    _write_plans(sandbox, [])

    verdict = ai_verify.check_ex(
        _replace_command([{"title": "review", "note": None}]),
        {"titles": []}, "OK replace_plans", sandbox,
    )

    assert verdict.state == ai_verify.MISMATCH, verdict.detail
    assert "title:" in verdict.detail and "note:" in verdict.detail


def test_replace_success_reports_checked_fields_and_ignores_omitted_fields(sandbox):
    _write_plans(sandbox, [{"title": "review", "time_slot": 2, "note": "stored"}])

    verdict = ai_verify.check_ex(
        _replace_command([{"title": "review", "time_slot": 2}]),
        {"titles": []}, "OK replace_plans", sandbox,
    )

    assert verdict.state == ai_verify.VERIFIED, verdict.detail
    assert verdict.fields == ("time_slot", "title")
    assert "逐字段核对" in verdict.detail
    assert "time_slot" in verdict.detail and "title" in verdict.detail
    assert "note" not in verdict.detail


def _delete_command(index=0):
    return f"python scripts/actions.py delete_plan --date {DAY} --index {index}"


@pytest.mark.parametrize("field, first, second", [
    ("time_slot", 1, 2),
    ("note", "first", "second"),
    ("done", False, True),
])
def test_delete_rejects_wrong_plan_with_same_title(sandbox, field, first, second):
    original = [{"title": "review", field: first}, {"title": "review", field: second}]
    _write_plans(sandbox, original)
    command = _delete_command()
    before = ai_verify.observe(command, sandbox)
    _write_plans(sandbox, original[:1])

    state, detail = ai_verify.check(command, before, "OK delete_plan", sandbox)

    assert state == ai_verify.MISMATCH, detail


@pytest.mark.parametrize("index", [0, 1])
def test_delete_accepts_correct_plan_and_preserves_snapshot(sandbox, index):
    original = [
        {"title": "review", "time_slot": 1, "done": False},
        {"title": "review", "time_slot": 2, "done": True},
    ]
    _write_plans(sandbox, original)
    command = _delete_command(index)
    before = ai_verify.observe(command, sandbox)
    _write_plans(sandbox, original[:index] + original[index + 1:])

    state, detail = ai_verify.check(command, before, "OK delete_plan", sandbox)

    assert state == ai_verify.VERIFIED, detail
    assert before["plans"] == original
    assert before["titles"] == ["review", "review"]


@pytest.mark.parametrize("before", [
    {}, {"titles": []}, {"titles": ["review"]}, {"plans": None}, {"plans": [None]},
])
def test_delete_missing_or_invalid_snapshot_is_unverified(sandbox, before):
    _write_plans(sandbox, [])

    state, detail = ai_verify.check(_delete_command(), before, "OK delete_plan", sandbox)

    assert state == ai_verify.UNVERIFIED, detail


def test_delete_failed_observation_cannot_become_noop(sandbox):
    command = _delete_command()
    before = ai_verify.observe(command, sandbox)
    _write_plans(sandbox, [])

    state, detail = ai_verify.check(command, before, "OK delete_plan", sandbox)

    assert before == {}
    assert state == ai_verify.UNVERIFIED, detail


@pytest.mark.parametrize("contents", [None, b"{", b"[]"])
@pytest.mark.parametrize("original", [[], [{"title": "review"}]])
def test_delete_requires_readback_even_for_last_plan_or_noop(sandbox, original, contents):
    _write_plans(sandbox, original)
    command = _delete_command()
    before = ai_verify.observe(command, sandbox)
    path = sandbox / "daily_logs.json"
    if contents is None:
        path.unlink()
    else:
        path.write_bytes(contents)

    verdict = ai_verify.check_ex(command, before, "OK delete_plan", sandbox)

    assert verdict.state == ai_verify.UNVERIFIED, verdict.detail
    assert verdict.checked == 0 and verdict.fields == ()


def test_delete_last_plan_accepts_removed_day_key(sandbox):
    _write_plans(sandbox, [{"title": "review"}])
    command = _delete_command()
    before = ai_verify.observe(command, sandbox)
    (sandbox / "daily_logs.json").write_text(json.dumps({"plans": {}}), encoding="utf-8")

    state, detail = ai_verify.check(command, before, "OK delete_plan", sandbox)

    assert state == ai_verify.VERIFIED, detail


@pytest.mark.parametrize("changed, expected", [
    (False, ai_verify.NOOP),
    (True, ai_verify.MISMATCH),
])
def test_delete_out_of_range_needs_unchanged_readable_state(sandbox, changed, expected):
    _write_plans(sandbox, [])
    command = _delete_command()
    before = ai_verify.observe(command, sandbox)
    if changed:
        _write_plans(sandbox, [{"title": "unexpected"}])

    state, detail = ai_verify.check(command, before, "OK delete_plan", sandbox)

    assert state == expected, detail
