# ruff: noqa: PLR0913
"""「近期安排」面板接线：卡片数量、三态点击、拖动排序落到模型。

界面本身（拖动）难以在测试里真的"用手拖"，所以拖动的两个端点分开测：
`RoutineBoard.index_at()`（落点 → 序号）+ `reordered` → `RoutineModel.move()`。
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QLabel

from src.models.routine import STATUS_DONE
from src.services.data_manager import DataManager
from src.ui.panels.routine_panel import MAX_ROUTINE_ID_BYTES, MIME_ROUTINE, RoutinePanel


def _panel(tmp_path, qapp) -> tuple[DataManager, RoutinePanel]:
    dm = DataManager(tmp_path)
    return dm, RoutinePanel(dm)


def _title_of(card) -> str:
    for label in card.findChildren(QLabel):
        if label.text():
            return label.text()
    return ""


def test_one_card_per_item(tmp_path, qapp) -> None:
    dm, panel = _panel(tmp_path, qapp)
    dm.routines.add("背单词")
    dm.routines.add("跑步")
    panel._refresh()
    assert len(panel._board.cards()) == 2


def test_empty_state_shows_hint(tmp_path, qapp) -> None:
    _dm, panel = _panel(tmp_path, qapp)
    assert panel._board.cards() == []
    assert panel._board.layout().count() == 2      # 提示 + 末尾 stretch


def test_click_cycles_status_and_rebuilds_card(tmp_path, qapp) -> None:
    dm, panel = _panel(tmp_path, qapp)
    rid = dm.routines.add("背单词")
    panel._refresh()
    panel._board.cards()[0]._box.click()

    assert dm.routines.status_on(rid) == STATUS_DONE
    assert _title_of(panel._board.cards()[0]) == "背单词"
    assert panel._board.cards()[0]._box.text() == "✔"


def test_reorder_signal_moves_item_in_model(tmp_path, qapp) -> None:
    dm, panel = _panel(tmp_path, qapp)
    a = dm.routines.add("A")
    b = dm.routines.add("B")
    panel._refresh()
    panel._board.reordered.emit(b, 0)
    assert [i["id"] for i in dm.routines.items] == [b, a]


def test_index_at_maps_drop_position_to_slot(tmp_path, qapp) -> None:
    """落点在第二张卡中线上方 → 插到它前面；下方 → 后面。"""
    dm, panel = _panel(tmp_path, qapp)
    dm.routines.add("A")
    dm.routines.add("B")
    panel._refresh()
    panel.resize(400, 400)
    panel.show()
    cards = panel._board.cards()
    top_center = cards[0].geometry().center().y()
    bottom_center = cards[-1].geometry().center().y()
    assert panel._board.index_at(top_center - 1) == 0
    assert panel._board.index_at(bottom_center + 1) == len(cards)


def test_board_accepts_routine_drag(tmp_path, qapp) -> None:
    _dm, panel = _panel(tmp_path, qapp)
    assert panel._board.acceptDrops() is True
    assert MIME_ROUTINE.startswith("application/")


def test_sidebar_entry_switches_to_routine_panel(tmp_path, qapp, sandbox) -> None:
    """侧边栏「近期安排」必须切到这一页（不是点了没反应的死入口）。"""
    from src.services.settings_manager import SettingsManager
    from src.ui.main_window import MainWindow

    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    mw = MainWindow(settings, dm, None)

    initial_widget = mw._workspace._stack.currentWidget()
    entry = mw._sidebar.nav_item("routines")
    assert entry is not None
    assert not entry.isChecked()
    mw._sidebar._sections["life"]._header.click()
    entry.click()
    assert mw._workspace._stack.currentWidget() is not initial_widget
    assert mw._workspace._stack.currentWidget() is mw._workspace._routine_panel
    assert entry.isChecked()
    assert all(nav.isChecked() == (key == "routines")
               for key, nav in mw._sidebar._nav_items.items())

    mw._workspace.switch_to("routines")

    assert mw._workspace._stack.currentWidget() is mw._workspace._routine_panel


@pytest.mark.parametrize("event_type,handler", [
    (QDragEnterEvent, "dragEnterEvent"),
    (QDragMoveEvent, "dragMoveEvent"),
])
@pytest.mark.parametrize("mime_type,accepted", [
    (MIME_ROUTINE, True),
    ("text/plain", False),
    ("application/x-unrelated", False),
])
def test_board_drag_events_filter_mime(sandbox: Path, qapp: object,
                                      event_type: type, handler: str,
                                      mime_type: str, accepted: bool) -> None:
    dm, panel = _panel(sandbox, qapp)
    rid = dm.routines.add("drag source")
    mime = QMimeData()
    mime.setData(mime_type, rid.encode("utf-8"))
    event = event_type(QPoint(0, 0), Qt.DropAction.MoveAction, mime,
                       Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    event.setAccepted(False)

    getattr(panel._board, handler)(event)

    assert event.isAccepted() is accepted


class _RoutineDropEvent(QDropEvent):
    """Keep Qt acceptance semantics while supplying an in-process drag source."""

    def source(self) -> object:
        return self.drag_source


def _drop_event(mime: QMimeData, source: object, y: float) -> _RoutineDropEvent:
    event = _RoutineDropEvent(QPointF(0, y), Qt.DropAction.MoveAction, mime,
                              Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    event.drag_source = source
    return event


def test_board_drop_emits_payload_id_and_moves_item(sandbox: Path, qapp: object) -> None:
    dm, panel = _panel(sandbox, qapp)
    first = dm.routines.add("first")
    moving = dm.routines.add("moving")
    panel._refresh()
    board = panel._board
    source = board.card(moving)
    assert source is not None
    y = min(card.geometry().top() for card in board.cards()) - 1
    received = []
    board.reordered.connect(lambda rid, index: received.append((rid, index)))
    mime = QMimeData()
    mime.setData(MIME_ROUTINE, moving.encode("utf-8"))
    event = _drop_event(mime, source, y)
    event.setAccepted(False)

    board.dropEvent(event)

    assert event.isAccepted()
    assert received == [(moving, 0)]
    assert [item["id"] for item in dm.routines.items] == [moving, first]


@pytest.mark.parametrize("case", [
    "other-mime", "missing-mime", "empty-id", "bad-utf8", "wrong-id",
    "oversized-id", "missing-source", "foreign-source",
])
def test_board_drop_rejects_invalid_payload(sandbox: Path, qapp: object, case: str) -> None:
    dm, panel = _panel(sandbox, qapp)
    rid = dm.routines.add("source")
    other = dm.routines.add("other")
    panel._refresh()
    board = panel._board
    source = board.card(rid)
    assert source is not None
    payloads = {
        "empty-id": b"", "bad-utf8": b"\xff", "wrong-id": other.encode("utf-8"),
        "oversized-id": b"x" * (MAX_ROUTINE_ID_BYTES + 1),
    }
    mime = QMimeData()
    if case != "missing-mime":
        mime_type = "text/plain" if case == "other-mime" else MIME_ROUTINE
        mime.setData(mime_type, payloads.get(case, rid.encode("utf-8")))
    if case == "foreign-source":
        board._cards.remove(source)
    event = _drop_event(mime, None if case == "missing-source" else source, 0)
    event.setAccepted(True)
    received = []
    board.reordered.connect(lambda item_id, index: received.append((item_id, index)))
    before = [item["id"] for item in dm.routines.items]

    board.dropEvent(event)

    assert not event.isAccepted()
    assert received == []
    assert [item["id"] for item in dm.routines.items] == before


@pytest.mark.parametrize("action", ["edit", "delete"])
@pytest.mark.parametrize("change", ["remove", "switch"])
def test_exam_modal_rejects_stale_target(sandbox: Path, monkeypatch: pytest.MonkeyPatch,
                                        action: str, change: str) -> None:
    from src.models.exam import ExamModel
    from src.ui.panels import exam_panel

    model = ExamModel(sandbox / "exams.json")
    eid = model.add_exam({"course_name": "original"})
    target = model.exams[0]
    replacement = ExamModel(sandbox / "replacement.json")
    replacement_id = replacement.add_exam({"course_name": "replacement"})
    assert replacement_id == eid
    monkeypatch.setattr(model, "save", Mock(return_value=True))
    monkeypatch.setattr(replacement, "save", Mock(return_value=True))
    dm = SimpleNamespace(exams=model, data_changed=SimpleNamespace(emit=Mock()))
    panel = SimpleNamespace(_dm=dm, _refresh=Mock())
    box_type = exam_panel.QMessageBox

    def respond() -> int:
        if change == "remove":
            assert model.delete_exam(eid)
        else:
            dm.exams = replacement
        return int(box_type.StandardButton.Yes) if action == "delete" else 1

    dialog = SimpleNamespace(exec=Mock(side_effect=respond),
                             result_data={"notes": "edited"}, setDefaultButton=Mock())
    if action == "edit":
        monkeypatch.setattr(exam_panel, "ExamDialog", Mock(return_value=dialog))
        exam_panel.ExamPanel._add_exam(panel, target)
    else:
        factory = Mock(return_value=dialog)
        factory.Icon = box_type.Icon
        factory.StandardButton = box_type.StandardButton
        monkeypatch.setattr(exam_panel, "QMessageBox", factory)
        exam_panel.ExamPanel._delete_exam(panel, eid)

    model.save.assert_not_called()
    replacement.save.assert_not_called()
    dm.data_changed.emit.assert_not_called()
    panel._refresh.assert_not_called()
    assert [item["id"] for item in model.exams] == ([] if change == "remove" else [eid])
    assert [(item["id"], item["notes"]) for item in replacement.exams] == [(replacement_id, "")]


@pytest.mark.parametrize("date_text", ["20261129", "2026-W48-7", " 2026-11-29 "])
def test_exam_dialog_normalizes_iso_date(date_text: str) -> None:
    from src.ui.panels.exam_panel import ExamDialog

    values = {"_course": "course", "_date": date_text, "_scope": "",
              "_location": "", "_notes": ""}
    dialog = SimpleNamespace(accept=Mock(), **{
        name: SimpleNamespace(text=lambda value=value: value) for name, value in values.items()
    })

    ExamDialog._ok(dialog)

    assert dialog.result_data["exam_date"] == "2026-11-29"
    assert dialog.result_data["course_name"] == "course"
    dialog.accept.assert_called_once_with()
