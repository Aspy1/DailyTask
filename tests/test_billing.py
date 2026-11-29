# ruff: noqa: PLR0913
"""月付 / 分期（A1，用户 2026-10-31 口径）。

三条硬口径：
1. **只填「每月几号」** —— 不做"每笔单独日期"；
2. **只填不算** —— 不算手续费/利息，期数 × 每期金额就是全部；
3. 到期由**代码**记一笔支出（分类「订阅/分期」）+ 邮件；**AI 只解释，不改数**。
"""

from calendar import monthrange
from datetime import date
from unittest.mock import Mock

import pytest

from src.models.billing import (
    BILLING_CATEGORY_ID,
    apply_charge,
    charge_note,
    due_today,
    installments_of,
    is_active,
    remaining,
)
from src.services import reminder_service as rs
from src.services.data_manager import DataManager


def _monthly(due_day: int = 5, **extra: object) -> dict:
    return {"id": "i_001", "name": "网盘会员", "billing_type": "monthly",
            "amount": 15.0, "due_day": due_day, "installments": 0,
            "paid_count": 0, "billing_active": True, **extra}


def _installment(total: int = 6, paid: int = 0, due_day: int = 10) -> dict:
    return {"id": "i_002", "name": "耳机", "billing_type": "installment",
            "amount": 100.0, "due_day": due_day, "installments": total,
            "paid_count": paid, "billing_active": True}


# ── 规则 ────────────────────────────────────────────────────

def test_due_exactly_on_the_day() -> None:
    item = _monthly(due_day=5)
    before = dict(item)
    assert due_today(item, date(2026, 11, 5)) is True
    assert item == before
    assert due_today(item, date(2026, 11, 4)) is False
    assert item == before

    for last_charged_on, today, expected in (
        ("2026-11-05", date(2026, 12, 4), False),
        ("2026-11-05", date(2026, 12, 5), True),
        ("2026-12-05", date(2027, 1, 4), False),
        ("2026-12-05", date(2027, 1, 5), True),
        ("2026-01-05", date(2027, 1, 4), False),
        ("2026-01-05", date(2027, 1, 5), True),
    ):
        boundary_item = _monthly(last_charged_on=last_charged_on)
        boundary_before = dict(boundary_item)
        assert due_today(boundary_item, today) is expected
        assert boundary_item == boundary_before


def test_catch_up_if_missed_the_day() -> None:
    """那天没开机 → 之后打开补扣一次（同月只一次），不然就漏记一笔钱。"""
    item = _monthly(due_day=5)
    assert due_today(item, date(2026, 11, 20)) is True
    apply_charge(item, date(2026, 11, 20))
    assert item["paid_count"] == 1
    assert item["last_charged_on"] == "2026-11-20"
    assert due_today(item, date(2026, 11, 20)) is False
    assert due_today(item, date(2026, 11, 30)) is False
    assert due_today(item, date(2026, 12, 4)) is False
    assert due_today(item, date(2026, 12, 5)) is True


def test_only_once_per_month() -> None:
    item = _monthly(due_day=5)
    apply_charge(item, date(2026, 11, 5))
    assert item["paid_count"] == 1
    assert item["last_charged_on"] == "2026-11-05"
    assert item["billing_active"] is True
    assert due_today(item, date(2026, 11, 5)) is False
    assert due_today(item, date(2026, 11, 6)) is False
    assert due_today(item, date(2026, 11, 30)) is False
    assert due_today(item, date(2026, 12, 4)) is False
    assert due_today(item, date(2026, 12, 5)) is True

    apply_charge(item, date(2026, 12, 5))
    assert item["paid_count"] == 2
    assert item["last_charged_on"] == "2026-12-05"
    assert due_today(item, date(2026, 12, 5)) is False
    assert due_today(item, date(2026, 12, 31)) is False
    assert due_today(item, date(2027, 1, 4)) is False
    assert due_today(item, date(2027, 1, 5)) is True
    apply_charge(item, date(2027, 1, 5))
    assert item["paid_count"] == 3
    assert item["last_charged_on"] == "2027-01-05"
    assert due_today(item, date(2027, 1, 5)) is False


