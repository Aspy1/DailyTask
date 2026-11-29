"""「预估用完日」驱动状态（C 类第 1 项，用户用例表第 7/8 条）。

用户口径："估算大约还能用半年 / 预估还能用一个月" —— 现在只能落在 `notes` 里 ✗，
补上 `runs_out_on` 后**形状与会员到期日完全一致**（复用同一套"到期日驱动状态"）：

- 日期由**命令面**算（`--runs-out-months N`），不让模型做日期算术
- 已过 → 需购 · 7 天内 → 不足 · 否则充足
- `need_restock()` 自动带上它 → 托盘 + 邮件提醒照旧
"""

from datetime import date

import pytest

from src.models.inventory import InventoryModel, runs_out_date
from tests.helpers import read_json, run


@pytest.fixture(autouse=True)
def _fixed_inventory_date(monkeypatch) -> None:
    class FixedDate(date):
        @classmethod
        def today(cls) -> date:
            return cls(2026, 1, 1)

    monkeypatch.setattr("src.models.inventory.date", FixedDate)


def _item(sandbox) -> dict:
    import json

    return json.loads((sandbox / "inventory.json").read_text(encoding="utf-8"))["items"][0]


def test_runs_out_date_is_computed_by_code() -> None:
    """日期算术交给代码（30 天/月近似），不让模型算。"""
    today = date(2026, 1, 1)
    assert runs_out_date(6, today) == "2026-06-30"
    assert runs_out_date(1, today) == "2026-01-31"
    assert runs_out_date(0, today) == "2026-01-01"
    assert runs_out_date(1, date(2024, 2, 1)) == "2024-03-02"
    assert runs_out_date(1, date(2023, 2, 1)) == "2023-03-03"
    assert runs_out_date(1, date(2026, 12, 15)) == "2027-01-14"


def test_add_item_with_runs_out_months_sets_date_and_status(sandbox) -> None:
    result = run('add_item --name "垃圾袋" --quantity 130 --runs-out-months 6')
    assert result.startswith("OK")
    assert len(read_json(sandbox, "inventory.json")["items"]) == 1
    item = _item(sandbox)
    assert result.split()[:3] == ["OK", "add_item", item["id"]]
    assert item["name"] == "垃圾袋"
    assert item["quantity"] == 130
    assert item["runs_out_on"] == runs_out_date(6), "要存成算好的日期"
    assert item["runs_out_on"] == "2026-06-30"
    assert item["status"] == "充足", "还有半年 → 充足"


def test_runs_out_in_the_past_means_need_to_buy(sandbox) -> None:
    result = run('add_item --name "鱼油" --quantity 1 --runs-out 2020-01-01')
    assert result.startswith("OK")
    assert len(read_json(sandbox, "inventory.json")["items"]) == 1
    item = _item(sandbox)
    assert result.split()[:3] == ["OK", "add_item", item["id"]]
    assert item["name"] == "鱼油"
    assert item["runs_out_on"] == "2020-01-01"
    assert _item(sandbox)["status"] == "需购", "已过预估用完日 → 需购"


@pytest.mark.parametrize(
    ("runs_out_on", "expected_status"),
    [("2025-12-31", "需购"), ("2026-01-01", "不足")],
)
def test_runs_out_past_and_today_boundary(
    sandbox, runs_out_on: str, expected_status: str,
) -> None:
    result = run(f'add_item --name "鱼油边界" --quantity 1 --runs-out {runs_out_on}')
    assert result.startswith("OK")
    assert len(read_json(sandbox, "inventory.json")["items"]) == 1
    item = _item(sandbox)
    assert result.split()[:3] == ["OK", "add_item", item["id"]]
    assert item["name"] == "鱼油边界"
    assert item["runs_out_on"] == runs_out_on
    assert item["status"] == expected_status


def test_runs_out_soon_means_low_stock(sandbox) -> None:
    """`runs_out_date(0)` = 今天 → 在 7 天警示窗内 → 不足。"""
    result = run('add_item --name "抽纸" --quantity 5 --runs-out-months 0')
    assert result.startswith("OK")
    assert len(read_json(sandbox, "inventory.json")["items"]) == 1
    item = _item(sandbox)
    assert result.split()[:3] == ["OK", "add_item", item["id"]]
    assert item["name"] == "抽纸"
    assert item["quantity"] == 5
    assert item["runs_out_on"] == "2026-01-01"
    assert _item(sandbox)["status"] == "不足"


