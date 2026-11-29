"""物品 id **只增不复用** + 删物品时清私有手机号 —— 2026-10-19 审查 R9 的回归。

病根：手机号存在**私有文件**里、按物品 id 关联，而老实现挑"最小的空缺号"：
删掉 `i_001` 再新建一条，新物品**又会拿到 `i_001`** → 旧手机号串到新物品上
（用户会看到别人的号码挂在自己新记的会员上）。

防串号的**关键**是 id 不复用；"删的时候顺手清一下"只是卫生 ——
备份/同步恢复、CLI 删除、异常中断都可能漏掉清理。
"""

import json

from src.models.inventory import InventoryModel, next_item_id
from src.models.membership_contacts import MembershipContactsModel
from src.services.data_manager import DataManager

# ── id 不复用（根因）────────────────────────────────────────

def test_ids_are_not_reused_after_delete(tmp_path, sandbox) -> None:
    """⭐ 删掉 `i_001` 再新建 → 新物品**不会**拿到 `i_001`。"""
    assert sandbox == tmp_path
    m = InventoryModel(tmp_path / "inventory.json")
    assert m.add_item({"name": "旧会员", "quantity": 1}) == "i_001"
    assert m.delete_item("i_001") is True
    second = m.add_item({"name": "新会员", "quantity": 1})
    assert second != "i_001", "id 被复用了 —— 私有手机号会串到新物品上"
    assert isinstance(second, str) and second.startswith("i_") and second[2:].isdigit()
    added = [item for item in m.items if item["id"] == second]
    assert len(added) == 1
    assert added[0]["name"] == "新会员"
    assert added[0]["quantity"] == 1
    assert m.save() is True
    again = InventoryModel(tmp_path / "inventory.json")
    assert again.items == m.items
    assert all(item["id"] != "i_001" for item in again.items)


def test_ids_keep_growing_and_survive_a_reload(tmp_path, sandbox) -> None:
    """序号**存盘**：重新读盘后继续往后接，不会回到已删的号。"""
    assert sandbox == tmp_path
    path = tmp_path / "inventory.json"
    m = InventoryModel(path)
    assert m.add_item({"name": "A", "quantity": 1}) == "i_001"
    assert m.add_item({"name": "B", "quantity": 1}) == "i_002"
    assert m.delete_item("i_002") is True
    assert all(item["id"] != "i_002" for item in m.items)
    assert m.save() is True

    again = InventoryModel(path)
    assert again.items == m.items
    assert len(again.items) == 1
    assert again.items[0]["name"] == "A"
    assert all(item["id"] != "i_002" for item in again.items)
    assert again.add_item({"name": "C", "quantity": 1}) == "i_003"


def test_old_files_without_seq_get_unique_ids(tmp_path, sandbox) -> None:
    """老数据文件没有 `item_seq` → 按现有**最大号**往后接（不与已有 id 冲突）。"""
    assert sandbox == tmp_path
    path = tmp_path / "inventory.json"
    path.write_text(json.dumps({"_version": 1, "items": [
        {"id": "i_007", "name": "老数据", "quantity": 1}], "locations": []}), encoding="utf-8")
    m = InventoryModel(path)
    assert m.add_item({"name": "新的", "quantity": 1}) == "i_008"
    assert m.save() is True
    assert json.loads(path.read_text(encoding="utf-8"))["item_seq"] == 8
    again = InventoryModel(path)
    assert again.items == m.items
    saved = {item["id"]: item for item in again.items}
    assert saved["i_007"]["name"] == "老数据"
    assert saved["i_007"]["quantity"] == 1
    assert saved["i_008"]["name"] == "新的"
    assert saved["i_008"]["quantity"] == 1
    assert again.delete_item("i_008") is True
    assert again.save() is True
    reopened = InventoryModel(path)
    assert all(item["id"] != "i_008" for item in reopened.items)
    assert reopened.add_item({"name": "再次新增", "quantity": 1}) == "i_009"


def test_next_item_id_is_a_pure_function() -> None:
    assert next_item_id({}, [{"id": "i_003"}]) == "i_004"
    assert next_item_id({"item_seq": 9}, []) == "i_010"


# ── 串号场景：删 → 重建 ─────────────────────────────────────

