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
    (None, None), ("3", 3), (3.9, None), (True, None), ("x", None), (0, None), (7, None),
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


# ── 1906: _patch_environment 的 docstring 写在赋值之后，成了裸表达式 ──────────


def test_patch_environment_has_docstring() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    from scripts import ui_button_smoke

    doc = ui_button_smoke._patch_environment.__doc__
    assert doc and "副作用" in doc


# ── 2059: _seed_plain 是空函数，docstring 却声称会播种 ─────────────────────


def test_ai_eval_has_no_dead_seed_plain() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    from scripts import ai_eval

    assert not hasattr(ai_eval, "_seed_plain"), "空函数已删除（文档与实现不符）"


# ── 2017: build_index 输出恒空的 items、且用裸 open 写 ─────────────────────


def test_build_index_drops_items_and_writes_atomically(tmp_path, monkeypatch) -> None:
    import json as _json
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "scripts"))
    from scripts import build_index
    from src.models import semester_paths

    monkeypatch.setattr(build_index, "DATA", tmp_path)
    sid = semester_paths.ensure_current(tmp_path)
    folder = semester_paths.semester_dir(tmp_path, sid)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "courses.json").write_text(
        _json.dumps({"courses": [{"name": "高等数学"}]}, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "habits.json").write_text(
        _json.dumps({"habits": [{"name": "喝水"}]}, ensure_ascii=False), encoding="utf-8")

    build_index.build_index()
    data = _json.loads((tmp_path / "search_index.json").read_text(encoding="utf-8"))
    assert set(data) == {"courses", "habits"}
    assert not (tmp_path / "search_index.json.tmp").exists(), "临时文件应已被原子替换"


# ── 2007: balance_text 的“永不抛”在余额是非数字时不成立 ────────────────────


def test_balance_text_tolerates_non_numeric_balance(monkeypatch) -> None:
    from src.services import deepseek

    for bad in ("abc", {"x": 1}):
        monkeypatch.setattr(deepseek, "fetch_balance",
                            lambda key, b=bad: {"balance_infos": [{"total_balance": b}]})
        assert deepseek.balance_text("sk-x") == "未知"
    # 显式 None 表示“没有余额”，按 0 展示（而不是“未知”）
    monkeypatch.setattr(deepseek, "fetch_balance",
                        lambda key: {"balance_infos": [{"total_balance": None}]})
    assert deepseek.balance_text("sk-x") == "¥0.00"
    monkeypatch.setattr(deepseek, "fetch_balance",
                        lambda key: {"balance_infos": [{"total_balance": "12.345"}]})
    assert deepseek.balance_text("sk-x") == "¥12.35"


# ── 1984: tr 不兜 ValueError（模板格式说明写坏就崩界面） ─────────────────────


def test_tr_tolerates_bad_format_spec(monkeypatch) -> None:
    from src.i18n import loader

    t = loader.I18nLoader()
    t.load("zh-CN")
    monkeypatch.setitem(t._strings, "__probe.bad__", "值 {n:!} 结束")
    assert t.tr("__probe.bad__", n=1) == "值 {n:!} 结束"     # 原样返回，不抛
    assert t.tr("__probe.bad__", a=1) == "值 {n:!} 结束"


# ── 1928: 按住 Space 会按系统重复率连续切换 ────────────────────────────────


def test_toggle_switch_ignores_auto_repeat(qapp) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from src.ui.widgets.toggle_switch import ToggleSwitch

    sw = ToggleSwitch()
    sw.setChecked(False)
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier,
                   " ", True)
    sw.keyPressEvent(ev)
    assert sw.isChecked() is False, "自动重复不该切换"
    ev2 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " ")
    sw.keyPressEvent(ev2)
    assert sw.isChecked() is True


# ── 1877: gen_design_tokens 在 DOC_FILE 位于 ROOT 外时写盘后抛 ValueError ───


def test_design_tokens_handles_outside_root(tmp_path, monkeypatch, capsys) -> None:
    import json as _json
    import shutil
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "scripts"))
    from scripts import gen_design_tokens as gen

    tokens = ROOT / "design" / "tokens.json"
    doc = ROOT / "design" / "DESIGN_TOKENS.md"
    out = tmp_path / "tokens.md"
    shutil.copy(doc, out)
    monkeypatch.setattr(gen, "TOKENS_FILE", tokens)
    monkeypatch.setattr(gen, "DOC_FILE", out)
    assert out.read_text(encoding="utf-8") == doc.read_text(encoding="utf-8")

    gen.main()                      # 不应抛 ValueError
    printed = capsys.readouterr().out
    assert "updated" in printed and str(out) in printed
    repo_doc_before = doc.read_text(encoding="utf-8")
    assert "<!-- TOKENS:colors:BEGIN -->" in out.read_text(encoding="utf-8")
    assert _json.loads(tokens.read_text(encoding="utf-8"))     # 令牌文件未被改
    assert doc.read_text(encoding="utf-8") == repo_doc_before, "仓库内文档不该被改"


