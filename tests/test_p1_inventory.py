"""P1：库存数量/单位/扣减的输入边界与原子性。"""

from datetime import date

import pytest

from src.models.inventory import (
    InventoryModel,
    apply_consume,
    next_item_id,
    runs_out_date,
    worn_since_date,
)


def _model(tmp_path) -> InventoryModel:
    return InventoryModel(tmp_path / "inventory.json")


def test_remaining_doses_rejects_bool_and_bad_capacity() -> None:
    assert InventoryModel.remaining_doses(
        {"remaining_doses": True, "quantity": 2, "doses_per_unit": "24"}) == 48
    assert InventoryModel.remaining_doses(
        {"quantity": 2, "doses_per_unit": 0}) == 2
    assert InventoryModel.remaining_doses(
        {"quantity": -3, "doses_per_unit": 24}) == 0


def test_stock_target_uses_the_same_unit_as_quantity() -> None:
    item = {"quantity": 0, "remaining_doses": 23, "doses_per_unit": 24,
            "stock_target": 6}

    assert InventoryModel._quantity_status(item) == "不足"


def test_apply_consume_rejects_non_positive_amounts() -> None:
    item = {"remaining_doses": 10, "quantity": 1, "doses_per_unit": 10}

    for bad in (0, -1, 1.5, True, "x"):
        with pytest.raises(ValueError):
            apply_consume(item, bad)

    assert item["remaining_doses"] == 10


def test_consume_preserves_manual_status(tmp_path) -> None:
    model = _model(tmp_path)
    iid = model.add_item({"name": "药", "quantity": 2, "doses_per_unit": 10,
                          "status": "不足", "remaining_doses": 20})

    assert model.consume_doses(iid, 1) == 19
    assert model.items[0]["status"] == "不足"
    assert model.items[0]["status_locked"] is True


def test_consume_tolerates_records_without_id(tmp_path) -> None:
    model = _model(tmp_path)
    model._data["items"] = [{"name": "坏记录"}, {"id": "i_002", "remaining_doses": 5}]

    assert model.consume_doses("i_002", 1) == 4


def test_capacity_only_update_keeps_loose_doses(tmp_path) -> None:
    model = _model(tmp_path)
    iid = model.add_item({"name": "抽纸", "quantity": 0, "doses_per_unit": 24})
    model.items[0]["remaining_doses"] = 23
    model.sync_units(model.items[0])

    assert model.update_item(iid, {"doses_per_unit": 12}) is True
    item = model.items[0]
    assert item["remaining_doses"] == 23
    assert item["quantity"] == 1


def test_invalid_quantity_update_is_rejected_atomically(tmp_path) -> None:
    model = _model(tmp_path)
    iid = model.add_item({"name": "纸巾", "quantity": 2})
    before = dict(model.items[0])

    assert model.update_item(iid, {"quantity": -1}) is False
    assert model.items[0] == before
    assert model.update_item(iid, {"quantity": 1.5}) is False


def test_add_item_copies_nested_fields(tmp_path) -> None:
    model = _model(tmp_path)
    payload = {"name": "笔", "tags": ["文具"], "instances": [{"tags": ["A"]}]}
    model.add_item(payload)

    payload["tags"].append("被外部修改")
    payload["instances"][0]["tags"].append("被外部修改")

    assert model.items[0]["tags"] == ["文具"]
    assert model.items[0]["instances"] == [{"tags": ["A"]}]


def test_empty_status_is_not_locked(tmp_path) -> None:
    model = _model(tmp_path)
    iid = model.add_item({"name": "水", "quantity": 1, "status": " "})

    assert model.items[0]["status"] != " "
    assert model.update_item(iid, {"quantity": 2}) is True


def test_all_tags_ignores_bad_shapes(tmp_path) -> None:
    model = _model(tmp_path)
    model._data["items"] = [
        {"tags": [" 文具 ", "文具", ""]},
        {"tags": "单个"},
        {"tags": None},
        {"tags": [1, ["x"], "数码"]},
    ]

    assert model.all_tags == ["单个", "数码", "文具"]


def test_next_item_id_calibrates_to_existing_maximum() -> None:
    items = [{"id": "i_005"}, {"id": "i_002"}]

    assert next_item_id({"item_seq": 1}, items) == "i_006"
    assert next_item_id({"item_seq": True}, items) == "i_006"
    assert next_item_id({"item_seq": -1}, items) == "i_006"


def test_negative_days_are_rejected() -> None:
    with pytest.raises(ValueError):
        runs_out_date(-1, date(2026, 1, 1))
    with pytest.raises(ValueError):
        worn_since_date(-1, date(2026, 1, 1))
