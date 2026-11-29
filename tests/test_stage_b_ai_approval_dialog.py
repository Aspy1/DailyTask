# ruff: noqa: ANN003, ANN201, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-014 审批弹窗回归；行为测试待宿主机验证。"""

from dataclasses import replace
from typing import Never

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLabel

from src.services.ai_approval import ApprovalBroker, ApprovalRequest
from src.ui.widgets.ai_approval_dialog import ApprovalDialog


def _request(**changes) -> ApprovalRequest:
    return replace(ApprovalRequest("stage-b", "delete_item --id i_001",
                                   "delete_item", "high_write"), **changes)


@pytest.fixture
def dialogs(qapp):
    created = []

    def create(request=None, broker=None, **kwargs):
        dialog = ApprovalDialog(request or _request(), broker, **kwargs)
        created.append(dialog)
        return dialog

    yield create
    for dialog in created:
        dialog._stop_timer()


def test_external_approval_fields_remain_plain_selectable_text(dialogs) -> None:
    request = _request(command="<b>delete_item</b>", object_label="<img src='object'>",
                       write_target="<i>inventory.json</i>",
                       before={"<b>name</b>": "<img src='before'>"},
                       after={"<b>name</b>": "<b>after</b>"})
    dialog = dialogs(request)
    labels = {label.text(): label for label in dialog.findChildren(QLabel)}
    for text in (request.command, request.object_label, request.write_target,
                 "\n".join(request.diff_lines())):
        assert text in labels
        label = labels[text]
        assert label.textFormat() == Qt.TextFormat.PlainText
        assert label.wordWrap()
        assert label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse


@pytest.mark.parametrize("source", ["request", "override"])
@pytest.mark.parametrize("timeout", [0.0, -1.0, float("nan"), float("inf"), -float("inf")])
def test_invalid_or_zero_timeout_denies_on_first_event_turn(
    qapp, dialogs, source, timeout,
) -> None:
    request = _request(timeout_s=timeout) if source == "request" else _request()
    kwargs = {"timeout_s": timeout} if source == "override" else {}
    dialog = dialogs(request, **kwargs)
    seen = []
    dialog.decided.connect(seen.append)
    qapp.processEvents()
    assert seen == [False]
    assert dialog.timed_out is True
    assert dialog.gesture_id == ""
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert not dialog._timer.isActive()


def test_expired_request_denies_on_first_event_turn(qapp, dialogs) -> None:
    dialog = dialogs(_request(created_at="2000-01-01T00:00:00+00:00"))
    seen = []
    dialog.decided.connect(seen.append)
    qapp.processEvents()
    assert seen == [False]
    assert dialog.timed_out is True
    assert not dialog._timer.isActive()


def test_zero_timeout_cannot_approve_before_the_timer_fires(dialogs) -> None:
    broker = ApprovalBroker()
    dialog = dialogs(_request(timeout_s=0.0), broker)
    seen = []
    dialog.decided.connect(seen.append)
    dialog._on_approve()
    assert seen == [False]
    assert dialog.timed_out is True
    assert broker._gestures == set()
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_positive_request_timeout_keeps_countdown_active(dialogs) -> None:
    dialog = dialogs(_request(timeout_s=9.0))
    assert "9" in dialog._countdown.text()
    assert dialog._timer.isActive()
    assert dialog.timed_out is False


@pytest.mark.parametrize("first", ["_on_approve", "_on_deny", "_on_timeout"])
def test_only_first_decision_can_issue_a_gesture_or_change_result(dialogs, first) -> None:
    broker = ApprovalBroker()
    dialog = dialogs(broker=broker)
    seen, finished = [], []
    dialog.decided.connect(seen.append)
    dialog.finished.connect(finished.append)
    getattr(dialog, first)()
    gesture = dialog.gesture_id
    dialog._on_approve()
    dialog._on_deny()
    dialog._on_timeout()
    dialog.reject()
    dialog._tick()
    approved = first == "_on_approve"
    expected = QDialog.DialogCode.Accepted if approved else QDialog.DialogCode.Rejected
    assert seen == [approved]
    assert finished == [int(expected)]
    assert dialog.result() == expected
    assert dialog.timed_out is (first == "_on_timeout")
    assert dialog.gesture_id == gesture
    assert len(broker._gestures) == int(approved)
    assert not dialog._timer.isActive()


@pytest.mark.parametrize("approved", [True, False])
def test_decided_subscriber_cannot_reenter_and_change_decision(dialogs, approved) -> None:
    broker = ApprovalBroker()
    dialog = dialogs(broker=broker)
    seen = []

    def reenter(value) -> None:
        seen.append(value)
        if len(seen) == 1:
            dialog._on_approve()
            dialog._on_timeout()
            dialog.reject()

    dialog.decided.connect(reenter)
    (dialog._on_approve if approved else dialog._on_deny)()
    assert seen == [approved]
    assert dialog.timed_out is False
    assert len(broker._gestures) == int(approved)


def test_gesture_issuer_cannot_reenter_approval(dialogs, monkeypatch) -> None:
    broker = ApprovalBroker()
    dialog = dialogs(broker=broker)
    calls, seen = [], []

    def issue() -> str:
        calls.append(True)
        if len(calls) == 1:
            dialog._on_approve()
            dialog._on_timeout()
        return "ui-gesture"

    monkeypatch.setattr(broker, "issue_gesture", issue)
    dialog.decided.connect(seen.append)
    dialog._on_approve()
    assert calls == [True]
    assert seen == [True]
    assert dialog.gesture_id == "ui-gesture"
    assert dialog.timed_out is False


@pytest.mark.parametrize("error", [RuntimeError, OSError])
def test_gesture_failure_finishes_as_a_single_denial(dialogs, monkeypatch, error) -> None:
    broker = ApprovalBroker()
    dialog = dialogs(broker=broker)
    seen, finished = [], []

    def fail() -> Never:
        raise error("gesture unavailable")

    monkeypatch.setattr(broker, "issue_gesture", fail)
    dialog.decided.connect(seen.append)
    dialog.finished.connect(finished.append)
    dialog._on_approve()
    dialog._on_timeout()
    dialog.reject()
    assert seen == [False]
    assert finished == [int(QDialog.DialogCode.Rejected)]
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert dialog.gesture_id == ""
    assert dialog.timed_out is False
    assert not dialog._timer.isActive()


@pytest.mark.parametrize("exit_path", ["deny", "timeout", "reject", "close", "escape"])
def test_every_rejection_path_notifies_exactly_once(dialogs, exit_path) -> None:
    dialog = dialogs()
    dialog.show()
    seen, finished = [], []
    dialog.decided.connect(seen.append)
    dialog.finished.connect(finished.append)
    if exit_path == "escape":
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
    else:
        {"deny": dialog._on_deny, "timeout": dialog._on_timeout,
         "reject": dialog.reject, "close": dialog.close}[exit_path]()
    dialog._on_deny()
    dialog._on_timeout()
    dialog.reject()
    assert seen == [False]
    assert finished == [int(QDialog.DialogCode.Rejected)]
    assert dialog.timed_out is (exit_path == "timeout")
    assert dialog.gesture_id == ""
    assert not dialog.isVisible()
    assert not dialog._timer.isActive()