# ── 1903: 截图缺失时说明原因（并列出同名近亲） ─────────────────────────────


def test_screenshot_check_explains_missing_file(tmp_path, monkeypatch, qapp) -> None:
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "scripts"))
    from PySide6.QtGui import QColor, QImage

    from scripts import ui_visual_audit as va

    shots = tmp_path / "shots-modern"
    shots.mkdir()
    for i in range(41):
        img = QImage(40, 30, QImage.Format.Format_RGB32)
        img.fill(QColor(10 + i, 20, 30))
        img.save(str(shots / f"x{i}.png"))
    for name in ("dialog-weather.png", "light-routines.png", "light-settings-0.5.png"):
        img = QImage(40, 30, QImage.Format.Format_RGB32)
        img.fill(QColor(1, 2, 3))
        img.save(str(shots / name))
    img = QImage(40, 30, QImage.Format.Format_RGB32)
    img.fill(QColor(4, 5, 6))
    img.save(str(shots / "light-narrow-expenses-ai.png"))     # 旧命名

    monkeypatch.setattr(va, "ROOT", tmp_path)
    va.CHECKS.clear()
    va._check_screenshots()
    fail = next(c for c in va.CHECKS if c[0] == "截图 light-narrow-expenses.png 可读/非空")
    assert fail[1] is False
    assert "文件不存在" in fail[2] and "light-narrow-expenses-ai.png" in fail[2]


# ── 1943: 默认提醒时间两次 now() 改一次 ────────────────────────────────────


def test_default_notify_datetime_uses_single_now(monkeypatch) -> None:
    from datetime import date, datetime, timedelta

    from src.ui.widgets import schedule_actions as sa

    calls = {"n": 0}

    class FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            calls["n"] += 1
            return datetime(2026, 11, 25, 23, 50, 0)

    monkeypatch.setattr(sa, "datetime", FakeDT)
    future = (date(2026, 11, 25) + timedelta(days=1)).isoformat()
    got = sa._default_notify_datetime(future)
    assert calls["n"] == 1, "只该取一次 now()"
    assert got.hour == 8 and got.date().isoformat() == future


# ── 2020: _format 负数显示成 "-1:59" ──────────────────────────────────────


def test_pomodoro_format_clamps_negative(qapp) -> None:
    from plugins.pomodoro.plugin import PomodoroWidget

    w = PomodoroWidget(None, None, None)
    assert w._format(-1) == "00:00"
    assert w._format(-61) == "00:00"
    assert w._format(1500) == "25:00"


# ── 23: 跨天清理用墙上时钟，0:00-1:00 与 DDL 去重键口径不一致 ──────────────


def test_reminder_reset_uses_logical_day() -> None:
    from datetime import datetime

    from src.services.reminder_service import ReminderService

    svc = ReminderService.__new__(ReminderService)
    svc._notified_date = "2026-11-25"
    svc._notified_today = {"k"}
    for name in ("_meal_sent", "_attendance_sent", "_ddl_emailed", "_ddl_mailed",
                 "_custom_reminded"):
        setattr(svc, name, {"x"})
    svc._ddl_last_notified = {}

    # 00:30 仍属“逻辑日 11-25” → 不该清
    svc._reset_notified_if_new_day(datetime(2026, 11, 26, 0, 30))
    assert svc._notified_date == "2026-11-25"
    assert svc._notified_today == {"k"}, "逻辑日没变，不该清空"

    # 01:00 进入新逻辑日 → 清空
    svc._reset_notified_if_new_day(datetime(2026, 11, 26, 1, 0))
    assert svc._notified_date == "2026-11-26"
    assert svc._notified_today == set()


# ── 230: 点已激活导航项仍发信号，上层白刷一遍 ─────────────────────────────


def test_sidebar_click_current_nav_does_not_emit() -> None:
    from src.ui.components.sidebar import Sidebar

    emitted: list[str] = []
    calls: list[str] = []

    class Fake:
        _current_nav = "tasks"
        nav_changed = type("S", (), {"emit": staticmethod(emitted.append)})()
        @staticmethod
        def set_active(k):
            calls.append(k)

    Sidebar._on_nav_clicked(Fake(), "tasks")
    assert emitted == [] and calls == [], "同一项：既不重设也不发信号"
    Sidebar._on_nav_clicked(Fake(), "exams")
    assert emitted == ["exams"] and calls == ["exams"]


# ── 213: 「更多 → 退出」只隐藏窗口，跳过 App.quit 的清理 ───────────────────


def test_more_menu_quit_goes_through_application(monkeypatch) -> None:
    from src.ui import main_window as mw

    class FakeApp:
        def __init__(self) -> None:
            self.quit_calls = 0
        def quit(self) -> None:
            self.quit_calls += 1

    fake = FakeApp()
    monkeypatch.setattr(mw.QApplication, "instance", staticmethod(lambda: fake))
    mw.MainWindow._quit_from_menu(object())
    assert fake.quit_calls == 1
