# ruff: noqa: ANN201, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-011 habit panel failures."""

from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.i18n.loader import tr
from src.models.habit import HabitModel
from src.ui.panels import habit_panel
from src.ui.panels.habit_panel import HabitPanel, _HabitCard


@pytest.mark.parametrize("days", [None, True, 1, 3.7, "123", {1: True}])
def test_weekly_tag_rejects_invalid_containers(days) -> None:
    assert _HabitCard._weekly_tag_text({"days": days}) == tr("panel.habit.weekly_prefix")


def test_weekly_tag_filters_booleans_and_keeps_sorted_unique_days() -> None:
    result = _HabitCard._weekly_tag_text({"days": [True, False, 8, None, "2", 3, 1, 3]})
    assert result == (tr("panel.habit.weekly_prefix")
                      + tr("panel.habit.day_mon") + tr("panel.habit.day_wed"))


@pytest.fixture
def habit_panel_state(sandbox, monkeypatch):
    model = HabitModel(sandbox / "habits.json")
    model.add_habit({"id": "h1", "name": "Walk"})
    panel = SimpleNamespace(
        _dm=SimpleNamespace(habits=model, data_changed=SimpleNamespace(emit=Mock())),
        _refresh=Mock(),
    )
    warning = Mock()
    monkeypatch.setattr(habit_panel.QMessageBox, "warning", warning)
    return panel, model, warning


@pytest.mark.parametrize("previous", [None, "2026-01-01"])
def test_postpone_save_failure_restores_state(habit_panel_state, monkeypatch, previous) -> None:
    panel, model, warning = habit_panel_state
    habit = model.habits[0]
    habit["postpone_until"] = previous
    before = habit.copy()
    save = Mock(return_value=False)
    monkeypatch.setattr(model, "save", save)

    HabitPanel._postpone_habit(panel, "h1")

    assert model.habits[0] == before
    save.assert_called_once_with()
    panel._dm.data_changed.emit.assert_not_called()
    panel._refresh.assert_not_called()
    warning.assert_called_once()


def test_postpone_missing_target_does_not_save(habit_panel_state, monkeypatch) -> None:
    panel, model, _warning = habit_panel_state
    model.delete_habit("h1")
    save = Mock()
    monkeypatch.setattr(model, "save", save)

    HabitPanel._postpone_habit(panel, "h1")

    assert model.habits == []
    save.assert_not_called()
    panel._dm.data_changed.emit.assert_not_called()
    panel._refresh.assert_not_called()


def test_postpone_publishes_only_after_save(habit_panel_state, monkeypatch) -> None:
    panel, model, warning = habit_panel_state
    calls = Mock()
    calls.save.return_value = True
    monkeypatch.setattr(model, "save", calls.save)
    panel._dm.data_changed.emit = calls.emit
    panel._refresh = calls.refresh
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    HabitPanel._postpone_habit(panel, "h1")

    assert model.habits[0]["postpone_until"] == tomorrow
    assert [entry[0] for entry in calls.mock_calls] == ["save", "emit", "refresh"]
    calls.emit.assert_called_once_with("habit")
    warning.assert_not_called()


@pytest.fixture
def habit_edit_dialog(habit_panel_state, monkeypatch):
    dialog = SimpleNamespace(
        result_data={"name": "Run", "schedule": {"type": "weekly", "days": [1, 3]}},
        exec=Mock(side_effect=[1, 0]),
    )
    factory = Mock(return_value=dialog)
    monkeypatch.setattr(habit_panel, "HabitDialog", factory)
    return dialog, factory


def test_edit_missing_target_does_not_open_dialog(
    habit_panel_state, habit_edit_dialog, monkeypatch,
) -> None:
    panel, model, warning = habit_panel_state
    _dialog, factory = habit_edit_dialog
    model.delete_habit("h1")
    save = Mock()
    monkeypatch.setattr(model, "save", save)

    HabitPanel._edit_habit(panel, "h1")

    assert model.habits == []
    factory.assert_not_called()
    save.assert_not_called()
    panel._dm.data_changed.emit.assert_not_called()
    panel._refresh.assert_not_called()
    warning.assert_not_called()


