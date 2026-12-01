"""P0：账单扣款与自定义提醒的失败回滚边界。"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from src.models.expense import ExpenseModel
from src.services import reminder_service
from src.services.reminder_service import ReminderService, _commit_billing_expense


class _Logs:
    def __init__(self, reminders: list[dict], *, save_ok: bool = True) -> None:
        self.reminders = reminders
        self.save_ok = save_ok
        self.saves = 0

    def get_reminders(self) -> list[dict]:
        return self.reminders

    def delete_reminder(self, reminder_id: str) -> bool:
        for index, reminder in enumerate(self.reminders):
            if reminder.get("id") == reminder_id:
                self.reminders.pop(index)
                return True
        return False

    def save(self) -> bool:
        self.saves += 1
        return self.save_ok


class _StubService:
    def __init__(self, logs: _Logs, *, accepted: bool) -> None:
        self._dm = SimpleNamespace(daily_logs=logs)
        self.accepted = accepted

    def _fire_custom_reminder(self, _reminder: dict, _rid: str) -> bool:
        return self.accepted


def _reminder() -> dict:
    return {"id": "r1", "item_name": "高数",
            "notify_time": (datetime.now(UTC) - timedelta(minutes=1)).isoformat()}


def test_billing_failure_keeps_existing_same_key_record(tmp_path, monkeypatch) -> None:
    model = ExpenseModel(tmp_path / "expenses.json")
    model.add({"amount": 1, "category": "billing", "note": "old",
               "billing_key": "k1", "date": "2026-12-01"})
    monkeypatch.setattr(reminder_service, "_save_billing_model", lambda _model: False)

    assert _commit_billing_expense(model, "k1", 5.0, "new", datetime.now(UTC).date()) is False

    records = model.charge_records("k1")
    assert len(records) == 1 and records[0]["note"] == "old"


def test_billing_failure_removes_only_the_new_record(tmp_path, monkeypatch) -> None:
    model = ExpenseModel(tmp_path / "expenses.json")
    monkeypatch.setattr(reminder_service, "_save_billing_model", lambda _model: False)

    assert _commit_billing_expense(model, "k2", 5.0, "new", datetime.now(UTC).date()) is False
    assert model.charge_records("k2") == []


def test_custom_reminder_kept_when_notify_rejected() -> None:
    logs = _Logs([_reminder()])

    ReminderService._check_custom_reminders(
        _StubService(logs, accepted=False), datetime.now(UTC))

    assert [r["id"] for r in logs.reminders] == ["r1"]
    assert logs.saves == 0


def test_custom_reminder_restored_when_save_fails() -> None:
    logs = _Logs([_reminder()], save_ok=False)

    ReminderService._check_custom_reminders(
        _StubService(logs, accepted=True), datetime.now(UTC))

    assert [r["id"] for r in logs.reminders] == ["r1"]
    assert logs.saves == 1


def test_custom_reminder_deleted_after_delivery_and_save() -> None:
    logs = _Logs([_reminder()], save_ok=True)

    ReminderService._check_custom_reminders(
        _StubService(logs, accepted=True), datetime.now(UTC))

    assert logs.reminders == []
    assert logs.saves == 1
