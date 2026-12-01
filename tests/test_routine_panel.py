# ruff: noqa: B905, PLR0913, RUF007
"""「近期安排」面板接线：卡片数量、三态点击、排序视图与持久化。

分层验证鼠标事件发起带 id 的拖动、落点事件发出 reordered，以及信号驱动
模型、卡片顺序和隔离文件重载；系统原生拖放的端到端交互仍待宿主机验证。
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QLabel

from src.i18n.loader import tr
from src.models.routine import STATUS_DONE, STATUS_SKIPPED, RoutineModel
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
    cards = panel._board.cards()
    items = dm.routines.items
    assert len(cards) == len(items) == 2
    assert len({card._rid for card in cards}) == len(cards)
    assert [(card._rid, _title_of(card)) for card in cards] == [
        (item["id"], item["title"]) for item in items
    ]


def test_empty_state_shows_hint(sandbox, qapp) -> None:
    _dm, panel = _panel(sandbox, qapp)
    panel.show()
    qapp.processEvents()

    assert panel._board.cards() == []
    labels = panel._board.findChildren(QLabel)
    for key in ("panel.routine.empty_title", "panel.routine.empty"):
        expected = tr(key)
        assert expected.strip() and expected != key
        hints = [label for label in labels if label.text() == expected]
        assert len(hints) == 1, f"Missing or duplicate empty-state hint: {key}"
        assert hints[0].isVisible(), f"Hidden empty-state hint: {key}"


def test_click_cycles_status_and_rebuilds_card(tmp_path, qapp, monkeypatch) -> None:
    day = "2026-11-30"
    monkeypatch.setattr("src.models.routine._today", lambda: day)
    dm, panel = _panel(tmp_path, qapp)
    rid = dm.routines.add("背单词")
    panel._refresh()
    assert dm.routines.status_on(rid) == ""
    assert panel._board.cards()[0]._box.text() == ""

    for expected_status, expected_text in (
        (STATUS_DONE, "✔"),
        (STATUS_SKIPPED, "✗"),
        ("", ""),
    ):
        panel._board.cards()[0]._box.click()

        # 每次点击后重新取当前卡片，兼容重建和原地更新两种实现。
        cards = panel._board.cards()
        assert len(cards) == 1
        card = cards[0]
        assert card._rid == rid
        assert dm.routines.status_on(rid) == expected_status
        assert _title_of(card) == "背单词"
        assert card._box.text() == expected_text

        # 用新模型读盘，不能用原模型的内存状态代替持久化验证。
        reloaded = RoutineModel(dm.routines.file_path)
        assert reloaded.items == dm.routines.items
        assert reloaded.status_on(rid) == expected_status
        if not expected_status:
            assert rid not in dm.routines.logs.get(day, {})
            assert rid not in reloaded.logs.get(day, {})


def test_reorder_signal_moves_item_in_model(sandbox, qapp) -> None:
    dm, panel = _panel(sandbox, qapp)
    a = dm.routines.add("A")
    b = dm.routines.add("B")
    assert dm.routines.save()
    panel._refresh()
    panel.resize(400, 400)
    panel.show()
    qapp.processEvents()
    assert [card._rid for card in panel._board.cards()] == [a, b]

    panel._board.reordered.emit(b, 0)
    qapp.processEvents()

    assert [i["id"] for i in dm.routines.items] == [b, a]
    cards = panel._board.cards()
    assert [card._rid for card in cards] == [b, a]
    layout = panel._board.layout()
    assert [layout.itemAt(index).widget()._rid for index in range(len(cards))] == [b, a]
    assert cards[0].geometry().bottom() < cards[1].geometry().top()
    reloaded = RoutineModel(dm.routines.file_path)
    assert [item["id"] for item in reloaded.items] == [b, a]
    assert reloaded.items == dm.routines.items


def test_drag_handle_mouse_events_start_drag_with_item_id(sandbox, qapp, monkeypatch) -> None:
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent

    from src.ui.panels import routine_panel

    dm, panel = _panel(sandbox, qapp)
    rid = dm.routines.add("drag source")
    panel._refresh()
    card = panel._board.card(rid)
    assert card is not None
    handle = card.findChild(routine_panel._DragHandle)
    assert handle is not None
    drag = Mock()
    drag_factory = Mock(return_value=drag)
    monkeypatch.setattr(routine_panel, "QDrag", drag_factory)

    def send_mouse(kind, offset, button, buttons) -> None:
        position = QPointF(1 + offset, 1)
        event = QMouseEvent(kind, position, position, button, buttons,
                            Qt.KeyboardModifier.NoModifier)
        qapp.sendEvent(handle, event)

    left = Qt.MouseButton.LeftButton
    none = Qt.MouseButton.NoButton
    send_mouse(QEvent.Type.MouseButtonPress, 0, left, left)
    send_mouse(QEvent.Type.MouseMove, routine_panel.DRAG_START_PX - 1, none, left)
    drag_factory.assert_not_called()

    send_mouse(QEvent.Type.MouseMove, routine_panel.DRAG_START_PX, none, left)

    drag_factory.assert_called_once_with(card)
    drag.setMimeData.assert_called_once()
    mime = drag.setMimeData.call_args.args[0]
    assert mime.hasFormat(MIME_ROUTINE)
    assert bytes(mime.data(MIME_ROUTINE)) == rid.encode("utf-8")
    drag.setPixmap.assert_called_once()
    drag.exec.assert_called_once_with(Qt.DropAction.MoveAction)
    send_mouse(QEvent.Type.MouseButtonRelease, routine_panel.DRAG_START_PX, left, none)
    send_mouse(QEvent.Type.MouseMove, routine_panel.DRAG_START_PX + 1, none, none)
    drag_factory.assert_called_once_with(card)


@pytest.mark.parametrize("card_count,card_index,offset,expected", [
    pytest.param(3, 0, -1, 0, id="above-first-midpoint"),
    pytest.param(3, 0, 0, 0, id="at-first-midpoint"),
    pytest.param(3, 0, 1, 1, id="below-first-midpoint"),
    pytest.param(3, 1, -1, 1, id="above-second-midpoint"),
    pytest.param(3, 1, 0, 1, id="at-second-midpoint"),
    pytest.param(3, 1, 1, 2, id="below-second-midpoint"),
    pytest.param(3, 2, -1, 2, id="above-last-midpoint"),
    pytest.param(3, 2, 0, 2, id="at-last-midpoint"),
    pytest.param(3, 2, 1, 3, id="below-last-midpoint"),
    pytest.param(0, None, -1, 0, id="empty-negative-position"),
    pytest.param(0, None, 0, 0, id="empty-zero-position"),
    pytest.param(0, None, 1, 0, id="empty-positive-position"),
])
def test_index_at_maps_drop_position_to_slot(
    tmp_path, qapp, card_count, card_index, offset, expected,
) -> None:
    """覆盖首尾、内部槽位、中线相等（仍在卡前）及空列表。"""
    dm, panel = _panel(tmp_path, qapp)
    for title in ("A", "B", "C")[:card_count]:
        dm.routines.add(title)
    panel._refresh()
    panel.resize(400, 400)
    panel.show()
    qapp.processEvents()
    cards = panel._board.cards()
    assert len(cards) == card_count
    centers = [card.geometry().center().y() for card in cards]
    assert all(left + 1 < right - 1 for left, right in zip(centers, centers[1:]))
    y = offset if card_index is None else centers[card_index] + offset

    assert panel._board.index_at(y) == expected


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