def test_a_new_item_never_inherits_the_old_phone(tmp_path, sandbox) -> None:
    """⭐ 端到端复现审查给的那个场景：删掉带手机号的会员 → 新建会员 → 号码**不跟着走**。"""
    assert sandbox == tmp_path
    dm = DataManager(tmp_path)
    old = dm.inventory.add_item({"name": "网盘会员", "category": "虚拟品类", "quantity": 1})
    assert isinstance(old, str) and old.startswith("i_") and old[2:].isdigit()
    assert any(item["id"] == old for item in dm.inventory.items)
    assert dm.inventory.save() is True
    dm.membership_contacts.set_phone(old, "13800000000")
    assert dm.membership_contacts.phone_of(old) == "13800000000"
    assert dm.membership_contacts.save() is True
    private = tmp_path / "private" / "memberships.json"
    assert MembershipContactsModel(private).phone_of(old) == "13800000000"

    assert dm.inventory.delete_item(old) is True
    assert dm.inventory.save() is True
    dm.membership_contacts.forget(old)
    assert dm.membership_contacts.save() is True

    fresh = dm.inventory.add_item({"name": "新会员", "category": "虚拟品类", "quantity": 1})
    assert fresh != old, "id 复用了，这个测试就没意义了"
    assert isinstance(fresh, str) and fresh.startswith("i_") and fresh[2:].isdigit()
    added = [item for item in dm.inventory.items if item["id"] == fresh]
    assert len(added) == 1
    assert added[0]["name"] == "新会员"
    assert added[0]["quantity"] == 1
    assert dm.inventory.save() is True
    assert all(item["id"] != old for item in InventoryModel(tmp_path / "inventory.json").items)
    contacts = MembershipContactsModel(tmp_path / "private" / "memberships.json")
    assert contacts.phone_of(fresh) == "", "新物品继承了旧手机号（串号）"
    assert contacts.phone_of(old) == "", "删掉的物品还留着手机号"


def test_panel_delete_item_clears_phone_before_recreating(sandbox, monkeypatch) -> None:
    """真实面板删除入口必须自行清理磁盘号码，测试不代调 forget。"""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QMessageBox

    from src.ui.panels.inventory_panel import InventoryPanel

    dm = DataManager(sandbox)
    old = dm.inventory.add_item({"name": "旧会员", "quantity": 1})
    assert isinstance(old, str) and old.startswith("i_") and old[2:].isdigit()
    assert dm.inventory.save() is True
    private = sandbox / "private" / "memberships.json"
    dm.membership_contacts.set_phone(old, "13800000000")
    assert dm.membership_contacts.save() is True
    assert MembershipContactsModel(private).phone_of(old) == "13800000000"
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    panel = SimpleNamespace(_dm=dm, _refresh=lambda: None)

    InventoryPanel._delete_item(panel, old)

    assert all(item["id"] != old for item in dm.inventory.items)
    assert all(item["id"] != old for item in InventoryModel(sandbox / "inventory.json").items)
    assert MembershipContactsModel(private).phone_of(old) == ""
    fresh = dm.inventory.add_item({"name": "新会员", "quantity": 1})
    assert isinstance(fresh, str) and fresh.startswith("i_") and fresh[2:].isdigit()
    assert fresh != old
    assert dm.inventory.save() is True
    saved = InventoryModel(sandbox / "inventory.json")
    added = [item for item in saved.items if item["id"] == fresh]
    assert len(added) == 1
    assert added[0]["name"] == "新会员"
    assert added[0]["quantity"] == 1
    assert MembershipContactsModel(private).phone_of(fresh) == ""


def test_cli_delete_item_clears_the_private_phone(sandbox) -> None:
    """CLI 的 `delete_item` 也要清私有文件（那是 AI / TG 那条写入路径）。"""
    from helpers import read_json, run

    assert run('add_item --name "网盘会员" --category "虚拟品类" --quantity 1').startswith("OK")
    items = read_json(sandbox, "inventory.json")["items"]
    assert len(items) == 1
    iid = items[0]["id"]
    assert isinstance(iid, str) and iid.startswith("i_") and iid[2:].isdigit()
    assert items[0]["name"] == "网盘会员"
    assert run('add_item --name "保留会员" --category "虚拟品类" --quantity 1').startswith("OK")
    others = [item for item in read_json(sandbox, "inventory.json")["items"] if item["id"] != iid]
    assert len(others) == 1
    other_id = others[0]["id"]
    assert isinstance(other_id, str) and other_id.startswith("i_") and other_id[2:].isdigit()
    private = sandbox / "private" / "memberships.json"
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_text(json.dumps({"_version": 1, "contacts": {
        iid: {"phone": "13800000000"}, other_id: {"phone": "13900000000"}}}), encoding="utf-8")
    before = read_json(sandbox, "private/memberships.json")["contacts"]
    assert before[iid]["phone"] == "13800000000"
    assert before[other_id]["phone"] == "13900000000"

    assert run(f"delete_item --id {iid}").startswith("OK")
    after = read_json(sandbox, "private/memberships.json")["contacts"]
    assert iid not in after
    assert after == {other_id: before[other_id]}
    remaining = read_json(sandbox, "inventory.json")["items"]
    assert all(item["id"] != iid for item in remaining)
    assert [item["id"] for item in remaining] == [other_id]
    assert remaining[0]["name"] == "保留会员"
