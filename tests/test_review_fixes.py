"""复盘整改的回归测试（分支 dev-opencode-ds4.1，2026-11-25）。

每个用例对应 `复盘记录/opencode/整改清单.md` 里的一行，命名带复盘编号。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


# ── 1911: count_to 起点 float / 终点 int 时 QVariantAnimation 不插值 ─────────


def test_count_to_int_target_animates(qapp) -> None:
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QLabel

    from src.ui import animations

    label = QLabel("1")
    anim = animations.count_to(label, 10, duration=30)
    assert anim is not None, "整数目标也要能动画（旧实现返回动画但 valueChanged 为 0 次）"
    assert isinstance(anim.startValue(), float)
    assert isinstance(anim.endValue(), float), "终点必须是 float，否则 QVariantAnimation 不插值"
    loop = QEventLoop()
    QTimer.singleShot(200, loop.quit)
    loop.exec()
    assert label.text() == "10"


# ── 1918: PanelSlot.notify 在未构造时忽略 decided=False ────────────────────


def test_panel_slot_drops_decided_false_while_unbuilt(qapp) -> None:
    from PySide6.QtWidgets import QLabel

    from src.ui.components.panel_factory import PanelSlot

    refreshed: list[str] = []
    slot = PanelSlot("k", lambda: QLabel("p"), lambda panel, event: refreshed.append(event))
    slot.notify("skip", decided=False)
    assert slot._pending == [], "调用方判定不该刷的事件不该进待办队列"
    slot.notify("keep", decided=True)
    assert slot._pending == ["keep"]
    slot.panel()
    assert refreshed == ["keep"]


# ── 2065: ai_eval._counts 直接索引 run["reworked"]，缺键就崩 ───────────────


def test_ai_eval_counts_tolerates_missing_fields() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    from scripts import ai_eval

    runs = [{"error": "", "met": 1, "total": 2}]          # 没有 reworked / double_effect
    counts = ai_eval._counts(runs)
    assert counts["goals"] == 1 and counts["total"] == 2
    assert counts["reworked"] == 0 and counts["doubled"] == 0
    agg = ai_eval._aggregate(runs)
    assert agg["runs"] == 1 and agg["failed_runs"] == 0


# ── 1998/1999: 缺指标时 decide 的字典少键，main 打印 KeyError ──────────────


def test_decision_missing_indicator_keeps_schema() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    from scripts import perf_sqlite_decision as dec

    rows = [{"label": "单条完成·10k", "p95_improvement_pct": 100.0}]
    verdict = dec.decide(rows)
    for item in verdict["results"]:
        # main 的打印格式依赖这三个键
        assert "budget_pct" in item and "improvement_pct" in item
        shown = "未测" if item["improvement_pct"] is None else f"{item['improvement_pct']:+.1f}%"
        assert shown
        assert f"{item['budget_pct']:+.0f}%"
    assert verdict["passed"] == 1 and verdict["total"] == 4


# ── 2002: time_slot 为 None / "3" 时 add_plan_to_slots 抛 TypeError ────────


@pytest.mark.parametrize("bad,expected_slot", [
    (None, None), ("3", 3), (3.9, 3), (True, None), ("x", None), (0, None), (7, None),
])
def test_add_plan_to_slots_tolerates_dirty_time_slot(bad, expected_slot) -> None:
    from src.ui.widgets.schedule_slots import add_plan_to_slots

    slots = {i: [] for i in range(1, 7)}
    add_plan_to_slots(slots, {"title": "x", "time_slot": bad})
    got = [k for k, v in slots.items() if v]
    assert got == ([] if expected_slot is None else [expected_slot])


# ── 1954: _pick 接受未知 key，界面变空白 ──────────────────────────────────


def test_category_filter_ignores_unknown_key(qapp) -> None:
    from src.ui.widgets.schedule_filter import LIFE, CategoryFilter

    picked: list[str] = []
    f = CategoryFilter(on_change=picked.append)
    f._pick(LIFE)
    assert f.value == LIFE
    f._pick("weird")
    assert f.value == LIFE, "未知 key 不该改变当前档位"
    assert picked == [LIFE], "未知 key 不该触发回调"
