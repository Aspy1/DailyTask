"""衣物状态：穿了几天 / 该洗了（C 类第 4 项，用户用例表第 13/22 条）。

用户用例：
- 第 13 条："毛巾两条 一条蓝色一条黄色 在晾衣架上" → 备注问"是否正确初始化提醒清洗的日程表"
- 第 22 条："我把衣柜3最里面的蓝色床单换来用了 记得提醒我洗之前的蓝色床单"

两个设计选择：
1. **不存"穿了几天"计数器** —— 计数器要有人记得每天 +1（漏一天就错，跨天/跨设备必错 ✗）；
   存"从哪天开始穿"的日期，天数**每次算** ✓（和 `runs_out_on` 同一思路）
2. **"该洗了"走「今日提示」**（`services/hints.py`），**不进物品状态** ——
   状态那套是"库存够不够"（充足/不足/需购），跟"该不该洗"是两回事 ✓
"""

import json

from src.models.inventory import needs_wash_now, worn_days, worn_since_date
from src.services.hints import wash_hints
from tests.helpers import run


def test_worn_since_date_is_computed_by_code() -> None:
    import datetime

    assert worn_since_date(3, datetime.date(2026, 10, 18)) == "2026-10-15"
    assert worn_since_date(0, datetime.date(2026, 10, 18)) == "2026-10-18"
    assert worn_since_date(3, datetime.date(2026, 3, 2)) == "2026-02-27"
    assert worn_since_date(1, datetime.date(2024, 3, 1)) == "2024-02-29"
    assert worn_since_date(3, datetime.date(2026, 1, 2)) == "2025-12-30"

    # 负值沿用日期减法契约：得到未来日期，不取绝对值或截断为 0。
    assert worn_since_date(-3, datetime.date(2026, 10, 18)) == "2026-10-21"
    assert worn_since_date(-1, datetime.date(2026, 4, 30)) == "2026-05-01"
    assert worn_since_date(-1, datetime.date(2026, 12, 31)) == "2027-01-01"


def test_worn_days_is_derived_not_counted() -> None:
    """天数从起始日**算出来**（老数据没这个字段 → `None`，不是 0）。"""
    import datetime

    today = datetime.date(2026, 10, 18)
    assert worn_days({"worn_since": "2026-10-15"}, today) == 3
    assert worn_days({"worn_since": "2026-10-18"}, today) == 0

    # 未来起始日保留负天数，不取绝对值或截断为 0；跨月、跨年同理。
    assert worn_days({"worn_since": "2026-10-21"}, today) == -3
    assert worn_days({"worn_since": "2026-05-01"}, datetime.date(2026, 4, 30)) == -1
    assert worn_days({"worn_since": "2027-01-01"}, datetime.date(2026, 12, 31)) == -1

    # 独立日历期望：闰年跨过 2 月 29 日多算一天，平年对照只算一天。
    assert worn_days({"worn_since": "2024-02-28"}, datetime.date(2024, 3, 1)) == 2
    assert worn_days({"worn_since": "2024-02-29"}, datetime.date(2024, 3, 1)) == 1
    assert worn_days({"worn_since": "2026-02-28"}, datetime.date(2026, 3, 1)) == 1
    assert worn_days({"worn_since": "2024-02-29"}, datetime.date(2024, 2, 28)) == -1
    assert worn_days({"worn_since": "2026-02-29"}, datetime.date(2026, 3, 1)) is None

    assert worn_days({}, today) is None
    assert worn_days({"worn_since": "不是日期"}, today) is None


def test_needs_wash_now_explicit_or_by_days() -> None:
    import datetime

    today = datetime.date(2026, 10, 18)
    assert needs_wash_now({"needs_wash": True}, today) is True, "显式标了就该洗"
    assert needs_wash_now({"worn_since": "2026-10-15", "wash_after_days": 3}, today) is True
    assert needs_wash_now({"worn_since": "2026-10-17", "wash_after_days": 3}, today) is False
    assert needs_wash_now({}, today) is False, "什么都没记 → 不提示"

    # 显式标志与日期规则是 OR：False 不覆盖到期规则，True 不受未到期限制。
    for explicit, worn_since, expected in (
        (False, "2026-10-16", False),  # 未到阈值：2 天
        (False, "2026-10-15", True),   # 恰好到期：3 天
        (False, "2026-10-14", True),   # 超过阈值：4 天
        (True, "2026-10-16", True),
        (True, "2026-10-15", True),
        (True, "2026-10-14", True),
    ):
        item = {
            "needs_wash": explicit,
            "worn_since": worn_since,
            "wash_after_days": 3,
        }
        assert needs_wash_now(item, today) is expected, (
            f"needs_wash={explicit}, worn_since={worn_since}, wash_after_days=3"
        )


def test_wash_hints_only_for_items_needing_wash(monkeypatch) -> None:
    import datetime

    from src.models import inventory

    class FixedDate(datetime.date):
        @classmethod
        def today(cls):
            return cls(2026, 10, 18)

    monkeypatch.setattr(inventory, "date", FixedDate)
    hints = wash_hints([
        {"id": "i_1", "name": "毛巾", "needs_wash": True},
        {"id": "i_2", "name": "牙膏", "needs_wash": False},
        # 没有显式标志：仅靠穿着天数恰好到期，提示层也必须给出提醒。
        {"id": "i_3", "name": "床单", "worn_since": "2026-10-15", "wash_after_days": 3},
        {"id": "i_4", "name": "衬衫", "worn_since": "2026-10-16", "wash_after_days": 3},
    ])
    assert [hint.key for hint in hints] == ["wash.i_1", "wash.i_3"]
    assert "毛巾" in hints[0].text
    assert "床单" in hints[1].text
    assert wash_hints([]) == []


def _item(sandbox) -> dict:
    return json.loads((sandbox / "inventory.json").read_text(encoding="utf-8"))["items"][0]


def test_commands_set_and_clear_the_wash_state(sandbox, monkeypatch) -> None:
    import datetime

    from src.models import inventory

    class FixedDate(datetime.date):
        @classmethod
        def today(cls):
            return cls(2026, 10, 18)

    monkeypatch.setattr(inventory, "date", FixedDate)
    assert run('add_item --name "毛巾" --quantity 2 --location "晾衣架"').startswith("OK")
    original = _item(sandbox)
    iid = original["id"]
    assert original["name"] == "毛巾"
    assert original["quantity"] == 2
    assert original["location"] == "晾衣架"

    assert run(f'update_item --id {iid} --worn-days 0 --needs-wash yes').startswith("OK")
    item = _item(sandbox)
    assert item["needs_wash"] is True
    assert item["worn_since"] == "2026-10-18"
    assert needs_wash_now(item) is True

    assert run(f'update_item --id {iid} --needs-wash no').startswith("OK")
    cleared = _item(sandbox)
    assert cleared["needs_wash"] is False
    assert cleared["worn_since"] == "2026-10-18"
    for field in ("id", "name", "quantity", "location"):
        assert cleared[field] == original[field], field
    assert needs_wash_now(cleared) is False, "洗好了就不该再提示"
