"""P1：ai_verify 的读取有效性、删除/扣减/财务验收边界。"""

import json
from pathlib import Path

import pytest

from src.services import ai_verify


def _cmd(action: str) -> str:
    return f"python scripts/actions.py {action}"


def _write(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_non_object_root_is_not_treated_as_empty_data(tmp_path) -> None:
    path = tmp_path / "inventory.json"
    _write(path, [1, 2, 3])
    assert ai_verify._read_path(path) == {}


def test_delete_item_requires_a_valid_read(tmp_path) -> None:
    path = tmp_path / "inventory.json"
    path.write_text("not json", encoding="utf-8")

    state, detail = ai_verify.check(
        _cmd("delete_item --id i_001"), {"exists": True}, "OK i_001", tmp_path)

    assert state == ai_verify.UNVERIFIED
    assert "读不到" in detail


def test_delete_item_still_verifies_a_real_delete(tmp_path, sandbox) -> None:
    _write(tmp_path / "inventory.json", {"items": [{"id": "i_002"}]})

    state, _detail = ai_verify.check(
        _cmd("delete_item --id i_001"), {"exists": True}, "OK i_001", tmp_path)

    assert state == ai_verify.VERIFIED


def test_delete_expense_requires_a_valid_read(tmp_path) -> None:
    (tmp_path / "expenses.json").write_text("[]", encoding="utf-8")

    state, _detail = ai_verify.check(
        _cmd("delete_expense --id r_001"), {"exists": True}, "OK r_001", tmp_path)

    assert state == ai_verify.UNVERIFIED


def test_consume_rejects_bad_amount_and_unreadable_file(tmp_path) -> None:
    _write(tmp_path / "inventory.json", {
        "items": [{"id": "i_001", "remaining_doses": 3}]})

    bad, _ = ai_verify.check(
        _cmd("consume --id i_001 --amount true"), {"remaining_doses": 3}, "OK i_001", tmp_path)
    assert bad == ai_verify.UNVERIFIED

    (tmp_path / "inventory.json").write_text("not json", encoding="utf-8")
    unreadable, _ = ai_verify.check(
        _cmd("consume --id i_001 --amount 1"), {"remaining_doses": 3}, "OK i_001", tmp_path)
    assert unreadable == ai_verify.UNVERIFIED


def test_consume_verifies_exact_decrement(tmp_path) -> None:
    _write(tmp_path / "inventory.json", {
        "items": [{"id": "i_001", "remaining_doses": 2}]})

    state, _detail = ai_verify.check(
        _cmd("consume --id i_001 --amount 1"), {"remaining_doses": 3}, "OK i_001", tmp_path)

    assert state == ai_verify.VERIFIED


def test_finance_requires_a_compared_field(tmp_path) -> None:
    _write(tmp_path / "expenses.json", {"finance": {"balance": 0}})

    empty, _ = ai_verify.check(
        _cmd("finance_set"), {}, "OK", tmp_path)
    assert empty == ai_verify.UNVERIFIED

    missing, _ = ai_verify.check(
        _cmd("finance_set --balance 0"), {}, "OK", tmp_path)
    assert missing == ai_verify.VERIFIED

    nan, _ = ai_verify.check(
        _cmd("finance_set --balance nan"), {}, "OK", tmp_path)
    assert nan == ai_verify.UNVERIFIED


def test_finance_reports_missing_field_instead_of_zero_default(tmp_path) -> None:
    _write(tmp_path / "expenses.json", {"finance": {}})

    state, _detail = ai_verify.check(
        _cmd("finance_set --balance 0"), {}, "OK", tmp_path)

    assert state == ai_verify.MISMATCH


@pytest.mark.parametrize("result", ["OKAY", "ok", "ERROR"])
def test_only_exact_ok_prefix_is_success(tmp_path, result: str) -> None:
    state, _detail = ai_verify.check(
        _cmd("add_item --name x"), {}, result, tmp_path)
    assert state == ai_verify.FAILED


def test_verifier_exception_becomes_unverified(tmp_path, monkeypatch) -> None:
    def boom(_before: dict, _args: dict, _data_dir: Path) -> tuple[str, str]:
        raise RuntimeError("verifier crashed")

    _write(tmp_path / "inventory.json", {"items": []})
    monkeypatch.setitem(ai_verify._CHECKS, "add_item", boom)

    state, detail = ai_verify.check(
        _cmd("add_item --name x"), {"count": 0}, "OK i_001", tmp_path)

    assert state == ai_verify.UNVERIFIED
    assert "异常" in detail


def test_label_failure_falls_back_to_args(tmp_path, monkeypatch) -> None:
    def boom(_args: dict, _data_dir: Path) -> str:
        raise RuntimeError("label crashed")

    monkeypatch.setitem(ai_verify._LABELERS, "add_item", boom)

    assert ai_verify.label_of(_cmd("add_item --name 纸巾"), tmp_path) == "纸巾"


def test_complete_plan_rejects_string_false_and_negative_index(tmp_path) -> None:
    _write(tmp_path / "daily_logs.json", {"plans": {
        "2026-12-01": [{"title": "x", "done": "false"}]}})

    state, _ = ai_verify.check(
        _cmd("complete_plan --date 2026-12-01 --index 0"), {"done": False}, "OK", tmp_path)
    assert state == ai_verify.MISMATCH

    negative, _ = ai_verify.check(
        _cmd("complete_plan --date 2026-12-01 --index -1"), {"done": False}, "OK", tmp_path)
    assert negative == ai_verify.MISMATCH


def test_add_location_normalizes_existing_values(tmp_path) -> None:
    _write(tmp_path / "inventory.json", {"locations": [" 家 "]})

    state, _detail = ai_verify.check(
        _cmd("add_location --name 家"), {"locations": ["家"]}, "OK", tmp_path)

    assert state == ai_verify.NOOP
