"""P1：提醒服务的启动幂等、分支隔离、预告去重与 DDL 邮件键。"""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

from src.services import reminder_service
from src.services.reminder_rules import ddl_email_due
from src.services.settings_manager import SettingsManager


def _settings(tmp_path) -> SettingsManager:
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    return settings


def test_start_is_idempotent(tmp_path, qapp) -> None:
    dm = SimpleNamespace(data_changed=Mock())
    service = reminder_service.ReminderService(_settings(tmp_path), dm)
    service._catch_up = Mock()
    service._check_ddl = Mock()
    service._check_balances = Mock()

    service.start()
    service.start()

    service._catch_up.assert_called_once()
    service._check_ddl.assert_called_once()
    service._check_balances.assert_called_once()
    assert service._timer.isActive()
    service._timer.stop()


def test_check_isolates_a_failing_branch(tmp_path, qapp, monkeypatch) -> None:
    dm = SimpleNamespace(data_changed=Mock())
    service = reminder_service.ReminderService(_settings(tmp_path), dm)
    service._timer.stop()
    monkeypatch.setattr(service, "_check_water", Mock(side_effect=RuntimeError("water")))
    later = Mock()
    monkeypatch.setattr(service, "_check_ddl", later)
    for name in ("_check_attendance", "_check_ddl_email", "_check_ddl_reminder",
                 "_check_exam_email", "_check_custom_reminders", "_check_balances",
                 "_check_restock"):
        monkeypatch.setattr(service, name, Mock())
    monkeypatch.setattr(reminder_service, "_meal_reminder_notify", Mock())
    monkeypatch.setattr(reminder_service, "_billing_charges_notify", Mock())
    monkeypatch.setattr(reminder_service, "_check_habits", Mock())

    service._check()

    assert later.call_count == 1


def test_early_habit_notice_is_deduplicated() -> None:
    svc = SimpleNamespace(
        _dm=SimpleNamespace(habits=SimpleNamespace(
            habits=[{"id": "h1", "name": "跑步", "reminder_time": "08:00"}],
            is_active_today=lambda _id: True)),
        _notified_today=set(),
        _early_notified=set(),
        _notified_date="2026-12-01",
        _notify=Mock(return_value=True),
    )

    reminder_service._check_habits(svc, now_str="07:55", early_str="08:00", now_minutes=475)
    reminder_service._check_habits(svc, now_str="07:55", early_str="08:00", now_minutes=475)

    assert svc._notify.call_count == 1


def test_habit_due_is_not_consumed_when_notify_rejected() -> None:
    svc = SimpleNamespace(
        _dm=SimpleNamespace(habits=SimpleNamespace(
            habits=[{"id": "h1", "name": "跑步", "reminder_time": "08:00"}],
            is_active_today=lambda _id: True)),
        _notified_today=set(),
        _early_notified=set(),
        _notified_date="2026-12-01",
        _notify=Mock(return_value=False),
    )

    reminder_service._check_habits(svc, now_str="08:00", early_str="08:05", now_minutes=480)

    assert svc._notified_today == set()


def test_ddl_email_key_includes_due_and_keeps_legacy_ids() -> None:
    pending = [{"id": "t1", "title": "A", "due_date": "2026-12-02T10:00"}]
    now = datetime(2026, 12, 2, 8, 0)

    assert [t["id"] for t in ddl_email_due(pending, now, set())] == ["t1"]
    assert ddl_email_due(pending, now, {"t1"}) == []
    assert ddl_email_due(pending, now, {"t1@2026-12-02T10:00"}) == []
    assert ddl_email_due(pending, now, {"t1@2026-12-03T10:00"}) == pending


def test_aware_last_check_is_normalized(tmp_path, qapp) -> None:
    settings = _settings(tmp_path)
    settings.set("Email", "last_reminder_check",
                 datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc).isoformat())
    settings.save()

    service = reminder_service.ReminderService(
        settings, SimpleNamespace(data_changed=Mock()))

    assert service._last_check.tzinfo is None
    service._timer.stop()
