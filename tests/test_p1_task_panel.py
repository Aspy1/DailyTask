"""P1：任务面板筛选键校验与截止列脏值隔离。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.services.data_manager import DataManager
from src.ui.panels.task_panel import TaskPanel, _match_time_bucket


def _panel(tmp_path, qapp) -> TaskPanel:
    dm = DataManager(tmp_path)
    dm.tasks.add({"title": "待办", "due_date": "2026-01-02T23:00:00"})
    dm.tasks.add({"title": "已完成", "due_date": "2026-01-01T23:00:00"})
    dm.tasks.complete("t_002")
    return TaskPanel(dm)


def test_no_date_bucket_rejects_dated_tasks() -> None:
    assert _match_time_bucket("2026-01-02", "no_date") is False
    assert _match_time_bucket("", "no_date") is True


def test_unknown_time_bucket_matches_nothing() -> None:
    assert _match_time_bucket("2026-01-02", "weird_key") is False
    assert _match_time_bucket("", "weird_key") is False


def test_unknown_status_filter_falls_back_to_pending(tmp_path, qapp) -> None:
    panel = _panel(tmp_path, qapp)
    panel._status_filter = "weird"

    assert [task["title"] for task in panel._status_filtered()] == ["待办"]


def test_unknown_time_filter_is_reset(tmp_path, qapp) -> None:
    panel = _panel(tmp_path, qapp)
    panel._time_bucket = "weird"

    panel._apply_time_filter("weird")

    assert panel._time_bucket is None


def test_ddl_highlight_resets_status_to_pending(tmp_path, qapp) -> None:
    panel = _panel(tmp_path, qapp)
    panel._status_filter = "completed"

    panel.show_ddl_highlight()

    assert panel._status_filter == "pending"
    assert panel._highlight_ddl is True


def test_dirty_due_value_does_not_break_the_table(tmp_path, qapp) -> None:
    dm = DataManager(tmp_path)
    dm.tasks.add({"title": "坏日期", "due_date": 123})
    panel = TaskPanel(dm)

    panel._refresh()

    assert panel._table.rowCount() == 1


def test_course_filter_clears_ddl_highlight_only_on_apply(tmp_path, qapp) -> None:
    panel = _panel(tmp_path, qapp)
    panel._highlight_ddl = True

    panel._apply_course_filter(set())

    assert panel._highlight_ddl is False


def test_dead_archive_dialog_is_removed(tmp_path, qapp) -> None:
    panel = _panel(tmp_path, qapp)
    assert not hasattr(panel, "_show_archive")