def test_due_day_31_is_clamped_to_month_end() -> None:
    """31 号填的账单在 2 月要落到月末，否则那些月份永远不扣。"""
    item = _monthly(due_day=31, last_charged_on="2026-01-31")
    assert due_today(item, date(2026, 2, 27)) is False
    assert due_today(item, date(2026, 2, 28)) is True

    for year, month, last_day, last_charged_on in (
        (2028, 2, 29, "2028-01-31"),
        (2026, 4, 30, "2026-03-31"),
        (2026, 1, 31, "2025-12-31"),
    ):
        boundary_item = _monthly(due_day=31, last_charged_on=last_charged_on)
        assert due_today(boundary_item, date(year, month, last_day - 1)) is False
        assert due_today(boundary_item, date(year, month, last_day)) is True


def test_installment_stops_after_last_charge() -> None:
    item = _installment(total=6, paid=5, due_day=10)
    assert is_active(item) is True
    apply_charge(item, date(2026, 11, 10))
    assert item["paid_count"] == 6
    assert item["last_charged_on"] == "2026-11-10"
    assert item["billing_active"] is False, "扣完 6 期要自动停用"
    assert is_active(item) is False
    assert due_today(item, date(2026, 11, 10)) is False
    assert due_today(item, date(2026, 12, 10)) is False
    assert remaining(item) == 0
    assert item["id"] == "i_002", "停用但**保留**，还能回查"


def test_monthly_has_no_end() -> None:
    item = _monthly()
    assert installments_of(item) is None
    assert remaining(item) is None
    apply_charge(item, date(2026, 11, 5))
    assert is_active(item) is True
    assert item["paid_count"] == 1
    assert item["last_charged_on"] == "2026-11-05"
    assert installments_of(item) is None
    assert remaining(item) is None
    assert due_today(item, date(2026, 12, 5)) is True

    for count in (6, 120, 10_000):
        long_running = _monthly(paid_count=count, last_charged_on="2026-12-05")
        assert is_active(long_running) is True
        assert installments_of(long_running) is None
        assert remaining(long_running) is None
        assert due_today(long_running, date(2027, 1, 4)) is False
        assert due_today(long_running, date(2027, 1, 5)) is True
        apply_charge(long_running, date(2027, 1, 5))
        assert long_running["paid_count"] == count + 1
        assert long_running["last_charged_on"] == "2027-01-05"
        assert long_running["billing_active"] is True
        assert is_active(long_running) is True
        assert installments_of(long_running) is None
        assert remaining(long_running) is None
        assert due_today(long_running, date(2027, 1, 5)) is False
        assert due_today(long_running, date(2027, 2, 4)) is False
        assert due_today(long_running, date(2027, 2, 5)) is True


def test_inactive_item_never_charges() -> None:
    assert due_today(_monthly(billing_active=False), date(2026, 11, 5)) is False
    for item in (_monthly(due_day=10), _installment(due_day=10)):
        item["billing_active"] = False
        before = dict(item)
        for today in (date(2026, 11, 10), date(2026, 11, 20), date(2026, 12, 20)):
            assert due_today(item, today) is False
            assert item == before


@pytest.mark.parametrize("billing_type", ["monthly", "installment"])
@pytest.mark.parametrize("today", [date(2026, 11, 10), date(2026, 11, 20)])
def test_service_ignores_inactive_billing(sandbox, qapp, monkeypatch, billing_type, today) -> None:
    monkeypatch.setattr(rs, "schedule_date", lambda: today)
    dm = DataManager(sandbox)
    item = _monthly(due_day=10) if billing_type == "monthly" else _installment()
    item["billing_active"] = False
    item_id = dm.inventory.add_item(item)
    assert item_id == dm.inventory.items[0]["id"]
    assert dm.inventory.save() is True
    assert dm.expenses.save() is True
    before = dict(dm.inventory.items[0])
    events = []
    dm.data_changed.connect(events.append)
    fake = _FakeNotify(dm)

    rs._billing_charges_notify(fake)

    assert dm.inventory.items == [before]
    assert dm.expenses.records == []
    assert fake.sent == []
    assert events == []
    again = DataManager(sandbox)
    assert again.inventory.items == [before]
    assert again.expenses.records == []


