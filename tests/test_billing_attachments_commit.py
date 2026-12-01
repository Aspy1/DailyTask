# ruff: noqa: PLR0915
"""P1：账单**半提交**与附件**差集**（审计 2026-11-21）。

账单复现：模拟 `expenses.save()` 失败 → 库存进度（`paid_count` / `last_charged_on`）
已经写入、通知已发、支出没有落盘。重启后同月也不会补记（`due_today` 看的是进度），
用户那笔钱永远没有账。反向顺序（先记支出、后推进度）则会重复记支出。

验收（审计原文）：分别让支出持久化 / 进度持久化失败，重启并重复执行后，
**正确账期恰有一条支出**，界面和通知有可解释状态。

附件复现：详情里移除一个附件，再添加**同名同内容**文件并保存 —— 最终索引保留一条，
但实体已删除（待删队列没有按最终引用重算）。
"""

import hashlib
import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest

from src.models import semester_paths
from src.models.billing import BILLING_CATEGORY_ID
from src.services import reminder_service as rs
from src.services.data_manager import DataManager


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ── 账单：业务键 + 待处理事件 ───────────────────────────────


class _FakeNotify:
    def __init__(self, dm: DataManager) -> None:
        self._dm = dm
        self.sent: list[dict] = []

    def _notify(self, title: str, body: str, **kw: object) -> None:
        self.sent.append({"title": title, "body": body, **kw})


@pytest.fixture
def billing_today(request, monkeypatch) -> date:
    today = getattr(request, "param", date(2026, 11, 21))
    monkeypatch.setattr(rs, "schedule_date", lambda: today)
    return today


def _billing_item(iid: str, today: date, **extra: object) -> dict:
    return {"id": iid, "name": "网盘会员", "category": "订阅",
            "billing_type": "monthly", "amount": 15.0, "due_day": today.day,
            "installments": 0, "paid_count": 0, "billing_active": True, **extra}


def _records(dm: DataManager, key: str | None = None) -> list[dict]:
    return [r for r in dm.expenses.records
            if r.get("category") == BILLING_CATEGORY_ID
            and (key is None or r.get("billing_key") == key)]


def test_records_filter_keeps_only_the_target_item_and_period(sandbox, qapp) -> None:
    dm = DataManager(sandbox)
    target = {"billing_key": "i_001@2026-11", "category": BILLING_CATEGORY_ID,
              "amount": 15.0, "date": "2026-11-21"}
    dm.expenses.add(target)
    dm.expenses.add({"billing_key": "i_002@2026-11", "category": BILLING_CATEGORY_ID,
                     "amount": 29.0, "date": "2026-11-21"})
    dm.expenses.add({"billing_key": "i_001@2026-10", "category": BILLING_CATEGORY_ID,
                     "amount": 15.0, "date": "2026-10-21"})
    dm.expenses.add({"billing_key": "i_001@2026-11", "category": "food",
                     "amount": 9.0, "date": "2026-11-21"})
    assert dm.expenses.save()
    assert len(_records(dm)) == 3
    assert _records(dm, "i_001@2026-11") == [target]
    reopened = DataManager(sandbox)
    assert _records(reopened, "i_001@2026-11") == [target]


