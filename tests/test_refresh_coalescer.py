"""方案 A-3：刷新合并（`MD-files/PERFORMANCE_WORKFLOW.md` §3.1-3）。

**验收口径**：一次操作广播 N 个事件时，面板只重画 1 次；且**语义不变**
（最终看到的是最新数据、该刷的面板一个不少、跨轮次的事件不合并）。
"""


import logging

import pytest

from src.services.data_manager import DataManager
from src.services.settings_manager import SettingsManager
from src.ui.components.main_workspace import EVENT_PANELS, KEY_TO_DOMAIN, MainWorkspace
from src.ui.components.refresh_coalescer import RefreshCoalescer
from src.ui.panels.task_cells import TITLE_COL


class _Plugins:
    def list_plugins(self) -> list:
        return []

    def is_enabled(self, _name: str) -> bool:
        return False

    def toggle(self, _name: str, _enabled: bool) -> None:
        return None


def _workspace(tmp_path) -> MainWorkspace:
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    return MainWorkspace(settings, DataManager(tmp_path), _Plugins())


def _drain(app) -> None:
    """跑到事件队列清空（`singleShot(0)` 的刷新会在这里执行）。"""
    for _ in range(6):
        app.processEvents()


# ── 合并器本身 ─────────────────────────────────────────────

def test_coalescer_batches_same_round_events(qapp) -> None:
    """⭐ 同一轮里的 3 个事件 → 只应用 1 次。"""
    seen: list[list[str]] = []
    coalescer = RefreshCoalescer(seen.append)

    for event in ("task", "task_status", "task"):
        coalescer.request(event)
    assert seen == [], "事件队列推进前不得同步派发"
    assert coalescer.apply_count == 0
    _drain(qapp)

    assert len(seen) == 1, seen
    assert seen[0] == ["task", "task_status"], "重复事件要去重，顺序保留"


def test_coalescer_keeps_separate_rounds_separate(qapp) -> None:
    """跨轮次不合并（两次独立操作必须各刷一次）。"""
    seen: list[list[str]] = []
    coalescer = RefreshCoalescer(seen.append)

    coalescer.request("task")
    _drain(qapp)
    coalescer.request("expense")
    _drain(qapp)

    assert seen == [["task"], ["expense"]], seen


def test_coalescer_survives_a_failing_apply(qapp, caplog) -> None:
    """刷新本身抛异常不能把事件循环卡死（下一条事件照常处理）。"""
    calls: list[list[str]] = []

    def boom(events: list[str]) -> None:
        calls.append(events)
        raise RuntimeError("刷新失败")

    coalescer = RefreshCoalescer(boom)
    coalescer.request("task")
    _drain(qapp)
    coalescer.request("task")
    _drain(qapp)

    assert len(calls) == 2, "失败后仍能继续接收后续事件"
    coalescer.request("expense")
    _drain(qapp)
    assert coalescer.apply_count == 3
    assert calls == [["task"], ["task"], ["task", "expense"]]
    assert coalescer.failed_count == 3
    errors = [record for record in caplog.records
              if record.name == RefreshCoalescer.__module__]
    assert len(errors) == 3
    assert all(record.levelno == logging.ERROR and record.exc_info for record in errors)


def test_coalescer_retries_failed_batch_then_recovers(qapp, caplog) -> None:
    """失败批次随下一次请求重试，成功后不再污染后续批次。"""
    calls: list[list[str]] = []
    applied: list[list[str]] = []
    failure = RuntimeError("first apply failed")

    def flaky(events: list[str]) -> None:
        calls.append(events)
        if len(calls) == 1:
            raise failure
        applied.append(events)

    coalescer = RefreshCoalescer(flaky)
    coalescer.request("task")
    assert calls == []
    _drain(qapp)
    assert calls == [["task"]]
    assert applied == []
    assert coalescer.pending == ["task"]

    coalescer.request("expense")
    assert calls == [["task"]]
    _drain(qapp)
    assert calls == [["task"], ["task", "expense"]]
    assert applied == [["task", "expense"]]
    assert coalescer.pending == []

    coalescer.request("inventory")
    _drain(qapp)
    assert calls == [["task"], ["task", "expense"], ["inventory"]]
    assert applied == [["task", "expense"], ["inventory"]]
    assert coalescer.pending == []
    assert coalescer.apply_count == 3
    assert coalescer.failed_count == 1
    errors = [record for record in caplog.records
              if record.name == RefreshCoalescer.__module__]
    assert len(errors) == 1
    assert errors[0].levelno == logging.ERROR
    assert errors[0].exc_info is not None
    assert errors[0].exc_info[1] is failure
    assert errors[0].args == (["task"],)


