"""P1：轮询发现外部改动要**按域**通知，而不是一律 `external`（审计 2026-11-21）。

审计原文：*"轮询用存在状态和 `st_mtime_ns` 等元数据做探针，**提交回执按域直接发通知**，
遇到不确定状态再比对内容"*。

`external` 的语义是"不知道改了什么" → 消费方只能**全刷**（所有面板重建），
每 3 秒一次的话开销很大。既然探针已经知道是哪个文件变了，就该发对应域名：
`tasks.json` → `task`，`expenses.json` → `expense` …（映射在 `DataManager` 里唯一登记）。
"""

import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.models.base import BaseJsonModel
from src.services.data_manager import DataManager

# 文件名 → 域名的**唯一映射**（新增模型必须同时加进这里与 `_models()`）
EXPECTED = {
    "courses": "course",
    "tasks": "task",
    "habits": "habit",
    "routines": "routine",
    "expenses": "expense",
    "daily_logs": "plan",
    "exams": "exam",
    "inventory": "inventory",
    "study": "study",
    "semesters": "semester",
}

POLL_MTIME_STEP_NS = 2_000_000_000
PANEL_DOMAINS = {
    "tasks": "task", "expenses": "expense", "daily": "habit",
    "routines": "routine", "exams": "exam", "inventory": "inventory",
    "study": "study",
}
EXPECTED_PANELS = {
    "course": frozenset(), "plan": frozenset(),
    "task": frozenset({"task"}), "expense": frozenset({"expense"}),
    "habit": frozenset({"habit"}), "routine": frozenset({"routine"}),
    "exam": frozenset({"exam"}), "inventory": frozenset({"inventory"}),
    "study": frozenset({"study"}), "semester": frozenset({"task", "exam"}),
}


def _external_events(dm: DataManager) -> list[str]:
    """记录**全部** `data_changed` 事件名（含 `external`）。"""
    events: list[str] = []
    dm.data_changed.connect(events.append)
    return events


@pytest.fixture
def dm(qapp, sandbox) -> DataManager:
    manager = DataManager(sandbox)
    manager._capture_mtimes()
    return manager


def _write_external(model: BaseJsonModel, changes: dict) -> None:
    """只修改隔离目录中的磁盘文档，明确推进探针，不修改模型内存。"""
    path = model.file_path
    previous = path.stat().st_mtime_ns
    document = json.loads(path.read_text(encoding="utf-8"))
    document.update(changes)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    stamp = previous + POLL_MTIME_STEP_NS
    os.utime(path, ns=(stamp, stamp))
    assert path.stat().st_mtime_ns > previous


def _refresh_consumer(dm: DataManager) -> SimpleNamespace:
    """用刷新探针观察真实消费者分派，不构造应用窗口。"""
    from src.ui.components.main_workspace import MainWorkspace

    workspace = SimpleNamespace(
        _slots={},
        _built={key: SimpleNamespace(_refresh=Mock()) for key in PANEL_DOMAINS},
        _schedule_view=SimpleNamespace(_refresh=Mock()),
        _coalescer=Mock(),
    )
    workspace._call_panel_hook = lambda _key, target, hook: getattr(target, hook)()
    workspace._apply_refresh = lambda events: MainWorkspace._apply_refresh(workspace, events)
    dm.data_changed.connect(lambda event: MainWorkspace._on_data_changed(workspace, event))
    return workspace


def test_each_touched_file_reports_its_own_domain(dm) -> None:
    """⭐ 只改 `tasks.json` → 只发 `task`（不再发 `external` 触发全刷）。"""
    events = _external_events(dm)
    stamp = dm.tasks.file_path.stat().st_mtime_ns + POLL_MTIME_STEP_NS
    dm.tasks.file_path.write_text(
        '{"_version": 2, "tasks": [{"id": "t_001", "title": "外部"}], "archived": []}',
        encoding="utf-8")
    os.utime(dm.tasks.file_path, ns=(stamp, stamp))

    dm._auto_reload()

    assert "task" in events, events
    assert "external" not in events, "已知域名的改动不该退化成全刷"
    assert events == ["task"]
    assert [task["title"] for task in dm.tasks.tasks] == ["外部"]


def test_several_files_report_all_their_domains(dm) -> None:
    """一次轮询里改了两个文件 → 两个域名都发（每个面板各刷一次）。"""
    events = _external_events(dm)
    stamps = {model.file_path: model.file_path.stat().st_mtime_ns + POLL_MTIME_STEP_NS
              for model in (dm.tasks, dm.expenses)}
    dm.tasks.file_path.write_text(
        '{"_version": 2, "tasks": [], "archived": []}', encoding="utf-8")
    dm.expenses.file_path.write_text(
        '{"_version": 1, "categories": [], "budget": {}, "records": [], "finance": {}}',
        encoding="utf-8")

    for path, stamp in stamps.items():
        os.utime(path, ns=(stamp, stamp))

    dm._auto_reload()

    assert {"task", "expense"} <= set(events), events
    assert sorted(events) == ["expense", "task"]


