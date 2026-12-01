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
    """只列出已过期和 7 天警示窗内的物品，排除第 8 天的对照。"""
    cases = {
        "过期鱼油": ("2020-01-01", "需购"),
        "将用完抽纸": ("2026-01-08", "不足"),
        "充足茶包": ("2026-01-09", "充足"),
    }
    added_ids = {}
    for name, (runs_out_on, _status) in cases.items():
        result = run(
            f'add_item --name "{name}" --quantity 999 --runs-out {runs_out_on}'
        )
        fields = result.split()
        assert fields[:2] == ["OK", "add_item"]
        assert len(fields) >= 3
        added_ids[name] = fields[2]

    stored = read_json(sandbox, "inventory.json")["items"]
    assert len(stored) == len(cases)
    assert {item["name"] for item in stored} == set(cases)
    for item in stored:
        runs_out_on, status = cases[item["name"]]
        assert item["id"] == added_ids[item["name"]]
        assert item["runs_out_on"] == runs_out_on
        assert item["quantity"] == 999
        assert item["status"] == status

    inventory = InventoryModel(sandbox / "inventory.json")
    inventory.load()
    assert sorted((item["id"], item["name"]) for item in inventory.need_restock) == sorted([
        (added_ids["过期鱼油"], "过期鱼油"),
        (added_ids["将用完抽纸"], "将用完抽纸"),
    ])
    output = run("need_restock")
    assert "过期鱼油" in output
    assert "将用完抽纸" in output
    assert "充足茶包" not in output


@pytest.mark.parametrize(
    ("runs_out_on", "expected_status"),
    [
        ("2020-01-01", "需购"),
        ("2026-01-08", "不足"),
        ("2026-01-09", "充足"),
    ],
)
def test_runs_out_item_reaches_tray_and_email(
    sandbox, qapp, monkeypatch, runs_out_on: str, expected_status: str,
) -> None:
    """实际调用补货通知链，分别观察托盘信号和邮件出口，不连接外部服务。"""
    from src.models import inventory
    from src.services.data_manager import DataManager
    from src.services.reminder_service import ReminderService
    from src.services.settings_manager import SettingsManager

    monkeypatch.setattr("src.services.reminder_rules.date", inventory.date)
    result = run(
        f'add_item --name "日期驱动物品" --quantity 999 --runs-out {runs_out_on}'
    )
    assert result.split()[:2] == ["OK", "add_item"]
    result = run('add_item --name "充足对照物品" --quantity 999 --runs-out 2026-06-30')
    assert result.split()[:2] == ["OK", "add_item"]
    stored = read_json(sandbox, "inventory.json")["items"]
    assert len(stored) == 2
    assert {item["name"]: item["status"] for item in stored} == {
        "日期驱动物品": expected_status,
        "充足对照物品": "充足",
    }

    dm = DataManager(sandbox)
    dm.inventory.load()
    settings = SettingsManager(sandbox / "restock-notifications.ini")
    settings.load()
    settings.set("General", "reminder_enabled", "true")
    reminder = ReminderService(settings, dm)
    mails: list[tuple[str, str]] = []
    trays: list[tuple[str, str]] = []
    monkeypatch.setattr(
        reminder, "_send_email", lambda subject, body: mails.append((subject, body)),
    )
    reminder.reminder_notify.connect(lambda title, body: trays.append((title, body)))

    reminder._check_restock()

    if expected_status == "充足":
        assert trays == []
        assert mails == []
    else:
        assert len(trays) == 1
        assert len(mails) == 1
        for title, body in (trays[0], mails[0]):
            assert title == "续费 / 补买提醒"
            assert "补买提醒" in body
            assert "日期驱动物品" in body
            assert f" · {expected_status}）" in body
            assert "充足对照物品" not in body
