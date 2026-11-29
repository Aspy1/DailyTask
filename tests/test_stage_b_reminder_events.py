# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for reminder refresh after task model rebinding."""

from datetime import date
from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from PySide6.QtCore import QObject, Signal

from src.services import reminder_service as reminders


class _DataChanges(QObject):
    data_changed = Signal(str)


@pytest.mark.parametrize("action", [
    "task", "task_status", "semester", "external", "internal", "ai_action",
    "unknown_domain", "",
])
def test_data_changes_recompute_ddl_count(action: str) -> None:
    service = SimpleNamespace(_check_ddl=Mock())

    reminders.ReminderService._on_data_changed(service, action)

    assert service._check_ddl.call_args_list == [call()]


def test_semester_signal_publishes_rebound_tasks_immediately(monkeypatch) -> None:
    """Direct signals run synchronously in this thread; no timer is involved."""
    monkeypatch.setattr(reminders, "schedule_date", lambda: date(2026, 11, 28))
    changes = _DataChanges()
    service = SimpleNamespace(
        _dm=SimpleNamespace(tasks=SimpleNamespace(pending=[])),
        ddl_alert=SimpleNamespace(emit=Mock()),
    )
    service._check_ddl = partial(reminders.ReminderService._check_ddl, service)
    changes.data_changed.connect(
        partial(reminders.ReminderService._on_data_changed, service))

    service._dm.tasks = SimpleNamespace(pending=[{"due_date": "2026-11-29"}])
    changes.data_changed.emit("semester")
    assert service.ddl_alert.emit.call_args_list == [call(1)]

    service._dm.tasks = SimpleNamespace(pending=[])
    changes.data_changed.emit("semester")
    assert service.ddl_alert.emit.call_args_list == [call(1), call(0)]
