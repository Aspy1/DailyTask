# ruff: noqa: PLR0913
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-018 / A04-0065 (host verification required)."""

from types import MethodType, SimpleNamespace
from unittest.mock import Mock, call

import pytest

from src.ui.panels import inventory_panel


@pytest.mark.parametrize("method,argument,changes", [
    ("_quick_update", {"ignore_low_stock": True}, {"ignore_low_stock": True}),
    ("_set_location", "home", {"location": "home"}),
])
@pytest.mark.parametrize("updated,saved,expected_calls", [
    (False, False, ["update_item", "warning"]),
    (True, False, ["update_item", "save", "warning"]),
    (True, True, ["update_item", "save", "emit", "refresh"]),
])
def test_inventory_changes_require_update_and_save_receipts(
        sandbox, monkeypatch, method, argument, changes, updated, saved, expected_calls) -> None:
    events = Mock()
    events.update_item.return_value = updated
    events.save.return_value = saved
    dm = SimpleNamespace(inventory=events, data_changed=SimpleNamespace(emit=events.emit))
    panel = SimpleNamespace(_dm=dm, _refresh=events.refresh)
    panel._quick_update = MethodType(inventory_panel.InventoryPanel._quick_update, panel)
    monkeypatch.setattr(inventory_panel.QMessageBox, "warning", events.warning)

    getattr(inventory_panel.InventoryPanel, method)(panel, "item_1", argument)

    assert events.update_item.call_args == call("item_1", changes)
    assert [event[0] for event in events.mock_calls] == expected_calls
    if not (updated and saved):
        assert events.warning.call_args.args[1:] == (
            inventory_panel.tr("panel.inventory.msg_save_failed_title"),
            inventory_panel.tr("panel.inventory.msg_save_failed"),
        )