def test_missing_due_day_never_charges() -> None:
    """没填几号 → **不猜**、不乱扣钱。"""
    assert due_today(_monthly(due_day=0), date(2026, 11, 5)) is False
    for fields in ({}, {"due_day": None}, {"due_day": ""}, {"due_day": 0},
                   {"due_day": -1}, {"due_day": 32}, {"due_day": "invalid"}):
        for item in (_monthly(), _installment()):
            item.pop("due_day")
            item.update(fields)
            before = dict(item)
            for today in (date(2026, 11, 5), date(2026, 11, 30), date(2026, 12, 31)):
                assert due_today(item, today) is False
                assert item == before


@pytest.mark.parametrize("billing_type", ["monthly", "installment"])
@pytest.mark.parametrize("fields", [
    {}, {"due_day": None}, {"due_day": ""}, {"due_day": 0},
    {"due_day": -1}, {"due_day": 32}, {"due_day": "invalid"},
])
def test_service_ignores_invalid_due_day(sandbox, qapp, monkeypatch, billing_type, fields) -> None:
    monkeypatch.setattr(rs, "schedule_date", lambda: date(2026, 11, 30))
    dm = DataManager(sandbox)
    item = _monthly() if billing_type == "monthly" else _installment()
    item.pop("due_day")
    item.update(fields)
    item_id = dm.inventory.add_item(item)
    assert item_id == dm.inventory.items[0]["id"]
    assert dm.inventory.save() is True
    before = dict(dm.inventory.items[0])
    events = []
    dm.data_changed.connect(events.append)
    fake = _FakeNotify(dm)

    rs._billing_charges_notify(fake)

    assert dm.inventory.items == [before]
    assert dm.expenses.records == []
    assert fake.sent == []
    assert events == []
    again = DataManager(sandbox)
    assert again.inventory.items == [before]
    assert again.expenses.records == []


def test_charge_note_mentions_installment_number() -> None:
    assert charge_note("耳机", 2, 6) == "耳机（第 2/6 期）"
    assert charge_note("网盘", 3, None) == "网盘（月付）"
    assert charge_note("耳机", 1, 6) == "耳机（第 1/6 期）"
    assert charge_note("耳机", 6, 6) == "耳机（第 6/6 期）"
    assert charge_note("耳机", 1, 1) == "耳机（第 1/1 期）"
    assert charge_note("", 1, 6) == "（第 1/6 期）"
    assert charge_note("", 6, 6) == "（第 6/6 期）"
    assert charge_note("", 1, None) == "（月付）"


@pytest.mark.parametrize(("name", "paid", "expected_note"), [
    ("耳机", 0, "耳机（第 1/6 期）"),
    ("耳机", 5, "耳机（第 6/6 期）"),
    ("", 0, "（第 1/6 期）"),
    ("", 5, "（第 6/6 期）"),
])
def test_service_uses_actual_installment_number(
    sandbox, qapp, monkeypatch, name, paid, expected_note,
) -> None:
    monkeypatch.setattr(rs, "schedule_date", lambda: date(2026, 11, 10))
    dm = DataManager(sandbox)
    item = _installment(total=6, paid=paid)
    item["name"] = name
    item_id = dm.inventory.add_item(item)
    assert item_id == dm.inventory.items[0]["id"]
    fake = _FakeNotify(dm)

    rs._billing_charges_notify(fake)

    assert len(dm.expenses.records) == 1
    record = dm.expenses.records[0]
    assert record["note"] == expected_note
    assert record["date"] == "2026-11-10"
    assert record["billing_key"] == f"{item_id}@2026-11"
    assert dm.inventory.items[0]["paid_count"] == paid + 1
    assert dm.inventory.items[0]["billing_active"] is (paid == 0)
    assert fake.sent == [{
        "title": "账单扣款", "body": f"今天自动记了这些支出：\n{expected_note} ¥100.00",
        "email": True, "subject": "账单扣款提醒",
    }]
    again = DataManager(sandbox)
    assert again.expenses.records == [record]
    assert again.inventory.items[0]["paid_count"] == paid + 1
    assert again.inventory.items[0]["billing_active"] is (paid == 0)