# ── 接到工作区上：行为不变、次数下降 ────────────────────────

def test_burst_of_events_refreshes_the_panel_once(tmp_path, qapp, monkeypatch) -> None:
    """⭐ 批量事件连发（`ai_action` + `ai_undo`）→ 面板只重建 1 次。

    ⚠ 单域事件（`task`）是**同步**刷的（用户点完就要看到结果），不走合并；
    这里测的是合并器覆盖的那类批量广播。
    """
    ws = _workspace(tmp_path)
    ws.switch_to("tasks")                       # 先把面板建出来
    refreshes = {"n": 0}
    panel = ws._built["tasks"]
    original = panel._rebuild_rows

    def counting() -> None:
        refreshes["n"] += 1
        original()

    monkeypatch.setattr(panel, "_rebuild_rows", counting)

    ws._dm.data_changed.emit("ai_action")
    ws._dm.data_changed.emit("ai_action")
    ws._dm.data_changed.emit("ai_undo")
    assert refreshes["n"] == 0, "批量广播不得在队列推进前重建面板"
    assert ws._coalescer.apply_count == 0
    _drain(qapp)

    assert refreshes["n"] == 1, f"同一轮被刷了 {refreshes['n']} 次"


def test_single_domain_event_refreshes_synchronously(tmp_path, qapp, monkeypatch) -> None:
    """⭐ 单域事件**当场**刷新（不推迟到下一轮）—— 用户点完就该看到结果。"""
    ws = _workspace(tmp_path)
    ws.switch_to("tasks")
    hits: list[int] = []
    panel = ws._built["tasks"]
    monkeypatch.setattr(panel, "_refresh", lambda *a, **k: hits.append(1))

    ws._dm.data_changed.emit("task")

    assert hits == [1], "同步刷新：emit 返回时就该已经刷过"


def test_coalesced_refresh_still_shows_latest_data(tmp_path, qapp) -> None:
    """合并不等于"跳过"：合并后的那次刷新必须看到**最新数据**。"""
    ws = _workspace(tmp_path)
    ws.switch_to("tasks")
    ws._dm.tasks.add({"title": "新作业"})
    ws._dm.tasks.save()

    ws._dm.data_changed.emit("task")
    _drain(qapp)

    assert ws._task_panel._table.rowCount() == 1


def test_other_domains_are_not_lost_when_merged(tmp_path, qapp, monkeypatch) -> None:
    """合并后该刷的面板一个不少（`task` + `expense` 都要刷）。"""
    ws = _workspace(tmp_path)
    ws.switch_to("tasks")
    ws.switch_to("expenses")
    hits: list[str] = []
    monkeypatch.setattr(ws._built["tasks"], "_refresh",
                        lambda *a, **k: hits.append("task"))
    monkeypatch.setattr(ws._built["expenses"], "_refresh",
                        lambda *a, **k: hits.append("expense"))

    ws._dm.data_changed.emit("task")
    ws._dm.data_changed.emit("expense")
    _drain(qapp)

    assert sorted(hits) == ["expense", "task"], hits


def test_blanket_event_still_refreshes_everything(tmp_path, qapp, monkeypatch) -> None:
    """未登记 / 全刷事件（`external`）语义不变：所有面板都要刷。"""
    ws = _workspace(tmp_path)
    for key in ("tasks", "exams", "expenses", "inventory"):
        ws.switch_to(key)
    hits: list[str] = []
    for key in ("tasks", "exams", "expenses", "inventory"):
        monkeypatch.setattr(ws._built[key], "_refresh",
                            lambda *a, _k=key, **k: hits.append(_k))

    ws._dm.data_changed.emit("external")
    _drain(qapp)

    assert sorted(hits) == ["exams", "expenses", "inventory", "tasks"], hits