@pytest.mark.parametrize(
    ("runs_out_on", "expected_status"),
    [("2026-01-08", "不足"), ("2026-01-09", "充足")],
)
def test_runs_out_warning_window_boundary(
    sandbox, runs_out_on: str, expected_status: str,
) -> None:
    result = run(f'add_item --name "抽纸边界" --quantity 5 --runs-out {runs_out_on}')
    assert result.startswith("OK")
    assert len(read_json(sandbox, "inventory.json")["items"]) == 1
    item = _item(sandbox)
    assert result.split()[:3] == ["OK", "add_item", item["id"]]
    assert item["name"] == "抽纸边界"
    assert item["runs_out_on"] == runs_out_on
    assert item["status"] == expected_status


def test_runs_out_beats_quantity_when_present(sandbox) -> None:
    """有预估用完日时**按日期算**（与会员到期日同一口径），数量不再是依据。"""
    result = run('add_item --name "茶包" --quantity 999 --runs-out 2020-01-01')
    assert result.startswith("OK")
    assert len(read_json(sandbox, "inventory.json")["items"]) == 1
    item = _item(sandbox)
    assert result.split()[:3] == ["OK", "add_item", item["id"]]
    assert item["name"] == "茶包"
    assert item["runs_out_on"] == "2020-01-01"
    assert item["quantity"] == 999
    assert item["status"] == "需购"


@pytest.mark.parametrize(
    ("quantity", "runs_out_on", "expected_status"),
    [(999, None, "充足"), (0, None, "需购"), (0, "2026-06-30", "充足")],
)
def test_runs_out_date_and_quantity_controls(
    sandbox, quantity: int, runs_out_on: str | None, expected_status: str,
) -> None:
    date_arg = f" --runs-out {runs_out_on}" if runs_out_on else ""
    result = run(f'add_item --name "茶包对照" --quantity {quantity}{date_arg}')
    assert result.startswith("OK")
    assert len(read_json(sandbox, "inventory.json")["items"]) == 1
    item = _item(sandbox)
    assert result.split()[:3] == ["OK", "add_item", item["id"]]
    assert item["name"] == "茶包对照"
    assert item["quantity"] == quantity
    assert item.get("runs_out_on") == runs_out_on
    assert item["status"] == expected_status


def test_update_item_can_set_runs_out(sandbox) -> None:
    result = run('add_item --name "洗衣粉" --quantity 2')
    assert result.startswith("OK")
    assert len(read_json(sandbox, "inventory.json")["items"]) == 1
    before = _item(sandbox)
    assert result.split()[:3] == ["OK", "add_item", before["id"]]
    assert before["name"] == "洗衣粉"
    assert before["quantity"] == 2
    assert before["status"] == "充足"
    iid = _item(sandbox)["id"]
    result = run(f'update_item --id {iid} --runs-out 2025-12-31')
    assert result.startswith("OK")
    assert result.split()[:3] == ["OK", "update_item", iid]
    expired = _item(sandbox)
    assert expired["runs_out_on"] == "2025-12-31"
    assert expired["status"] == "需购"
    assert expired["quantity"] == before["quantity"]
    assert run(f'update_item --id {iid} --runs-out-months 1').startswith("OK")
    assert _item(sandbox)["runs_out_on"] == runs_out_date(1)
    assert len(read_json(sandbox, "inventory.json")["items"]) == 1
    updated = _item(sandbox)
    assert updated["runs_out_on"] == "2026-01-31"
    assert updated["status"] == "充足"
    for key in ("id", "name", "quantity", "unit", "category", "notes", "created_at"):
        assert updated[key] == before[key]


def test_runs_out_item_shows_up_in_restock(sandbox) -> None:
    """到点的东西要进 `need_restock`（→ 托盘 + 邮件提醒）。"""
    run('add_item --name "过期鱼油" --quantity 1 --runs-out 2020-01-01')
    assert "过期鱼油" in run("need_restock")
    assert InventoryModel  # 模型可用（导入自检）