@pytest.mark.parametrize("paid", [-1, None, True, "1", 6, 7])
def test_service_rejects_invalid_or_finished_installment_progress(
    sandbox, qapp, monkeypatch, paid,
) -> None:
    """备注函数只格式化；服务拒绝损坏进度及已扣完分期，不生成无效期次。"""
    monkeypatch.setattr(rs, "schedule_date", lambda: date(2026, 11, 10))
    dm = DataManager(sandbox)
    item = _installment()
    item["paid_count"] = paid
    item_id = dm.inventory.add_item(item)
    assert item_id == dm.inventory.items[0]["id"]
    assert dm.inventory.save() is True
    before = dict(dm.inventory.items[0])
    fake = _FakeNotify(dm)

    rs._billing_charges_notify(fake)

    assert dm.expenses.records == []
    assert fake.sent == []
    assert dm.inventory.items == [before]
    again = DataManager(sandbox)
    assert again.inventory.items == [before]
    assert again.expenses.records == []


# ── 服务层：真的记一笔支出 + 发邮件 ─────────────────────────

class _FakeNotify:
    """只替代 `_notify`，数据用**真实** DataManager（写在 tmp_path）。"""

    def __init__(self, dm: DataManager) -> None:
        self._dm = dm
        self.sent: list[dict] = []

    def _notify(self, title: str, body: str, **kw: object) -> None:
        self.sent.append({"title": title, "body": body, **kw})


@pytest.fixture(params=[date(2026, 11, 30), date(2026, 12, 1), date(2027, 1, 1)])
def billing_today(request, monkeypatch) -> date:
    today = request.param
    monkeypatch.setattr(rs, "schedule_date", lambda: today)
    return today


def _due_today_item(iid: str, today: date, **extra: object) -> dict:
    return {"id": iid, "name": "网盘会员", "category": "订阅",
            "billing_type": "monthly", "amount": 15.0, "due_day": today.day,
            "installments": 0, "paid_count": 0, "billing_active": True, **extra}


@pytest.mark.parametrize(("last_charged_on", "today"), [
    ("2026-10-05", date(2026, 11, 20)),
    ("2026-12-05", date(2027, 1, 20)),
    ("2026-08-05", date(2027, 1, 20)),
    ("2026-01-05", date(2027, 1, 20)),
])
def test_service_catch_up_only_once_after_gap(
    sandbox, qapp, monkeypatch, last_charged_on: str, today: date,
) -> None:
    """按当前实现只补当前月一次，不按停机月数追扣；重载后仍去重。"""
    monkeypatch.setattr(rs, "schedule_date", lambda: today)
    dm = DataManager(sandbox)
    item_id = dm.inventory.add_item(_monthly(
        paid_count=7, last_charged_on=last_charged_on))
    fake = _FakeNotify(dm)

    rs._billing_charges_notify(fake)

    assert len(dm.expenses.records) == 1
    record = dm.expenses.records[0]
    assert record["amount"] == 15.0
    assert record["date"] == today.isoformat()
    assert record["billing_key"] == f"{item_id}@{today.isoformat()[:7]}"
    assert dm.inventory.items[0]["paid_count"] == 8
    assert dm.inventory.items[0]["last_charged_on"] == today.isoformat()
    assert len(fake.sent) == 1
    assert fake.sent[0]["email"] is True

    again = DataManager(sandbox)
    assert again.inventory.items[0]["paid_count"] == 8
    assert again.inventory.items[0]["last_charged_on"] == today.isoformat()
    replay = _FakeNotify(again)
    rs._billing_charges_notify(replay)
    rs._billing_charges_notify(replay)
    assert len(again.expenses.records) == 1
    assert again.expenses.records[0] == record
    assert again.inventory.items[0]["paid_count"] == 8
    assert again.inventory.items[0]["last_charged_on"] == today.isoformat()
    assert replay.sent == []


