"""日期驱动的状态必须**跨天生效**（三种日期都算）—— 2026-10-19 审查 R3 的回归。

病根：`derive_status()` 早就支持三种日期（会员到期 / 保质期 `expires_on` / 预计用完
`runs_out_on`），但**入口**只认会员那一种：
`has_expiry()` 只看 `membership.expires_on`，于是 `load()` 与 `effective_status()`
对顶层日期一律走"用存下来的 `status`"——存盘时是"充足"，日期过了也还是"充足"。
界面、AI 摘要、补货、每日提醒**全都漏报**，重启也治不好。

所以这里测的是**跨天**：先存一个未来的日期，再把 `today` 推到日期之后。
"""

import json
from datetime import date, timedelta

import pytest

from src.models.inventory import InventoryModel
from src.services.ai_prompts import inventory_prompt

TODAY = date(2026, 10, 19)
SOON = (TODAY + timedelta(days=3)).isoformat()      # 3 天后 → 在 7 天提醒窗口内
PAST = (TODAY - timedelta(days=1)).isoformat()      # 昨天 → 已经过了
FUTURE = (TODAY + timedelta(days=30)).isoformat()
DATE_STATUS_BOUNDARIES = [
    pytest.param(-30, "充足", id="outside-warning-window"),
    pytest.param(-1, "不足", id="day-before-expiry"),
    pytest.param(0, "不足", id="expiry-day"),
    pytest.param(1, "需购", id="day-after-expiry"),
]


def _item(**extra: object) -> dict:
    return {"id": "i_001", "name": "布洛芬", "quantity": 5, "min_quantity": 1,
            "unit": "盒", "status": "充足", **extra}


# ── 判定：三种日期都算"日期驱动" ────────────────────────────

@pytest.mark.parametrize("field", ["membership", "expires_on", "runs_out_on"])
@pytest.mark.parametrize(
    ("value", "has_time", "derived", "effective"),
    [
        pytest.param(SOON, True, "不足", "不足", id="iso-soon"),
        pytest.param(PAST, True, "需购", "需购", id="iso-expired"),
        pytest.param(FUTURE, True, "充足", "充足", id="iso-future"),
        pytest.param(f"{SOON}T12:00:00", True, "不足", "不足", id="datetime-prefix"),
        pytest.param("", False, "充足", "需购", id="empty-string"),
        pytest.param(None, False, "充足", "需购", id="null"),
        pytest.param("not-a-date", True, "充足", "充足", id="invalid-text"),
        pytest.param("2026-02-30", True, "充足", "充足", id="invalid-calendar-date"),
    ],
)
def test_has_time_status_covers_all_three_dates(
    field: str, value: object, has_time: bool, derived: str, effective: str,
) -> None:
    """入口认非空值；解析失败回退数量，空值则保留存盘状态。"""
    date_value = {"expires_on": value} if field == "membership" else value
    item = _item(**{field: date_value}, status="需购")
    assert InventoryModel.has_time_status(item) is has_time
    assert InventoryModel.derive_status(item, TODAY) == derived
    assert InventoryModel.effective_status(item, TODAY) == effective


def test_has_time_status_without_date_fields() -> None:
    item = _item(status="需购")
    assert InventoryModel.has_time_status(item) is False
    assert InventoryModel.derive_status(item, TODAY) == "充足"
    assert InventoryModel.effective_status(item, TODAY) == "需购"


@pytest.mark.parametrize(
    ("membership_date", "expiry_date", "runs_out_date", "expected"),
    [
        pytest.param(FUTURE, PAST, PAST, "充足", id="membership-future-wins"),
        pytest.param(SOON, PAST, PAST, "不足", id="membership-soon-wins"),
        pytest.param(PAST, FUTURE, FUTURE, "需购", id="membership-expired-wins"),
        pytest.param(None, FUTURE, PAST, "充足", id="expiry-future-wins"),
        pytest.param(None, SOON, PAST, "不足", id="expiry-soon-wins"),
        pytest.param(None, PAST, FUTURE, "需购", id="expiry-expired-wins"),
        pytest.param("not-a-date", SOON, PAST, "不足", id="invalid-membership-fallback"),
        pytest.param("", SOON, PAST, "不足", id="empty-membership-fallback"),
        pytest.param("not-a-date", "2026-02-30", SOON, "不足", id="invalid-dates-fallback"),
        pytest.param(None, "", SOON, "不足", id="empty-dates-fallback"),
    ],
)
def test_coexisting_dates_use_first_parseable_source(
    membership_date: str | None, expiry_date: str, runs_out_date: str, expected: str,
) -> None:
    """沿用实际优先级：会员 → 保质期 → 用完日，而非挑最早或最严重。"""
    item = _item(
        membership={"expires_on": membership_date},
        expires_on=expiry_date,
        runs_out_on=runs_out_date,
    )
    assert InventoryModel.has_time_status(item) is True
    assert InventoryModel.derive_status(item, TODAY) == expected
    assert InventoryModel.effective_status(item, TODAY) == expected


