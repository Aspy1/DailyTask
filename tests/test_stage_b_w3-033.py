# ruff: noqa: ANN201
"""Inventory verification regressions for w3-033; host verification required."""

import pytest

from src.models.inventory import runs_out_date
from src.services import ai_verify_inventory as verify


@pytest.fixture
def inventory_item(monkeypatch):
    item = {"id": "i_001", "location": "desk", "quantity": 2,
            "remaining_doses": 2, "doses_per_unit": 1, "unit": "box"}
    monkeypatch.setattr(verify, "_read", lambda *_args: {"items": [item]})
    return item


def test_missing_field_does_not_match_explicit_null():
    assert verify._mismatches({}, {"notes": None}, set()) == ["notes"]
    assert verify._mismatches({"notes": None}, {"notes": None}, set()) == []


@pytest.mark.parametrize("had_membership,state", [
    (True, verify.VERIFIED), (False, verify.NOOP),
])
def test_location_receipt_covers_membership_removal(
        sandbox, inventory_item, had_membership, state):
    if had_membership:
        inventory_item["membership"] = {"username": "example"}
    args = {"id": "i_001", "location": "desk", "membership": "{}"}
    before = verify.observe_update_item(args, sandbox)
    inventory_item.pop("membership", None)

    actual, detail = verify.check_update_item(before, args, sandbox)

    assert actual == state
    assert "membership" in detail
    assert "location" in detail


@pytest.mark.parametrize("quantity,state", [(1, verify.VERIFIED), (2, verify.NOOP)])
def test_quantity_receipt_includes_unit(sandbox, inventory_item, quantity, state):
    args = {"id": "i_001", "quantity": str(quantity)}
    before = verify.observe_update_item(args, sandbox)
    inventory_item.update(quantity=quantity, remaining_doses=quantity)

    actual, detail = verify.check_update_item(before, args, sandbox)

    assert actual == state
    assert "box" in detail
    assert str(quantity) in detail


def test_quantity_mismatch_includes_unit(sandbox, inventory_item):
    state, detail = verify.check_update_item(
        {}, {"id": "i_001", "quantity": "1"}, sandbox)
    assert state == verify.MISMATCH
    assert "box" in detail
    assert "2" in detail and "1" in detail


@pytest.mark.parametrize("field,raw", [
    ("instances", "{"), ("instances", "{}"),
    ("membership", "{"), ("membership", "[]"),
])
def test_bad_json_preserves_valid_fields(field, raw):
    expected, removed, errors = verify._expected_item_updates(
        {"notes": "keep", field: raw}, {})
    assert expected == {"notes": "keep"}
    assert removed == set()
    assert set(errors) == {field}


def test_bad_instances_does_not_hide_membership_removal():
    expected, removed, errors = verify._expected_item_updates(
        {"instances": "{", "membership": "{}", "notes": "keep"}, {})
    assert expected == {"notes": "keep"}
    assert removed == {"membership"}
    assert set(errors) == {"instances"}


def test_both_bad_json_fields_are_reported():
    expected, removed, errors = verify._expected_item_updates(
        {"instances": "{", "membership": "{"}, {})
    assert expected == {}
    assert removed == set()
    assert set(errors) == {"instances", "membership"}


def test_bad_membership_does_not_hide_valid_instances():
    expected, removed, errors = verify._expected_item_updates(
        {"instances": "[]", "membership": "{"}, {})
    assert expected == {"instances": []}
    assert removed == set()
    assert set(errors) == {"membership"}


def test_bad_json_receipt_identifies_partial_verification(sandbox, inventory_item):
    args = {"id": "i_001", "location": "desk", "instances": "{"}
    before = verify.observe_update_item(args, sandbox)

    state, detail = verify.check_update_item(before, args, sandbox)

    assert "location" in before["fields"]
    assert state == verify.UNVERIFIED
    assert "instances" in detail
    assert "location" in detail


def test_partial_json_error_does_not_hide_valid_field_mismatch(sandbox, inventory_item):
    state, detail = verify.check_update_item(
        {}, {"id": "i_001", "location": "elsewhere", "instances": "{"}, sandbox)
    assert state == verify.MISMATCH
    assert "elsewhere" in detail


@pytest.mark.parametrize("field,raw", [
    ("quantity", "bad"), ("min_qty", "bad"), ("min_doses", "bad"),
    ("doses_per_unit", "bad"), ("stock_target", "bad"),
    ("due_day", "bad"), ("installments", "bad"),
    ("runs_out_months", "bad"), ("worn_days", "bad"),
    ("remind_before", "bad"), ("amount", "bad"),
    ("amount", "NaN"), ("amount", "Inf"),
    ("quantity", None), ("quantity", float("inf")),
    ("runs_out_months", "999999999999"), ("worn_days", "999999999999"),
])
def test_bad_number_does_not_break_observer(sandbox, inventory_item, field, raw):
    args = {"id": "i_001", "notes": "keep", field: raw}
    before = verify.observe_update_item(args, sandbox)
    inventory_item["notes"] = "keep"

    state, detail = verify.check_update_item(before, args, sandbox)

    assert "notes" in before["fields"]
    assert state == verify.UNVERIFIED
    assert field in detail
    assert "notes" in detail


def test_invalid_quantity_does_not_invent_remaining_doses():
    expected, _removed, errors = verify._expected_item_updates(
        {"quantity": "bad", "doses_per_unit": "2"}, {"quantity": 5})
    assert expected == {"doses_per_unit": 2}
    assert set(errors) == {"quantity"}


def test_invalid_quantity_basis_is_reported(sandbox, inventory_item):
    inventory_item["doses_per_unit"] = "bad"
    args = {"id": "i_001", "quantity": "3"}
    before = verify.observe_update_item(args, sandbox)
    inventory_item["quantity"] = 3

    state, detail = verify.check_update_item(before, args, sandbox)

    assert state == verify.UNVERIFIED
    assert "remaining_doses" in detail


def test_months_take_precedence_over_explicit_runs_out_date():
    expected, removed, errors = verify._expected_item_updates(
        {"runs_out": "2001-01-01", "runs_out_months": "2"}, {})
    assert expected == {"runs_out_on": runs_out_date(2)}
    assert removed == set()
    assert errors == {}


def test_valid_numeric_fields_keep_their_types():
    expected, removed, errors = verify._expected_item_updates(
        {"quantity": "3", "doses_per_unit": "4", "amount": "20.5"}, {})
    assert expected == {"quantity": 3, "doses_per_unit": 4,
                        "remaining_doses": 12, "amount": 20.5}
    assert removed == set()
    assert errors == {}