def test_service_records_expense_and_emails(sandbox, qapp, billing_today) -> None:
    dm = DataManager(sandbox)
    item_id = dm.inventory.add_item(_due_today_item("i_001", billing_today))
    assert item_id == "i_001"
    assert dm.inventory.items[0]["id"] == item_id
    assert dm.inventory.items[0]["due_day"] == billing_today.day
    assert dm.expenses.records == []
    events = []
    dm.data_changed.connect(events.append)
    fake = _FakeNotify(dm)

    rs._billing_charges_notify(fake)

    assert len(dm.expenses.records) == 1
    record = dm.expenses.records[0]
    assert record["amount"] == 15.0
    assert record["category"] == BILLING_CATEGORY_ID
    assert "月付" in record["note"]
    assert fake.sent and fake.sent[0]["email"] is True, "到期要发提醒邮件"
    assert dm.inventory.items[0]["paid_count"] == 1
    assert record["date"] == billing_today.isoformat()
    assert record["billing_key"] == f"{item_id}@{billing_today.isoformat()[:7]}"
    assert record["note"] == "网盘会员（月付）"
    assert record["id"]
    assert dm.inventory.items[0]["last_charged_on"] == billing_today.isoformat()
    assert fake.sent == [{
        "title": "账单扣款", "body": "今天自动记了这些支出：\n网盘会员（月付） ¥15.00",
        "email": True, "subject": "账单扣款提醒",
    }]
    assert events == ["inventory", "expense"]
    again = DataManager(sandbox)
    assert again.expenses.records == [record]
    assert again.inventory.items == dm.inventory.items


@pytest.mark.parametrize("raises_error", [False, True], ids=["rejected", "oserror"])
def test_service_expense_save_failure_has_no_success_effects(
    sandbox, qapp, billing_today, monkeypatch, raises_error,
) -> None:
    dm = DataManager(sandbox)
    item_id = dm.inventory.add_item(_due_today_item("i_001", billing_today))
    assert item_id == dm.inventory.items[0]["id"]
    assert dm.inventory.save() is True
    assert dm.expenses.save() is True
    before = dict(dm.inventory.items[0])
    events = []
    dm.data_changed.connect(events.append)
    fake = _FakeNotify(dm)
    failing_save = Mock(return_value=False)
    if raises_error:
        failing_save.side_effect = OSError("expense write failed")
    monkeypatch.setattr(dm.expenses, "save", failing_save)

    rs._billing_charges_notify(fake)

    failing_save.assert_called_once_with()
    assert dm.expenses.records == []
    assert dm.inventory.items == [before]
    assert fake.sent == []
    assert events == []
    again = DataManager(sandbox)
    assert again.expenses.records == []
    assert again.inventory.items == [before]


@pytest.mark.parametrize("raises_error", [False, True], ids=["rejected", "oserror"])
def test_service_inventory_save_failure_reports_pending_progress_and_recovers(
    sandbox, qapp, billing_today, monkeypatch, raises_error,
) -> None:
    dm = DataManager(sandbox)
    item_id = dm.inventory.add_item(_due_today_item("i_001", billing_today))
    assert item_id == dm.inventory.items[0]["id"]
    assert dm.inventory.save() is True
    assert dm.expenses.save() is True
    before = dict(dm.inventory.items[0])
    events = []
    dm.data_changed.connect(events.append)
    fake = _FakeNotify(dm)
    failing_save = Mock(return_value=False)
    if raises_error:
        failing_save.side_effect = OSError("inventory write failed")
    monkeypatch.setattr(dm.inventory, "save", failing_save)

    rs._billing_charges_notify(fake)

    failing_save.assert_called_once_with()
    assert len(dm.expenses.records) == 1
    record = dict(dm.expenses.records[0])
    assert record["billing_key"] == f"{item_id}@{billing_today.isoformat()[:7]}"
    assert record["date"] == billing_today.isoformat()
    assert dm.inventory.items == [before]
    assert events == ["expense"]
    assert fake.sent == [{
        "title": "账单扣款",
        "body": "今天自动记了这些支出：\n网盘会员（月付） ¥15.00\n库存扣款进度待补。",
        "email": True, "subject": "账单扣款提醒",
    }]
    again = DataManager(sandbox)
    assert again.inventory.items == [before]
    assert again.expenses.records == [record]
    replay = _FakeNotify(again)

    rs._billing_charges_notify(replay)

    assert again.expenses.records == [record]
    assert again.inventory.items[0]["paid_count"] == 1
    assert again.inventory.items[0]["last_charged_on"] == billing_today.isoformat()
    assert replay.sent == []
    stored = DataManager(sandbox)
    assert stored.expenses.records == [record]
    assert stored.inventory.items == again.inventory.items