# ── 跨天：顶层日期必须生效 ──────────────────────────────────

@pytest.mark.parametrize("method", ["derive_status", "effective_status"])
@pytest.mark.parametrize(("day_offset", "expected"), DATE_STATUS_BOUNDARIES)
def test_expires_on_takes_effect_after_the_date_passes(
    method: str, day_offset: int, expected: str,
) -> None:
    """⭐ 到期前一天及当天仍为临期，次日才需购；两个接口均不得修改输入。"""
    item = _item(expires_on=TODAY.isoformat())
    snapshot = item.copy()
    today = TODAY + timedelta(days=day_offset)
    assert getattr(InventoryModel, method)(item, today) == expected
    assert item == snapshot


@pytest.mark.parametrize("method", ["derive_status", "effective_status"])
@pytest.mark.parametrize(("day_offset", "expected"), DATE_STATUS_BOUNDARIES)
def test_runs_out_on_takes_effect_after_the_date_passes(
    method: str, day_offset: int, expected: str,
) -> None:
    """⭐ 预计用完日前及当天不需购，次日才需购；两个接口均不得修改输入。"""
    item = _item(runs_out_on=TODAY.isoformat())
    snapshot = item.copy()
    today = TODAY + timedelta(days=day_offset)
    assert getattr(InventoryModel, method)(item, today) == expected
    assert item == snapshot


def test_manual_status_is_still_respected_without_dates() -> None:
    """⚠ 没有日期的手动 `status` 不能被自动推导覆盖（那是 2026-10-18 抓到的回归）。"""
    item = _item(status="需购")           # 手动标成需购，但数量其实够
    assert InventoryModel.effective_status(item, TODAY) == "需购"


@pytest.mark.parametrize("field", ["membership", "expires_on", "runs_out_on"])
def test_ignore_low_stock_still_exempts(field: str) -> None:
    """三类日期在同一记录上对照豁免开关：关闭时需购，开启时保留充足。"""
    date_value = {"expires_on": PAST} if field == "membership" else PAST
    item = _item(**{field: date_value}, ignore_low_stock=False)
    assert InventoryModel.effective_status(item, TODAY) == "需购"
    item["ignore_low_stock"] = True
    assert InventoryModel.effective_status(item, TODAY) == "充足"


# ── 真实出口：补货 / 重载 / 摘要 ─────────────────────────────

def test_restock_reload_and_prompt_see_the_expired_item(tmp_path, monkeypatch) -> None:
    """先确认盘上充足，再跨日重载；补货和摘要必须对应同一物品。"""
    today = TODAY

    class FrozenDate(date):
        @classmethod
        def today(cls) -> date:
            return today

    monkeypatch.setattr("src.models.inventory.date", FrozenDate)
    expires_on = TODAY + timedelta(days=30)
    path = tmp_path / "inventory.json"
    model = InventoryModel(path)
    sufficient_id = model.add_item({
        "name": "抽纸", "category": "日常消耗品", "quantity": 5, "unit": "包",
    })
    expired_id = model.add_item({
        "name": "蒲地蓝", "category": "日常消耗品", "quantity": 5,
        "unit": "盒", "expires_on": expires_on.isoformat(),
    })
    model.save()

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert {it["id"]: it["status"] for it in saved["items"]} == {
        sufficient_id: "充足", expired_id: "充足",
    }
    assert model.need_restock == []

    today = expires_on + timedelta(days=1)
    later = InventoryModel(path)
    assert {it["id"]: it["status"] for it in later.items} == {
        sufficient_id: "充足", expired_id: "需购",
    }                                                   # ① 读盘时就重算了
    assert [it["id"] for it in later.need_restock] == [expired_id]  # ② 补货列表

    lines = inventory_prompt(later).splitlines()
    for iid, name, unit, status in (
        (sufficient_id, "抽纸", "包", "充足"),
        (expired_id, "蒲地蓝", "盒", "需购"),
    ):
        item_lines = [line.strip() for line in lines
                      if line.lstrip().startswith(f"[{iid}] ")]
        assert len(item_lines) == 1
        # ③ 每条摘要的 ID、名称、余量、状态必须对应。
        assert item_lines[0].startswith(f"[{iid}] {name} 5{unit} - {status}")