def test_edit_target_deleted_in_dialog_does_not_save(
    habit_panel_state, habit_edit_dialog, monkeypatch,
) -> None:
    panel, model, warning = habit_panel_state
    dialog, factory = habit_edit_dialog
    responses = iter([1, 0])

    def run_dialog():
        model.delete_habit("h1")
        return next(responses)

    dialog.exec.side_effect = run_dialog
    save = Mock()
    monkeypatch.setattr(model, "save", save)

    HabitPanel._edit_habit(panel, "h1")

    assert model.habits == []
    assert dialog.exec.call_count == 2
    assert dialog.result_data["name"] == "Run"
    factory.assert_called_once()
    save.assert_not_called()
    panel._dm.data_changed.emit.assert_not_called()
    panel._refresh.assert_not_called()
    warning.assert_called_once_with(
        panel, tr("common.save_failed_title"), tr("common.msg_save_failed"),
    )


def test_edit_failed_update_keeps_dialog_input_without_saving(
    habit_panel_state, habit_edit_dialog, monkeypatch,
) -> None:
    panel, model, warning = habit_panel_state
    dialog, factory = habit_edit_dialog
    before = model.habits[0].copy()
    update = Mock(return_value=False)
    save = Mock()
    monkeypatch.setattr(model, "update_habit", update)
    monkeypatch.setattr(model, "save", save)

    HabitPanel._edit_habit(panel, "h1")

    assert model.habits[0] == before
    assert dialog.exec.call_count == 2
    assert dialog.result_data["name"] == "Run"
    factory.assert_called_once()
    update.assert_called_once_with("h1", dialog.result_data)
    save.assert_not_called()
    panel._dm.data_changed.emit.assert_not_called()
    panel._refresh.assert_not_called()
    warning.assert_called_once()


def test_edit_save_failure_restores_state_and_keeps_dialog_input(
    habit_panel_state, habit_edit_dialog, monkeypatch,
) -> None:
    panel, model, warning = habit_panel_state
    dialog, factory = habit_edit_dialog
    habit = model.habits[0]
    before = habit.copy()
    save = Mock(return_value=False)
    monkeypatch.setattr(model, "save", save)

    HabitPanel._edit_habit(panel, "h1")

    assert model.habits[0] is habit
    assert model.habits[0] == before
    assert dialog.exec.call_count == 2
    assert dialog.result_data["name"] == "Run"
    factory.assert_called_once()
    save.assert_called_once_with()
    panel._dm.data_changed.emit.assert_not_called()
    panel._refresh.assert_not_called()
    warning.assert_called_once()


@pytest.mark.parametrize("save_results", [[True], [False, True]])
def test_edit_publishes_only_after_successful_save(
    habit_panel_state, habit_edit_dialog, monkeypatch, save_results,
) -> None:
    panel, model, warning = habit_panel_state
    dialog, factory = habit_edit_dialog
    before = model.habits[0].copy()
    responses = iter([1] * len(save_results))

    def run_dialog():
        assert model.habits[0] == before
        return next(responses)

    dialog.exec.side_effect = run_dialog
    calls = Mock()
    calls.save.side_effect = save_results
    monkeypatch.setattr(model, "save", calls.save)
    panel._dm.data_changed.emit = calls.emit
    panel._refresh = calls.refresh

    HabitPanel._edit_habit(panel, "h1")

    assert model.habits[0]["name"] == "Run"
    assert model.habits[0]["schedule"] == dialog.result_data["schedule"]
    assert dialog.exec.call_count == len(save_results)
    assert [entry[0] for entry in calls.mock_calls] == [
        *(["save"] * len(save_results)), "emit", "refresh",
    ]
    factory.assert_called_once()
    calls.emit.assert_called_once_with("habit")
    assert warning.call_count == len(save_results) - 1


def test_edit_cancel_does_not_update_or_save(
    habit_panel_state, habit_edit_dialog, monkeypatch,
) -> None:
    panel, model, warning = habit_panel_state
    dialog, _factory = habit_edit_dialog
    dialog.exec.side_effect = [0]
    before = model.habits[0].copy()
    update = Mock()
    save = Mock()
    monkeypatch.setattr(model, "update_habit", update)
    monkeypatch.setattr(model, "save", save)

    HabitPanel._edit_habit(panel, "h1")

    assert model.habits[0] == before
    update.assert_not_called()
    save.assert_not_called()
    panel._dm.data_changed.emit.assert_not_called()
    panel._refresh.assert_not_called()
    warning.assert_not_called()