@pytest.mark.parametrize("billing_today", [
    date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 31), date(2027, 1, 1),
], indirect=True)
def test_expense_failure_still_leaves_exactly_one_record_on_restart(
    tmp_path, sandbox, qapp, monkeypatch, billing_today,
) -> None:
    """支出落盘失败 → 进度**不能**先提交；重启后补记，恰好一条。"""
    dm = DataManager(tmp_path)
    dm.inventory.add_item(_billing_item("i_001", billing_today))
    assert tmp_path == sandbox
    assert dm.inventory.items[0]["due_day"] == billing_today.day
    dm.inventory.save()
    fake = _FakeNotify(dm)
    key = f"i_001@{billing_today:%Y-%m}"
    failed_save = Mock(return_value=False)
    with monkeypatch.context() as patch:
        patch.setattr(dm.expenses, "save", failed_save)
        rs._billing_charges_notify(fake)

    failed_save.assert_called_once_with()
    assert fake.sent == []

    disk = json.loads(semester_paths.resolve(tmp_path, "expenses.json").read_text(encoding="utf-8")
                      if semester_paths.resolve(tmp_path, "expenses.json").exists()
                      else (tmp_path / "expenses.json").read_text(encoding="utf-8"))
    assert _records(dm) == [] or disk["records"] == [], "支出没落盘就不能报成功"
    assert _records(dm) == []
    assert disk["records"] == []
    assert "i_001" in {it["id"] for it in dm.inventory.items}
    failed = DataManager(tmp_path)
    assert _records(failed, key) == []
    for current in (dm, failed):
        item = next(it for it in current.inventory.items if it["id"] == "i_001")
        assert item["paid_count"] == 0
        assert not item.get("last_charged_on")

    # "重启"：重新读盘 + 再跑一次
    again = DataManager(tmp_path)
    retried = _FakeNotify(again)
    rs._billing_charges_notify(retried)
    rs._billing_charges_notify(retried)

    records = _records(again)
    assert len(records) == 1, f"正确账期应恰有一条支出，实际 {records!r}"
    assert again.inventory.items[0]["paid_count"] == 1
    assert _records(again, key) == records
    assert records[0]["amount"] == 15.0
    assert records[0]["date"] == billing_today.isoformat()
    assert again.inventory.items[0]["last_charged_on"] == billing_today.isoformat()
    assert len(retried.sent) == 1
    reopened = DataManager(tmp_path)
    assert _records(reopened, key) == records
    assert reopened.inventory.items[0]["paid_count"] == 1
    assert reopened.inventory.items[0]["last_charged_on"] == billing_today.isoformat()


@pytest.mark.parametrize("billing_today", [
    date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 31), date(2027, 1, 1),
], indirect=True)
def test_progress_failure_after_expense_does_not_double_charge(
    tmp_path, sandbox, qapp, monkeypatch, billing_today,
) -> None:
    """支出已落盘、进度持久化失败 → 重启后不得**重复**记支出（反向顺序陷阱）。"""
    dm = DataManager(tmp_path)
    dm.inventory.add_item(_billing_item("i_001", billing_today))
    assert tmp_path == sandbox
    assert dm.inventory.items[0]["due_day"] == billing_today.day
    dm.inventory.save()
    key = f"i_001@{billing_today:%Y-%m}"
    failed_save = Mock(return_value=False)
    fake = _FakeNotify(dm)
    with monkeypatch.context() as patch:
        patch.setattr(dm.inventory, "save", failed_save)
        rs._billing_charges_notify(fake)

    failed_save.assert_called_once_with()
    assert dm.inventory.items[0]["paid_count"] == 0
    assert not dm.inventory.items[0].get("last_charged_on")
    assert len(fake.sent) == 1
    assert "库存扣款进度待补。" in fake.sent[0]["body"]
    again = DataManager(tmp_path)
    committed = list(_records(again, key))
    assert len(committed) == 1
    assert _records(again) == committed
    assert committed[0]["amount"] == 15.0
    assert committed[0]["date"] == billing_today.isoformat()
    assert again.inventory.items[0]["paid_count"] == 0
    assert not again.inventory.items[0].get("last_charged_on")
    retried = _FakeNotify(again)
    rs._billing_charges_notify(retried)
    rs._billing_charges_notify(retried)
    assert retried.sent == []

    records = _records(again)
    assert len(records) == 1, f"同一账期只能记一次，实际 {len(records)} 条"
    assert again.inventory.items[0]["paid_count"] == 1
    reopened = DataManager(tmp_path)
    assert reopened.inventory.items[0]["paid_count"] == 1
    assert len(_records(reopened)) == 1
    assert _records(again, key) == committed
    assert _records(reopened, key) == committed
    assert again.inventory.items[0]["last_charged_on"] == billing_today.isoformat()
    assert reopened.inventory.items[0]["last_charged_on"] == billing_today.isoformat()