def test_coalesced_burst_reads_latest_data(sandbox, qapp, monkeypatch) -> None:
    """批量信号之间更新同一条记录，只重建一次并显示最终标题。"""
    ws = _workspace(sandbox)
    task_id = ws._dm.tasks.add({"title": "before batch"})
    assert ws._dm.tasks.save()
    ws.switch_to("tasks")
    panel = ws._built["tasks"]
    table = panel._table
    assert table.rowCount() == 1
    assert table.item(0, TITLE_COL).text() == "before batch"
    refreshes: list[int] = []
    original = panel._rebuild_rows

    def counting() -> None:
        refreshes.append(1)
        original()

    monkeypatch.setattr(panel, "_rebuild_rows", counting)
    ws._dm.data_changed.emit("ai_action")
    assert refreshes == []
    assert ws._dm.tasks.update(task_id, {"title": "between requests"})
    assert ws._dm.tasks.save()
    ws._dm.data_changed.emit("ai_action")
    assert ws._dm.tasks.update(task_id, {"title": "latest batch"})
    assert ws._dm.tasks.save()
    ws._dm.data_changed.emit("ai_undo")

    assert refreshes == []
    assert table.item(0, TITLE_COL).text() == "before batch"
    assert ws._coalescer.pending == ["ai_action", "ai_undo"]
    _drain(qapp)

    assert refreshes == [1]
    assert ws._coalescer.apply_count == 1
    assert table.rowCount() == 1
    assert table.item(0, TITLE_COL).text() == "latest batch"
    _drain(qapp)
    assert refreshes == [1], "队列清空后不得再次重建"


def test_coalescer_merges_domains_without_refreshing_unrelated_panels(
    sandbox, qapp, monkeypatch,
) -> None:
    """直接走工作区合并器，既保留所有域，也不多刷无关域。"""
    ws = _workspace(sandbox)
    hits: list[str] = []
    for key in ("tasks", "expenses", "exams"):
        ws.switch_to(key)
    for key in ("tasks", "expenses", "exams"):
        monkeypatch.setattr(ws._built[key], "_refresh",
                            lambda *a, _key=key, **k: hits.append(_key))

    for event in ("task", "expense", "task_status", "expense"):
        ws._coalescer.request(event)
    assert hits == []
    assert ws._coalescer.apply_count == 0
    assert ws._coalescer.pending == ["task", "expense", "task_status"]
    _drain(qapp)

    assert sorted(hits) == ["expenses", "tasks"], hits
    assert ws._coalescer.apply_count == 1
    assert ws._coalescer.pending == []
    _drain(qapp)
    assert sorted(hits) == ["expenses", "tasks"], hits


@pytest.mark.parametrize("event", ("external", "unregistered_refresh_event"))
def test_blanket_events_refresh_all_mapped_domains(sandbox, qapp, monkeypatch, event) -> None:
    """登记的全刷事件及未知事件都覆盖全部业务域和日程。"""
    assert "unregistered_refresh_event" not in EVENT_PANELS
    assert set(KEY_TO_DOMAIN.values()) == {
        "task", "exam", "habit", "routine", "study", "expense", "inventory",
    }
    ws = _workspace(sandbox)
    for key in KEY_TO_DOMAIN:
        ws.switch_to(key)
    hits: list[str] = []
    for key, domain in KEY_TO_DOMAIN.items():
        monkeypatch.setattr(ws._built[key], "_refresh",
                            lambda *a, _domain=domain, **k: hits.append(_domain))
    schedule_hits: list[int] = []
    monkeypatch.setattr(ws._schedule_view, "_refresh",
                        lambda *a, **k: schedule_hits.append(1))

    ws._dm.data_changed.emit(event)

    assert sorted(hits) == sorted(KEY_TO_DOMAIN.values()), hits
    assert schedule_hits == [1]
    _drain(qapp)
    assert sorted(hits) == sorted(KEY_TO_DOMAIN.values()), hits
    assert schedule_hits == [1]