def test_unknown_file_falls_back_to_blanket_refresh(dm, monkeypatch) -> None:
    """**不确定**的状态仍要保守：发 `external`（宁可全刷，也不能漏刷）。

    模拟"探针知道变了、但 `DOMAIN_OF` 里没有它"—— 新增模型忘登记时就是这个形状。
    """
    events = _external_events(dm)
    stamp = dm.tasks.file_path.stat().st_mtime_ns + 50_000_000   # 明确 +50ms
    dm.tasks.file_path.write_text(
        '{"_version": 2, "tasks": [], "archived": []}', encoding="utf-8")
    os.utime(dm.tasks.file_path, ns=(stamp, stamp))
    # 把真实模型的域名摘掉 → 走保守分支
    patched = {k: v for k, v in dm.DOMAIN_OF.items() if k != "tasks"}
    monkeypatch.setattr(type(dm), "DOMAIN_OF", patched)

    dm._auto_reload()

    assert "external" in events, events
    assert "task" not in events
    assert events == ["external"]
    dm._auto_reload()
    assert events == ["external"]


def test_unchanged_poll_is_silent(dm) -> None:
    """没有任何改动 → **不**发事件（否则界面每 3 秒重建一次）。"""
    events = _external_events(dm)

    dm._auto_reload()

    assert events == [], events


def test_domain_map_covers_every_ui_visible_model(dm) -> None:
    """映射必须覆盖 `_models()` 里**界面可见**的每一项。

    `membership_contacts` 是私有手机号，只在会员弹窗里读，不进刷新链路 → 显式豁免。
    新增模型忘了登记时只会静默退化成全刷，所以这里逐个点名。
    """
    not_in_refresh_chain = {"membership_contacts"}
    names = {name for _model, name in dm._models()} - not_in_refresh_chain

    assert names <= set(EXPECTED), sorted(names - set(EXPECTED))
    assert names == set(dm.DOMAIN_OF)
    assert names == set(EXPECTED)
    assert dm.DOMAIN_OF == EXPECTED


def test_domain_map_uses_registered_event_names() -> None:
    """域名字符串必须都在 `EVENT_PANELS` 里登记（否则面板不认识）。"""
    from src.ui.components.main_workspace import EVENT_PANELS

    unknown = {domain for domain in DataManager.DOMAIN_OF.values()
               if domain not in EVENT_PANELS}
    assert not unknown, f"这些域名没有面板登记：{sorted(unknown)}"
    assert set(EXPECTED_PANELS) == set(EXPECTED.values())
    for domain, panels in EXPECTED_PANELS.items():
        assert EVENT_PANELS[domain] == panels, domain


@pytest.mark.parametrize(("name", "domain"), sorted(EXPECTED.items()))
def test_each_registered_model_reloads_exactly_once(
    dm: DataManager, name: str, domain: str,
) -> None:
    model = next(model for model, registered_name in dm._models() if registered_name == name)
    events = _external_events(dm)
    marker = f"external-{name}"
    _write_external(model, {"polling_probe": marker})
    assert model.data.get("polling_probe") != marker

    dm._auto_reload()

    assert events == [domain]
    assert model.data["polling_probe"] == marker
    dm._auto_reload()
    assert events == [domain]


def test_multiple_changed_models_reload_identifiable_content(dm: DataManager) -> None:
    events = _external_events(dm)
    task = {"id": "external-task", "title": "poll-task", "status": "pending"}
    expense = {"id": "external-expense", "amount": 12.5, "note": "poll-expense"}
    _write_external(dm.tasks, {"tasks": [task]})
    _write_external(dm.expenses, {"records": [expense]})

    dm._auto_reload()

    assert sorted(events) == ["expense", "task"]
    assert dm.tasks.tasks == [task]
    assert dm.expenses.records == [expense]
    dm._auto_reload()
    assert sorted(events) == ["expense", "task"]


def test_missing_registered_domain_with_known_change(
    dm: DataManager, monkeypatch: pytest.MonkeyPatch,
) -> None:
    events = _external_events(dm)
    task = {"id": "unmapped-task", "title": "unmapped", "status": "pending"}
    expense = {"id": "known-expense", "amount": 7.5, "note": "known"}
    _write_external(dm.tasks, {"tasks": [task]})
    _write_external(dm.expenses, {"records": [expense]})
    monkeypatch.setattr(type(dm), "DOMAIN_OF",
                        {name: domain for name, domain in EXPECTED.items() if name != "tasks"})

    dm._auto_reload()

    assert sorted(events) == ["expense", "external"]
    assert dm.tasks.tasks == [task]
    assert dm.expenses.records == [expense]
    dm._auto_reload()
    assert sorted(events) == ["expense", "external"]


def test_missing_registered_domain_reaches_every_panel(
    dm: DataManager, monkeypatch: pytest.MonkeyPatch,
) -> None:
    events = _external_events(dm)
    workspace = _refresh_consumer(dm)
    _write_external(dm.tasks, {"tasks": [{"id": "fallback-task", "title": "fallback"}]})
    monkeypatch.setattr(type(dm), "DOMAIN_OF",
                        {name: domain for name, domain in EXPECTED.items() if name != "tasks"})

    dm._auto_reload()

    assert events == ["external"]
    assert [task["title"] for task in dm.tasks.tasks] == ["fallback"]
    workspace._schedule_view._refresh.assert_called_once_with()
    for panel in workspace._built.values():
        panel._refresh.assert_called_once_with()
    workspace._coalescer.request.assert_not_called()


@pytest.mark.parametrize(("domain", "panels"), sorted(EXPECTED_PANELS.items()))
def test_each_domain_reaches_its_refresh_consumers(
    dm: DataManager, domain: str, panels: frozenset[str],
) -> None:
    workspace = _refresh_consumer(dm)

    dm.data_changed.emit(domain)

    workspace._schedule_view._refresh.assert_called_once_with()
    for key, panel in workspace._built.items():
        assert panel._refresh.call_count == int(PANEL_DOMAINS[key] in panels), (domain, key)
    workspace._coalescer.request.assert_not_called()