def test_attachment_save_retry_cannot_create_a_missing_reference(
    tmp_path, sandbox, qapp, monkeypatch,
) -> None:
    from src.ui.panels import task_detail_dialog as tdd

    monkeypatch.setattr(tdd.QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    dm = DataManager(tmp_path)
    assert tmp_path == sandbox
    task_id = dm.tasks.add({"title": "Report"})
    assert dm.tasks.save()
    original = dm.attachments.add(task_id, _write(tmp_path / "old.txt", b"old"))
    assert dm.tasks.update(task_id, {"attachments": [original]})
    assert dm.tasks.save()
    old_path = dm.attachments.resolve(task_id, original["stored_name"])
    assert old_path is not None
    entity_dir = dm.attachments.task_dir(task_id)
    before = set(entity_dir.iterdir())
    assert before == {old_path}
    dialog = tdd.TaskDetailDialog(dm, dm.tasks.active[0])
    dialog._on_remove(original)
    assert dialog._add_path(_write(tmp_path / "new.txt", b"example"))
    staged = set(entity_dir.iterdir()) - before
    assert len(staged) == 1
    failed_save = Mock(return_value=False)
    with monkeypatch.context() as patch:
        patch.setattr(dm.tasks, "save", failed_save)
        dialog._on_save()
    failed_save.assert_called_once_with()
    assert set(entity_dir.iterdir()) == before
    assert old_path.read_bytes() == b"old"
    assert dm.tasks.active[0]["attachments"] == [original]
    failed = DataManager(tmp_path)
    assert failed.tasks.active[0]["attachments"] == [original]

    # 保存失败会回滚新增选择；重新选择同一来源，再重试保存。
    source = tmp_path / "new.txt"
    assert dialog._add_path(source)
    saved = Mock(wraps=dm.tasks.save)
    with monkeypatch.context() as patch:
        patch.setattr(dm.tasks, "save", saved)
        dialog._on_save()
    saved.assert_called_once_with()
    reopened = DataManager(tmp_path)
    stored = next(task for task in reopened.tasks.active if task["id"] == task_id)
    assert len(stored.get("attachments", [])) == 1
    final_paths = set()
    for entry in reopened.tasks.active[0].get("attachments", []):
        assert reopened.attachments.resolve(task_id, entry["stored_name"]) is not None
        path = reopened.attachments.resolve(task_id, entry["stored_name"])
        assert path is not None
        assert entry["name"] == "new.txt"
        assert path.read_bytes() == source.read_bytes() == b"example"
        assert _sha(path) == entry["sha256"] == _sha(source)
        final_paths.add(path)
    assert set(entity_dir.iterdir()) == final_paths
    assert before - final_paths == {old_path}
    assert not old_path.exists()


def test_billing_business_key_is_item_plus_period() -> None:
    from src.models.billing import business_key

    item = {"id": "i_001", "billing_type": "monthly"}
    assert business_key(item, date(2026, 11, 21)) == "i_001@2026-11"
    assert business_key(item, date(2026, 12, 1)) == "i_001@2026-12"
    assert business_key(item, date(2026, 11, 1)) == "i_001@2026-11"
    assert business_key(item, date(2026, 11, 30)) == "i_001@2026-11"
    other = {"id": "i_002", "billing_type": "monthly"}
    assert business_key(other, date(2026, 11, 21)) == "i_002@2026-11"
    assert business_key(item, date(2026, 12, 31)) == "i_001@2026-12"
    assert business_key(item, date(2027, 1, 1)) == "i_001@2027-01"
    installment = {"id": "i_003", "billing_type": "installment"}
    assert business_key(installment, date(2026, 11, 21)) == "i_003@2026-11"


def test_notification_only_after_commit(tmp_path, sandbox, qapp, monkeypatch, billing_today) -> None:
    """通知必须在提交之后发：两份都失败时不能告诉用户"已记支出"。"""
    dm = DataManager(tmp_path)
    dm.inventory.add_item(_billing_item("i_001", billing_today))
    assert tmp_path == sandbox
    fake = _FakeNotify(dm)
    assert dm.inventory.save()
    assert dm.expenses.save()
    failed_expense_save = Mock(return_value=False)
    failed_progress_save = Mock(return_value=False)
    with monkeypatch.context() as patch:
        patch.setattr(dm.expenses, "save", failed_expense_save)
        patch.setattr(dm.inventory, "save", failed_progress_save)
        rs._billing_charges_notify(fake)

    assert fake.sent == [], f"都没提交成功却发了通知：{fake.sent!r}"
    failed_expense_save.assert_called_once_with()
    failed_progress_save.assert_not_called()

    commits = Mock()
    commits.attach_mock(Mock(wraps=dm.expenses.save), "expenses")
    commits.attach_mock(Mock(wraps=dm.inventory.save), "inventory")
    commits.attach_mock(Mock(wraps=fake._notify), "notify")
    with monkeypatch.context() as patch:
        patch.setattr(dm.expenses, "save", commits.expenses)
        patch.setattr(dm.inventory, "save", commits.inventory)
        patch.setattr(fake, "_notify", commits.notify)
        rs._billing_charges_notify(fake)
    assert [entry[0] for entry in commits.mock_calls] == ["expenses", "inventory", "notify"]
    assert len(fake.sent) == 1
    reopened = DataManager(tmp_path)
    key = f"i_001@{billing_today:%Y-%m}"
    assert len(_records(reopened, key)) == 1
    assert reopened.inventory.items[0]["paid_count"] == 1
    assert reopened.inventory.items[0]["last_charged_on"] == billing_today.isoformat()


def test_pending_charge_event_is_idempotent(tmp_path, sandbox, qapp, billing_today) -> None:
    """扣款的**业务键幂等**：同一账期重复登记只留一条支出。"""
    import datetime as dt

    from src.models.billing import business_key

    dm = DataManager(tmp_path)
    item = _billing_item("i_001", billing_today)
    assert tmp_path == sandbox
    dm.inventory.add_item(item)
    key = business_key(item, dt.date(2026, 11, 21))

    assert dm.expenses.ensure_charge(key, amount=15.0, note="网盘会员（月付）") is True
    assert dm.expenses.ensure_charge(key, amount=15.0, note="网盘会员（月付）") is False

    assert len(dm.expenses.charge_records(key)) == 1

    records = list(dm.expenses.charge_records(key))
    assert dm.expenses.save()
    reopened = DataManager(tmp_path)
    assert reopened.expenses.charge_records(key) == records
    assert reopened.expenses.ensure_charge(key, amount=99.0, note="duplicate") is False
    assert reopened.expenses.charge_records(key) == records
    next_key = business_key(item, dt.date(2026, 12, 21))
    assert next_key != key
    assert reopened.expenses.ensure_charge(next_key, amount=15.0, note="next period") is True
    assert reopened.expenses.ensure_charge(next_key, amount=15.0, note="next period") is False
    next_records = list(reopened.expenses.charge_records(next_key))
    assert len(next_records) == 1
    assert reopened.expenses.charge_records(key) == records
    assert len(_records(reopened)) == 2
    assert reopened.expenses.save()
    persisted = DataManager(tmp_path)
    assert persisted.expenses.charge_records(key) == records
    assert persisted.expenses.charge_records(next_key) == next_records
    assert persisted.expenses.ensure_charge(key, amount=15.0, note="duplicate") is False
    assert persisted.expenses.ensure_charge(next_key, amount=15.0, note="duplicate") is False
    assert len(_records(persisted)) == 2


# ── 附件：初始索引 vs 最终选择的**差集** ────────────────────


def _write(path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_remove_then_readd_same_content_keeps_the_file(tmp_path, qapp, monkeypatch) -> None:
    """⭐ 移除 → 加回同名同内容 → 保存：索引保留一条，**实体也还在**。"""
    from src.ui.panels import task_detail_dialog as tdd
    from src.ui.panels.task_detail_dialog import TaskDetailDialog

    monkeypatch.setattr(tdd.QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    dm = DataManager(tmp_path)
    task_id = dm.tasks.add({"title": "算法实验报告"})
    dm.tasks.save()
    task = next(t for t in dm.tasks.active if t["id"] == task_id)
    source = _write(tmp_path / "inbox" / "要求.pdf", b"%PDF spec")
    entry = dm.attachments.add(task_id, source)
    dm.tasks.update(task_id, {"attachments": [entry]})
    dm.tasks.save()
    path = tmp_path / "attachments" / task_id / entry["stored_name"]
    assert path.is_file()

    dialog = TaskDetailDialog(dm, task)
    dialog._on_remove(entry)
    assert path.is_file(), "移除只是进待删队列，文件要等保存成功"
    assert dialog._add_path(source) is True
    dialog._on_save()

    reopened = DataManager(tmp_path)
    stored = next(t for t in reopened.tasks.active if t["id"] == task_id)
    assert len(stored["attachments"]) == 1
    final_entry = stored["attachments"][0]
    final_path = reopened.attachments.resolve(task_id, final_entry["stored_name"])
    assert final_path is not None
    assert final_path == path
    assert final_path.is_file(), "最终索引仍引用这条实体，不能删"
    assert final_entry["name"] == source.name
    assert final_path.read_bytes() == source.read_bytes() == b"%PDF spec"


def test_remove_then_readd_and_cancel_keeps_file_and_index(tmp_path, qapp, monkeypatch) -> None:
    """移除 → 加回 → **取消**：索引没提交，实体也不能删。"""
    from src.ui.panels import task_detail_dialog as tdd
    from src.ui.panels.task_detail_dialog import TaskDetailDialog

    monkeypatch.setattr(tdd.QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    dm = DataManager(tmp_path)
    task_id = dm.tasks.add({"title": "期末项目"})
    assert dm.tasks.save()
    task = next(t for t in dm.tasks.active if t["id"] == task_id)
    source = _write(tmp_path / "inbox" / "plan.md", b"# plan")
    entry = dm.attachments.add(task_id, source)
    assert dm.tasks.update(task_id, {"attachments": [entry]})
    assert dm.tasks.save()
    path = tmp_path / "attachments" / task_id / entry["stored_name"]
    original_attachments = deepcopy([entry])
    original_bytes = path.read_bytes()
    assert original_bytes == source.read_bytes() == b"# plan"

    dialog = TaskDetailDialog(dm, task)
    dialog._on_remove(entry)
    assert dialog._add_path(source) is True
    dialog.reject()

    assert path.is_file(), "取消时实体必须保留"
    assert path.read_bytes() == original_bytes, "取消不能改变实体内容"
    stored = next(t for t in DataManager(tmp_path).tasks.active if t["id"] == task_id)
    assert stored["attachments"] == original_attachments, "取消不提交或修改索引"


@pytest.mark.parametrize("updated_at", [None, "2026-11-01T08:00:00"])
def test_index_write_failure_cleans_up_only_new_entities(
    tmp_path, qapp, monkeypatch, updated_at,
) -> None:
    """写索引失败：只清理新增实体，完整恢复索引、备注及时间戳。"""
    from src.ui.panels import task_detail_dialog as tdd
    from src.ui.panels.task_detail_dialog import TaskDetailDialog

    monkeypatch.setattr(tdd.QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    dm = DataManager(tmp_path)
    task_id = dm.tasks.add({"title": "英语作文", "notes": "原始备注"})
    assert dm.tasks.save()
    task = next(t for t in dm.tasks.active if t["id"] == task_id)
    kept = dm.attachments.add(task_id, _write(tmp_path / "inbox" / "old.txt", b"old"))
    assert dm.tasks.update(task_id, {"attachments": [kept]})
    if updated_at is None:
        task.pop("updated_at", None)
    else:
        task["updated_at"] = updated_at
    assert dm.tasks.save()
    tasks_before = deepcopy(dm.tasks.tasks)
    archived_before = deepcopy(dm.tasks.archived)
    task_before = deepcopy(task)
    index_path = semester_paths.resolve(tmp_path, "tasks.json")
    index_before = index_path.read_bytes()
    entity_dir = dm.attachments.task_dir(task_id)
    kept_path = entity_dir / kept["stored_name"]
    before = set(entity_dir.iterdir())
    assert before == {kept_path}
    assert kept_path.read_bytes() == b"old"

    dialog = TaskDetailDialog(dm, task)
    dialog._notes.setPlainText("未提交的新备注")
    dialog._on_remove(kept)
    assert dialog._add_path(_write(tmp_path / "inbox" / "draft.txt", b"draft")) is True
    new_paths = set(entity_dir.iterdir()) - before
    assert len(new_paths) == 1, "必须实际新增一个实体，不能按存储文件名猜测"
    assert next(iter(new_paths)).read_bytes() == b"draft"
    assert set(entity_dir.iterdir()) == before | new_paths

    def fail_save() -> bool:
        current = next(t for t in dm.tasks.tasks if t["id"] == task_id)
        assert current["notes"] == "未提交的新备注"
        assert current["updated_at"] != task_before.get("updated_at")
        assert {entry["stored_name"] for entry in current["attachments"]} == {
            path.name for path in new_paths
        }
        assert all(path.is_file() for path in new_paths)
        return False

    failed_save = Mock(side_effect=fail_save)
    with monkeypatch.context() as patch:
        patch.setattr(dm.tasks, "save", failed_save)
        dialog._on_save()

    failed_save.assert_called_once_with()
    assert set(entity_dir.iterdir()) == before, "回滚后目录必须与添加前完全一致"
    assert kept_path.read_bytes() == b"old", "既有实体及内容不得改变"
    assert all(not path.exists() for path in new_paths), "新增实体必须真正删除"
    assert dm.tasks.tasks == tasks_before, "内存中的完整任务索引必须恢复"
    assert dm.tasks.archived == archived_before
    assert index_path.read_bytes() == index_before, "失败不得改写磁盘索引"

    reopened = DataManager(tmp_path)
    assert reopened.tasks.tasks == tasks_before, "重载后不得引用已清理的新实体"
    assert reopened.tasks.archived == archived_before
    stored = next(t for t in reopened.tasks.tasks if t["id"] == task_id)
    assert stored == task_before, "备注、时间戳及字段存在性必须原样恢复"
    for entry in stored["attachments"]:
        path = reopened.attachments.resolve(task_id, entry["stored_name"])
        assert path is not None
        assert path == kept_path
        assert path.read_bytes() == b"old"
    assert set(entity_dir.iterdir()) == before
    assert index_path.read_bytes() == index_before


@pytest.mark.parametrize("save_succeeds", [True, False])
def test_cleanup_only_runs_for_confirmed_unreferenced(
    tmp_path, qapp, monkeypatch, save_succeeds,
) -> None:
    """移除不加回：索引保存成功后才删，失败保留实体及索引。"""
    from src.ui.panels import task_detail_dialog as tdd
    from src.ui.panels.task_detail_dialog import TaskDetailDialog

    monkeypatch.setattr(tdd.QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    dm = DataManager(tmp_path)
    task_id = dm.tasks.add({"title": "物理习题"})
    assert dm.tasks.save()
    task = next(t for t in dm.tasks.active if t["id"] == task_id)
    entry = dm.attachments.add(task_id, _write(tmp_path / "inbox" / "a.txt", b"a"))
    assert dm.tasks.update(task_id, {"attachments": [entry]})
    assert dm.tasks.save()
    path = tmp_path / "attachments" / task_id / entry["stored_name"]
    original_attachments = deepcopy([entry])
    original_bytes = path.read_bytes()
    assert original_bytes == b"a"
    index_path = semester_paths.resolve(tmp_path, "tasks.json")
    index_before = index_path.read_bytes()

    dialog = TaskDetailDialog(dm, task)
    dialog._on_remove(entry)
    assert path.is_file(), "移除只是暂存，保存前不能删除实体"
    assert path.read_bytes() == original_bytes
    assert index_path.read_bytes() == index_before

    original_save = dm.tasks.save

    def save_with_entity_intact() -> bool:
        assert path.is_file(), "索引提交前不能清理实体"
        assert path.read_bytes() == original_bytes
        current = next(t for t in dm.tasks.active if t["id"] == task_id)
        assert current["attachments"] == []
        if not save_succeeds:
            return False
        assert original_save()
        assert path.is_file(), "保存成功返回后才允许清理实体"
        return True

    saved = Mock(side_effect=save_with_entity_intact)
    with monkeypatch.context() as patch:
        patch.setattr(dm.tasks, "save", saved)
        dialog._on_save()
    saved.assert_called_once_with()

    expected = [] if save_succeeds else original_attachments
    current = next(t for t in dm.tasks.active if t["id"] == task_id)
    assert current["attachments"] == expected
    stored = next(t for t in DataManager(tmp_path).tasks.active if t["id"] == task_id)
    assert stored["attachments"] == expected
    if save_succeeds:
        assert not path.exists()
    else:
        assert path.is_file(), "索引保存失败必须保留既有实体"
        assert path.read_bytes() == original_bytes
        assert index_path.read_bytes() == index_before
