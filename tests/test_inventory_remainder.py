"""精确余量（`remaining_doses`）必须**贯穿所有读取端** —— 2026-10-19 审查 R2 的回归。

病根：底层"1 盒 24 片扣 1 片"的算法已经修好（`remaining_doses=23` 存对了），
但**读取端各自重算**：界面拿 `quantity × doses_per_unit` 拼字符串、`lookup_item`
也一样、AI 摘要只给盒数 —— 于是三处都显示 `0盒`，用户和模型都以为没库存了。

所以这里测的是**链路**：扣减 → 界面 / 查询 / 提示词 → 重新载入，
四个出口都必须报出"还剩 23"。
"""

from src.models.inventory import InventoryModel
from src.services.ai_prompts import inventory_prompt
from src.ui.panels.inventory_text import quantity_text

# 1 盒 24 片（真实用例：布洛芬这类药）
PACK = {"name": "布洛芬", "category": "日常消耗品", "quantity": 1,
        "unit": "盒", "doses_per_unit": 24, "min_doses": 5}


# ── 纯口径 ──────────────────────────────────────────────────

def test_stock_parts_splits_boxes_and_loose() -> None:
    item = {**PACK, "remaining_doses": 23}
    assert InventoryModel.stock_parts(item) == (0, 23, 24)
    item = {**PACK, "remaining_doses": 48}
    assert InventoryModel.stock_parts(item) == (2, 0, 24)
    item = {**PACK, "remaining_doses": 47}
    assert InventoryModel.stock_parts(item) == (1, 23, 24)


def test_stock_text_says_the_loose_doses_out_loud() -> None:
    """"0 盒"必须带上散片 —— 否则读起来就是"没了"。"""
    assert "23" in InventoryModel.stock_text({**PACK, "remaining_doses": 23})
    assert InventoryModel.stock_text({**PACK, "remaining_doses": 23}) == "0盒（剩 23 片）"
    assert InventoryModel.stock_text({**PACK, "remaining_doses": 48}) == "2盒"
    assert InventoryModel.stock_text({**PACK, "remaining_doses": 47}) == "1盒（剩 23 片）"
    # 没分装的老数据：就是件数，不加括号
    plain = {"name": "抽纸", "quantity": 3, "unit": "包"}
    assert InventoryModel.stock_text(plain) == "3包"


def test_stock_parts_falls_back_for_old_data_without_remaining_doses() -> None:
    """缺字段时只读回退；显式零余量不得重新算成整盒。"""
    legacy = dict(PACK)
    before = dict(legacy)
    assert InventoryModel.stock_parts(legacy) == (1, 0, 24)
    assert legacy == before
    assert "remaining_doses" not in legacy

    empty = {**PACK, "remaining_doses": 0}
    before_empty = dict(empty)
    assert InventoryModel.stock_parts(empty) == (0, 0, 24)
    assert empty == before_empty


# ── 链路：四个出口 + 重新载入 ────────────────────────────────

def test_remainder_reaches_ui_query_and_prompt(qapp, sandbox) -> None:
    """⭐ 扣减 1 片之后：界面 / `lookup_item` / AI 摘要都必须是"还剩 23"。"""
    from helpers import run

    from src.i18n.loader import tr

    # 无关物品也带有 23，且排在目标前面，不能靠数字或列表下标蒙混过关。
    assert run('add_item --name "抽纸" --category "日常消耗品" --quantity 23 '
               '--unit "包"').startswith("OK")
    assert run('add_item --name "布洛芬" --category "日常消耗品" --quantity 1 '
               '--unit "盒" --doses-per-unit 24 --min-doses 5').startswith("OK")
    model = InventoryModel(sandbox / "inventory.json")
    matches = [item for item in model.items if item["name"] == PACK["name"]]
    assert len(matches) == 1, model.items
    iid = matches[0]["id"]
    out = run(f"consume --id {iid} --amount 1")
    assert out.startswith("OK") and "23" in out, out

    # ① CLI 查询：限定目标物品，核对完整数量及单位，不依赖输出的换行格式。
    looked = run('lookup_item --name "布洛芬"')
    assert PACK["name"] in looked, looked
    assert "抽纸" not in looked, looked
    assert "0盒（剩 23 片）" in looked, looked

    # ② 界面数量展示函数；重新载入后仍按真实 ID 定位，核对真值及完整文案。
    model = InventoryModel(sandbox / "inventory.json")
    matches = [item for item in model.items if item["id"] == iid]
    assert len(matches) == 1, model.items
    item = matches[0]
    assert item["name"] == PACK["name"]
    assert item["remaining_doses"] == 23
    assert item["quantity"] == 0
    assert item["unit"] == "盒"
    assert item["doses_per_unit"] == 24
    assert quantity_text(item) == tr("panel.inventory.qty_with_doses", n=0, doses=23)

    # ③ AI 摘要：只检查目标 ID 对应行，数量表达必须精确到单位和边界。
    prompt = inventory_prompt(model)
    prompt_lines = [line.strip() for line in prompt.splitlines()
                    if line.lstrip().startswith(f"[{iid}] ")]
    assert len(prompt_lines) == 1, prompt
    assert prompt_lines[0].startswith(f"[{iid}] 布洛芬 0盒（剩 23 片） "), prompt_lines[0]


def test_remainder_survives_a_save_and_reload(sandbox) -> None:
    """存盘 → 重新读盘：余量不丢、不回到"盒数 × 每盒片数"。"""
    from src.i18n.loader import tr

    path = sandbox / "inventory.json"
    model = InventoryModel(path)
    # 无关物品排在目标前面且也有 23，不能靠下标或数字子串通过。
    unrelated_id = model.add_item({"name": "抽纸", "quantity": 23, "unit": "包"})
    assert isinstance(unrelated_id, str) and unrelated_id, "add_item: 无关物品未返回有效 ID"
    iid = model.add_item(dict(PACK))
    assert isinstance(iid, str) and iid, "add_item: 目标物品未返回有效 ID"
    assert iid != unrelated_id, "add_item: 目标 ID 与无关物品重复"
    added = [item for item in model.items if item["id"] == iid]
    assert len(added) == 1, ("add_item: 目标记录不唯一或不存在", model.items)
    assert added[0]["name"] == PACK["name"], "add_item: 返回 ID 未指向目标物品"
    assert added[0]["remaining_doses"] == 24, "add_item: 初始片数错误"
    assert model.consume_doses(iid, 1) == 23, "consume_doses: 扣减回执不是剩余 23 片"
    assert model.save() is True, "save: 库存保存失败"

    again = InventoryModel(path)
    matches = [item for item in again.items if item["id"] == iid]
    assert len(matches) == 1, ("reload: 目标记录不唯一或不存在", again.items)
    item = matches[0]
    assert item["name"] == PACK["name"], "reload: 目标 ID 对应物品错误"
    assert item["remaining_doses"] == 23, "reload: 精确余量丢失"
    assert item["quantity"] == 0
    assert item["unit"] == "盒"
    assert item["doses_per_unit"] == 24
    assert InventoryModel.stock_text(item) == "0盒（剩 23 片）"
    assert quantity_text(item) == tr("panel.inventory.qty_with_doses", n=0, doses=23)