def test_service_is_idempotent_within_the_month(sandbox, qapp, billing_today, monkeypatch) -> None:
    first_day = billing_today.replace(day=5)
    monkeypatch.setattr(rs, "schedule_date", lambda: first_day)
    dm = DataManager(sandbox)
    item_id = dm.inventory.add_item(_due_today_item("i_001", first_day))
    assert item_id == dm.inventory.items[0]["id"]
    fake = _FakeNotify(dm)

    rs._billing_charges_notify(fake)
    rs._billing_charges_notify(fake)

    assert len(dm.expenses.records) == 1, "同一个月不能扣两次"
    assert len(fake.sent) == 1
    record = dict(dm.expenses.records[0])
    charged = dict(dm.inventory.items[0])
    assert charged["paid_count"] == 1
    assert charged["last_charged_on"] == first_day.isoformat()
    assert record["date"] == first_day.isoformat()
    assert record["billing_key"] == f"{item_id}@{first_day.isoformat()[:7]}"
    month_end = first_day.replace(day=monthrange(first_day.year, first_day.month)[1])
    for later_day in (first_day.replace(day=6), month_end):
        monkeypatch.setattr(rs, "schedule_date", lambda day=later_day: day)
        again = DataManager(sandbox)
        assert again.inventory.items == [charged]
        assert again.expenses.records == [record]
        replay = _FakeNotify(again)

        rs._billing_charges_notify(replay)

        assert again.inventory.items == [charged]
        assert again.expenses.records == [record]
        assert replay.sent == []
        assert len(fake.sent) == 1

    next_month = date(first_day.year + first_day.month // 12, first_day.month % 12 + 1, 5)
    monkeypatch.setattr(rs, "schedule_date", lambda: next_month)
    resumed = DataManager(sandbox)
    next_notice = _FakeNotify(resumed)
    rs._billing_charges_notify(next_notice)
    rs._billing_charges_notify(next_notice)
    assert len(resumed.expenses.records) == 2
    assert resumed.expenses.records[0] == record
    assert resumed.expenses.records[1]["date"] == next_month.isoformat()
    assert resumed.expenses.records[1]["billing_key"] == f"{item_id}@{next_month.isoformat()[:7]}"
    assert resumed.inventory.items[0]["paid_count"] == 2
    assert resumed.inventory.items[0]["last_charged_on"] == next_month.isoformat()
    assert len(next_notice.sent) == 1
    assert next_notice.sent[0]["email"] is True
    stored = DataManager(sandbox)
    assert stored.expenses.records == resumed.expenses.records
    assert stored.inventory.items == resumed.inventory.items


def test_installment_finishes_and_stops_charging(
    sandbox, qapp, billing_today, monkeypatch,
) -> None:
    dm = DataManager(sandbox)
    item_id = dm.inventory.add_item(_due_today_item(
        "i_002", billing_today, name="耳机", billing_type="installment", amount=100.0,
        installments=1, paid_count=0))
    fake = _FakeNotify(dm)

    rs._billing_charges_notify(fake)
    assert dm.inventory.items[0]["billing_active"] is False
    assert dm.expenses.records[0]["amount"] == 100.0
    assert len(dm.inventory.items) == 1
    stored = dict(dm.inventory.items[0])
    assert stored["id"] == item_id
    assert stored["paid_count"] == 1
    assert stored["last_charged_on"] == billing_today.isoformat()
    record = dict(dm.expenses.records[0])
    assert record["date"] == billing_today.isoformat()
    assert record["billing_key"] == f"{item_id}@{billing_today.isoformat()[:7]}"
    assert record["note"] == "耳机（第 1/1 期）"
    assert fake.sent == [{
        "title": "账单扣款", "body": "今天自动记了这些支出：\n耳机（第 1/1 期） ¥100.00",
        "email": True, "subject": "账单扣款提醒",
    }]

    rs._billing_charges_notify(fake)
    assert len(dm.expenses.records) == 1, "停用后不该再扣"
    assert len(fake.sent) == 1
    year, month = billing_today.year + billing_today.month // 12, billing_today.month % 12 + 1
    next_month = date(year, month, min(billing_today.day, monthrange(year, month)[1]))
    monkeypatch.setattr(rs, "schedule_date", lambda: next_month)
    again = DataManager(sandbox)
    assert again.inventory.items == [stored]
    assert again.expenses.records == [record]
    replay = _FakeNotify(again)
    rs._billing_charges_notify(replay)
    assert again.inventory.items == [stored]
    assert again.expenses.records == [record]
    assert replay.sent == []
    persisted = DataManager(sandbox)
    assert persisted.inventory.items == [stored]
    assert persisted.expenses.records == [record]


def test_final_installment_is_preserved_after_reload(sandbox, qapp, monkeypatch) -> None:
    monkeypatch.setattr(rs, "schedule_date", lambda: date(2026, 11, 10))
    dm = DataManager(sandbox)
    item_id = dm.inventory.add_item(_installment(total=6, paid=5, due_day=10))
    fake = _FakeNotify(dm)

    rs._billing_charges_notify(fake)

    assert dm.inventory.items[0]["paid_count"] == 6
    assert dm.inventory.items[0]["last_charged_on"] == "2026-11-10"
    assert len(dm.expenses.records) == 1
    assert dm.expenses.records[0]["amount"] == 100.0
    assert len(fake.sent) == 1

    again = DataManager(sandbox)
    assert len(again.inventory.items) == 1
    stored = again.inventory.items[0]
    assert stored["id"] == item_id
    assert stored["billing_type"] == "installment"
    assert stored["paid_count"] == 6
    assert stored["last_charged_on"] == "2026-11-10"
    assert stored["billing_active"] is False
    assert is_active(stored) is False
    assert remaining(stored) == 0
    before = dict(stored)
    replay = _FakeNotify(again)
    rs._billing_charges_notify(replay)
    monkeypatch.setattr(rs, "schedule_date", lambda: date(2026, 12, 10))
    rs._billing_charges_notify(replay)
    assert stored == before
    assert len(again.expenses.records) == 1
    assert replay.sent == []


def test_old_category_name_is_renamed_on_load(sandbox, qapp) -> None:
    """2026-10-31：虚拟品类正式叫「订阅」，老数据读进来就地改名。"""
    import json

    from helpers import read_json

    legacy = {
        "_version": 2, "item_seq": 8, "categories": ["虚拟品类", "其他"],
        "locations": ["学校", "家"],
        "items": [
            {"id": "i_007", "name": "网易云会员", "category": "虚拟品类",
             "quantity": 1, "notes": "保留备注", "tags": ["年费"],
             "membership": {"username": "legacy-account", "auto_renew": True}},
            {"id": "i_008", "name": "纸巾", "category": "其他", "quantity": 3},
        ],
    }
    path = sandbox / "inventory.json"
    raw = json.dumps(legacy, ensure_ascii=False)
    path.write_text(raw, encoding="utf-8")
    assert read_json(sandbox, "inventory.json") == legacy
    assert read_json(sandbox, "inventory.json")["items"][0]["category"] == "虚拟品类"
    expected = {**legacy, "categories": ["订阅", "其他"], "items": [
        {**legacy["items"][0], "category": "订阅"}, legacy["items"][1],
    ]}
    dm = DataManager(sandbox)
    assert dm.inventory.items == expected["items"]
    assert dm.inventory.categories == expected["categories"]
    assert path.read_text(encoding="utf-8") == raw
    assert dm.inventory.save() is True

    again = DataManager(sandbox)
    assert "订阅" in again.inventory.categories
    assert "虚拟品类" not in again.inventory.categories
    assert again.inventory.items[0]["category"] == "订阅"
    assert read_json(sandbox, "inventory.json") == expected
    assert again.inventory.items == expected["items"]
    assert again.inventory.load() == expected
    assert again.inventory.save() is True
    assert read_json(sandbox, "inventory.json") == expected
    assert DataManager(sandbox).inventory.items == expected["items"]


# ── AI 走同一条命令接口（用户口径：能自动就自动、和 AI 同一接口）──────

def test_cli_add_item_with_billing(sandbox) -> None:
    from helpers import read_json, run

    out = run('python scripts/actions.py add_item --name "网盘会员" '
              '--billing-type monthly --amount 15 --due-day 5')
    assert out.startswith("OK add_item ")
    assert "ERROR" not in out
    item_id = out.split()[2]
    items = read_json(sandbox, "inventory.json")["items"]
    assert len(items) == 1
    it = next(item for item in items if item["id"] == item_id)
    assert it["name"] == "网盘会员"
    assert it["billing_type"] == "monthly"
    assert it["amount"] == 15.0
    assert it["due_day"] == 5
    assert it["billing_active"] is True
    assert it["category"] == "订阅", "账单自动归到「订阅」品类"
    assert it["paid_count"] == 0
    assert "installments" not in it
    assert "last_charged_on" not in it


def test_cli_can_stop_billing(sandbox, qapp, monkeypatch) -> None:
    from helpers import read_json, run

    seed = run('python scripts/actions.py add_item --name "纸巾"')
    assert seed.startswith("OK add_item ")
    seed_id = seed.split()[2]
    out = run('python scripts/actions.py add_item --name "耳机" --billing-type installment '
              '--amount 100 --due-day 10 --installments 6 --notes "保留备注"')
    assert out.startswith("OK add_item ")
    item_id = out.split()[2]
    assert item_id != seed_id
    monkeypatch.setattr(rs, "schedule_date", lambda: date(2026, 11, 10))
    dm = DataManager(sandbox)
    assert len(dm.inventory.items) == 2
    notice = _FakeNotify(dm)
    rs._billing_charges_notify(notice)
    assert len(dm.expenses.records) == 1
    assert len(notice.sent) == 1
    records = [dict(record) for record in dm.expenses.records]
    before = read_json(sandbox, "inventory.json")["items"]
    original = next(item for item in before if item["id"] == item_id)
    assert original["name"] == "耳机"
    assert original["paid_count"] == 1
    assert original["last_charged_on"] == "2026-11-10"
    billing_keys = {"billing_type", "amount", "due_day", "installments",
                    "paid_count", "billing_active", "last_charged_on"}
    assert billing_keys <= original.keys()
    stopped = run(f'python scripts/actions.py update_item --id {item_id} --billing-type none')
    assert stopped == f"OK update_item {item_id}"
    after = read_json(sandbox, "inventory.json")["items"]
    assert len(after) == 2
    it = next(item for item in after if item["id"] == item_id)
    assert "billing_type" not in it and "installments" not in it
    assert billing_keys.isdisjoint(it)
    assert {key: value for key, value in it.items() if key != "updated_at"} == {
        key: value for key, value in original.items()
        if key not in billing_keys and key != "updated_at"
    }
    assert [item for item in after if item["id"] != item_id] == [
        item for item in before if item["id"] != item_id
    ]
    monkeypatch.setattr(rs, "schedule_date", lambda: date(2026, 12, 10))
    again = DataManager(sandbox)
    replay = _FakeNotify(again)
    rs._billing_charges_notify(replay)
    assert again.inventory.items == after
    assert again.expenses.records == records
    assert replay.sent == []
    persisted = DataManager(sandbox)
    assert persisted.inventory.items == after
    assert persisted.expenses.records == records


def test_cli_rejects_bad_due_day(sandbox) -> None:
    """几号必须是 1-31 —— 非法值不写任何文件（A1 的钱不能乱扣）。"""
    from helpers import read_json, run

    out = run('python scripts/actions.py add_item --name "乱填" --due-day 99')
    assert "ERROR" in out
    assert "items" not in read_json(sandbox, "inventory.json")


def test_card_text_shows_installment_progress() -> None:
    from src.ui.panels.inventory_text import billing_text

    item = {"billing_type": "installment", "amount": 100.0, "due_day": 10,
            "installments": 6, "paid_count": 2, "billing_active": True}
    text = billing_text(item)
    assert "100" in text and "6 期" in text and "剩 4 期" in text


def test_card_text_for_monthly_and_finished() -> None:
    from src.ui.panels.inventory_text import billing_text

    monthly = {"billing_type": "monthly", "amount": 15.0, "due_day": 5,
               "installments": 0, "billing_active": True}
    assert "15" in billing_text(monthly) and "5 号" in billing_text(monthly)

    done = {"billing_type": "installment", "amount": 100.0, "due_day": 10,
            "installments": 6, "paid_count": 6, "billing_active": False}
    assert "扣完" in billing_text(done)
    assert billing_text({"name": "纸巾"}) == "", "不是账单的卡片不该多一行"
