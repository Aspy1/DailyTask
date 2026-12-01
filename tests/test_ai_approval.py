"""审批门（H1/P0）：允许 / 拒绝 / 超时 / 伪造手势，以及**离屏弹窗**。

三条必须成立的性质（论文 P5「同机 approval 可被 agent 绕过」的对策）：
1. 没有界面 = **不执行**（不是"默认通过"）；
2. 拒绝 / 超时 / 关窗口 = **不执行**；
3. 未由当前 broker 签发的样本及已消费令牌被拒绝；不据此推断 UI 独占签发或请求隔离。
"""

import time
from typing import TYPE_CHECKING

import pytest

from src.services import ai_approval

if TYPE_CHECKING:
    from src.ui.widgets.ai_approval_dialog import ApprovalDialog


def _request(broker: ai_approval.ApprovalBroker) -> ai_approval.ApprovalRequest:
    return broker.new_request(
        'python scripts/actions.py delete_item --id i_001', "delete_item", "high_write",
        object_label="布洛芬", write_target="inventory.json",
        before={"exists": True}, after={"exists": False})


# ── broker：四种结局 ───────────────────────────────────────

def test_no_ui_denies_immediately() -> None:
    """⭐ 没有界面（脚本 / 评估 / 无 UI 单测）→ 立刻拒绝，**不会**卡 120s。"""
    broker = ai_approval.ApprovalBroker(timeout_s=30)
    started = time.monotonic()
    outcome = broker.request(_request(broker))
    assert outcome.granted is False
    assert outcome.reason == ai_approval.NO_UI
    assert time.monotonic() - started < 1.0


def test_approve_returns_the_ui_gesture() -> None:
    broker = ai_approval.ApprovalBroker(timeout_s=5)
    broker.attach()
    seen: list[ai_approval.ApprovalRequest] = []
    issued: list[str] = []

    def approve(request: ai_approval.ApprovalRequest) -> None:
        seen.append(request)
        gesture = broker.issue_gesture()
        issued.append(gesture)
        broker.resolve(request.request_id, True, gesture)

    broker.approval_requested.connect(approve)
    outcome = broker.request(_request(broker))
    assert outcome.granted is True and outcome.reason == ai_approval.APPROVED
    assert len(outcome.gesture_id) == 16
    assert issued == [outcome.gesture_id]
    assert len(seen) == 1
    assert seen[0].object_label == "布洛芬"
    assert broker.pending == 0


def test_deny_returns_no_gesture() -> None:
    broker = ai_approval.ApprovalBroker(timeout_s=5)
    broker.attach()
    seen: list[ai_approval.ApprovalRequest] = []

    def deny(request: ai_approval.ApprovalRequest) -> None:
        seen.append(request)
        broker.resolve(request.request_id, False)

    broker.approval_requested.connect(deny)
    outcome = broker.request(_request(broker))
    assert outcome.granted is False and outcome.reason == ai_approval.DENIED
    assert outcome.gesture_id == ""
    assert len(seen) == 1
    assert seen[0].object_label == "布洛芬"
    assert broker.pending == 0


def test_deny_is_still_a_denial_when_a_gesture_is_handed_in() -> None:
    """⭐ 「拒绝」就是拒绝 —— 手里有没有 gesture 都不改变结论，而且它会作废。

    审计日志靠 `reason` 区分"用户拒绝"与"已批准"；以前拒绝被标成 `approved`，
    事后核查时分不清这两件事（`denied_by_user` 也永远为假）。
    """
    broker = ai_approval.ApprovalBroker(timeout_s=5)
    broker.attach()

    def deny(request: ai_approval.ApprovalRequest) -> None:
        broker.resolve(request.request_id, False, broker.issue_gesture())

    broker.approval_requested.connect(deny)
    outcome = broker.request(_request(broker))
    assert outcome.granted is False
    assert outcome.reason == ai_approval.DENIED and outcome.denied_by_user
    assert outcome.gesture_id == ""
    assert broker._gestures == set(), "拒绝时交来的 gesture 必须作废（一次性）"


def test_denied_high_risk_action_writes_nothing_and_is_audited(sandbox) -> None:
    """⭐ 端到端（执行门 + 审计）：审批被拒绝 → **一条命令都不执行**，审计记 `denied`。

    这是 H1/P0 真正要保的性质：不是"弹了框"，而是**没人点允许就没有写入**；
    而且事后能从审计日志看出"是用户拒绝的"，不是"已批准"。
    """
    import json

    from src.services import ai_audit, ai_guard

    inventory = sandbox / "inventory.json"
    inventory.write_text(json.dumps({"items": [{"id": "i_001", "name": "布洛芬"}],
                                     "locations": []}), encoding="utf-8")
    original_bytes = inventory.read_bytes()
    log = ai_audit.AuditLog(sandbox / "ai_actions.jsonl")
    broker = ai_approval.ApprovalBroker(timeout_s=5)
    broker.attach()
    broker.approval_requested.connect(
        lambda request: broker.resolve(request.request_id, False))
    executed: list[str] = []

    def executor(command: str) -> str:      # 真执行器换成探针：被拒绝时它不该被调用
        executed.append(command)
        return "OK delete_item i_001"

    batch = ai_guard.run_batch(
        ['python scripts/actions.py delete_item --id i_001'],
        data_dir=sandbox, broker=broker, audit=log, request_id="r1", executor=executor)

    assert executed == [], "被拒绝的命令绝不能被执行"
    assert batch.runs[0].executed is False
    assert inventory.read_bytes() == original_bytes, "清单必须逐字节原样不动"
    approvals = [r for r in log.read() if r["kind"] == "approval"]
    request_approvals = [r for r in approvals if r["request_id"] == "r1"]
    assert len(request_approvals) == len(approvals) == 1, "当前请求必须有且仅有一条审批记录，且不得有错请求记录"
    assert request_approvals[0]["granted"] is False
    assert request_approvals[0]["reason"] == ai_approval.DENIED


@pytest.mark.parametrize("approve_before_deadline", [False, True],
                         ids=["timeout", "approve-before-deadline"])
def test_timeout_is_a_denial(monkeypatch, approve_before_deadline: bool) -> None:
    """用受控 Event.wait 推进虚拟时钟，核对截止边界、在途清理和迟到答复。"""
    timeout_s = 0.05
    broker = ai_approval.ApprovalBroker(timeout_s=timeout_s)
    broker.attach()
    request = _request(broker)
    pending = ai_approval._Pending()
    now = 0.0
    waits: list[float] = []
    issued: list[str] = []

    def wait_until_deadline(timeout: float) -> bool:
        nonlocal now
        waits.append(timeout)
        assert timeout == timeout_s, "等待预算必须完整，不能过早超时"
        now = timeout_s - 0.001
        assert broker.pending == 1
        assert broker._pending[request.request_id] is pending
        assert pending.outcome is None and not pending.event.is_set()
        if approve_before_deadline:
            issued.append(broker.issue_gesture())
            assert broker.resolve(request.request_id, True, issued[0]) is True
        else:
            now = timeout_s
        return pending.event.is_set()

    monkeypatch.setattr(pending.event, "wait", wait_until_deadline)
    monkeypatch.setattr(ai_approval, "_Pending", lambda: pending)
    outcome = broker.request(request)

    assert waits == [timeout_s], "请求必须实际进入且仅进入一次限时等待"
    assert now == pytest.approx(timeout_s - 0.001 if approve_before_deadline else timeout_s)
    assert outcome.granted is approve_before_deadline
    expected_reason = ai_approval.APPROVED if approve_before_deadline else ai_approval.TIMEOUT
    assert outcome.reason == expected_reason
    assert outcome.gesture_id == (issued[0] if approve_before_deadline else "")
    assert broker.pending == 0
    assert request.request_id not in broker._pending
    assert broker._gestures == set(), "超时不产生令牌，批准时签发的令牌必须已消费"
    now = timeout_s + 0.001
    assert broker.resolve(request.request_id, True, outcome.gesture_id) is False
    assert broker.pending == 0 and broker._gestures == set()
    assert pending.outcome == (outcome if approve_before_deadline else None)


def test_forged_gesture_is_rejected() -> None:
    """仅验证未签发的固定样本被拒绝，不证明 UI 独占签发或授权隔离。"""
    broker = ai_approval.ApprovalBroker(timeout_s=5)
    broker.attach()

    def forge(request: ai_approval.ApprovalRequest) -> None:
        broker.resolve(request.request_id, True, "deadbeefdeadbeef")

    broker.approval_requested.connect(forge)
    outcome = broker.request(_request(broker))
    assert outcome.granted is False
    assert outcome.reason == ai_approval.INVALID_GESTURE
    assert outcome.gesture_id == ""
    assert broker.pending == 0


def test_gesture_from_another_broker_is_rejected() -> None:
    """另一个 broker 真正签发的令牌也不能用于当前 broker。"""
    issuer = ai_approval.ApprovalBroker(timeout_s=5)
    gesture = issuer.issue_gesture()
    broker = ai_approval.ApprovalBroker(timeout_s=5)
    broker.attach()
    broker.approval_requested.connect(
        lambda request: broker.resolve(request.request_id, True, gesture))

    outcome = broker.request(_request(broker))

    assert outcome.granted is False
    assert outcome.reason == ai_approval.INVALID_GESTURE
    assert outcome.gesture_id == ""
    assert gesture in issuer._gestures
    assert broker.pending == 0


def test_gesture_is_single_use() -> None:
    """已批准请求消费的令牌，在另一个新请求中重放也必须被拒绝。"""
    broker = ai_approval.ApprovalBroker(timeout_s=5)
    broker.attach()
    gesture = broker.issue_gesture()

    def reuse(request: ai_approval.ApprovalRequest) -> None:
        broker.resolve(request.request_id, True, gesture)

    broker.approval_requested.connect(reuse)
    first_request, second_request = _request(broker), _request(broker)
    assert first_request.request_id != second_request.request_id
    first = broker.request(first_request)
    second = broker.request(second_request)

    assert first.granted is True and first.reason == ai_approval.APPROVED
    assert first.gesture_id == gesture
    assert second.granted is False
    assert second.reason == ai_approval.INVALID_GESTURE
    assert second.gesture_id == ""
    assert broker.pending == 0


def test_unconsumed_gesture_is_not_bound_to_a_request() -> None:
    """记录当前边界：请求 A 期间签发但未消费的令牌可批准请求 B，并非请求隔离。"""
    broker = ai_approval.ApprovalBroker(timeout_s=5)
    broker.attach()
    first_request, second_request = _request(broker), _request(broker)
    issued: list[str] = []

    def decide(request: ai_approval.ApprovalRequest) -> None:
        if request.request_id == first_request.request_id:
            issued.append(broker.issue_gesture())
            broker.resolve(request.request_id, False)
        else:
            broker.resolve(request.request_id, True, issued[0])

    broker.approval_requested.connect(decide)
    assert first_request.request_id != second_request.request_id
    first = broker.request(first_request)
    second = broker.request(second_request)

    assert first.granted is False and first.reason == ai_approval.DENIED
    assert first.gesture_id == ""
    assert len(issued) == 1
    assert second.granted is True and second.reason == ai_approval.APPROVED
    assert second.gesture_id == issued[0]
    assert broker.pending == 0


def test_issue_gesture_is_callable_without_ui_attached() -> None:
    """受控的直接 API 调用无需 UI 即可签发；这不是 UI 独占或进程隔离证明。"""
    broker = ai_approval.ApprovalBroker(timeout_s=5)

    gesture = broker.issue_gesture()
    outcome = broker.request(_request(broker))

    assert len(gesture) == 16
    assert gesture in broker._gestures
    assert outcome.granted is False and outcome.reason == ai_approval.NO_UI
    assert outcome.gesture_id == ""
    assert broker.pending == 0


# ── 离屏弹窗（QDialog 不出屏，直接调出口）──────────────────

def _dialog(qapp, broker=None,
            timeout_s: float = 120.0) -> tuple[ai_approval.ApprovalBroker, "ApprovalDialog"]:
    from src.ui.widgets.ai_approval_dialog import ApprovalDialog

    broker = broker or ai_approval.ApprovalBroker(timeout_s=timeout_s)
    request = _request(broker)
    return broker, ApprovalDialog(request, broker, None, timeout_s)


def test_dialog_shows_command_object_diff_and_target(qapp) -> None:
    """离屏显示后逐项检查审批信息可见且可滚动到；不证明真实渲染或可访问性。"""
    from PySide6.QtWidgets import QLabel, QScrollArea

    _broker, dialog = _dialog(qapp)
    try:
        dialog.show()
        qapp.processEvents()
        assert dialog.isVisible()
        assert dialog.windowTitle()
        scroll_areas = dialog.findChildren(QScrollArea)
        assert len(scroll_areas) == 1
        scroll = scroll_areas[0]
        viewport = scroll.viewport()
        assert viewport.isVisible()
        labels = dialog.findChildren(QLabel)
        for expected in (
            "python scripts/actions.py delete_item --id i_001",
            "布洛芬",
            "inventory.json",
            "exists: True → False",
        ):
            matches = [label for label in labels if expected in label.text()]
            assert len(matches) == 1, f"审批信息须有独立且唯一的标签：{expected}"
            label = matches[0]
            labels.remove(label)
            assert label.isVisible(), f"审批信息被隐藏：{expected}"
            assert not label.rect().isEmpty(), f"审批信息没有布局空间：{expected}"
            scroll.ensureWidgetVisible(label)
            qapp.processEvents()
            assert not label.visibleRegion().isEmpty(), f"审批信息被裁剪：{expected}"
            bounds = label.rect().translated(label.mapTo(viewport, label.rect().topLeft()))
            assert viewport.rect().contains(bounds), f"审批信息无法完整滚动到视口内：{expected}"
    finally:
        dialog.close()


def test_dialog_approve_issues_a_ui_gesture(qapp) -> None:
    """真实点击允许按钮，并通过 broker 的公开接口验证签发结果。"""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QPushButton

    from src.i18n.loader import tr

    broker, dialog = _dialog(qapp, timeout_s=5.0)
    seen: list[bool] = []
    dialog.decided.connect(seen.append)
    try:
        dialog.show()
        qapp.processEvents()
        approve_buttons = [
            button for button in dialog.findChildren(QPushButton)
            if button.text() == tr("dialog.ai_approval.btn_approve")
        ]
        assert len(approve_buttons) == 1
        approve_button = approve_buttons[0]
        assert approve_button.isVisible() and approve_button.isEnabled()
        QTest.mouseClick(approve_button, Qt.MouseButton.LeftButton)
        qapp.processEvents()

        assert seen == [True]
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert len(dialog.gesture_id) == 16

        broker.attach()
        broker.approval_requested.connect(
            lambda request: broker.resolve(request.request_id, True, dialog.gesture_id))
        outcome = broker.request(dialog.request)
        assert outcome.granted is True and outcome.reason == ai_approval.APPROVED
        assert outcome.gesture_id == dialog.gesture_id
        assert broker.pending == 0
    finally:
        dialog.close()
        broker.detach()


def test_dialog_deny_has_no_gesture(qapp) -> None:
    _broker, dialog = _dialog(qapp)
    seen: list[bool] = []
    dialog.decided.connect(seen.append)
    dialog._on_deny()
    assert seen == [False]
    assert dialog.gesture_id == "" and dialog.timed_out is False


def test_dialog_timeout_counts_as_deny(qapp, monkeypatch) -> None:
    """冻结请求时刻并手动发送定时节拍，覆盖正剩余时间、归零及重复通知。"""
    from datetime import datetime

    from PySide6.QtWidgets import QDialog

    from src.ui.widgets import ai_approval_dialog

    broker = ai_approval.ApprovalBroker(timeout_s=2.0)
    request = _request(broker)
    created_at = datetime.fromisoformat(request.created_at)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return created_at.astimezone(tz)

    monkeypatch.setattr(ai_approval_dialog, "datetime", FrozenDateTime)
    dialog = ai_approval_dialog.ApprovalDialog(request, broker, None, 2.0)
    seen: list[bool] = []
    finished: list[int] = []
    dialog.decided.connect(seen.append)
    dialog.finished.connect(finished.append)
    try:
        dialog.show()
        assert dialog._remaining == 2.0
        assert dialog._timer.isActive()
        assert dialog._timer.interval() == 1000

        # 走真实 QTimer 的信号接线，不直接调用 _tick 掩盖漏接信号。
        dialog._timer.timeout.emit()
        assert dialog._remaining == 1.0
        assert seen == [] and finished == []
        assert dialog.isVisible() and dialog._timer.isActive()
        assert dialog.timed_out is False and dialog.gesture_id == ""

        dialog._timer.timeout.emit()
        assert dialog._remaining == 0.0
        assert seen == [False]
        assert finished == [QDialog.DialogCode.Rejected]
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert not dialog.isVisible() and not dialog._timer.isActive()
        assert dialog.timed_out is True and dialog.gesture_id == ""

        for _ in range(3):
            dialog._timer.timeout.emit()
        assert seen == [False]
        assert finished == [QDialog.DialogCode.Rejected]
        assert dialog._remaining == 0.0
        assert dialog.timed_out is True and dialog.gesture_id == ""
        assert not dialog._timer.isActive()
    finally:
        dialog._timer.stop()
        dialog.close()


def test_dialog_countdown_text_is_visible(qapp, monkeypatch) -> None:
    """离屏检查完整秒数文案、逐秒更新及归零关闭；不证明实际渲染。"""
    from src.i18n.loader import tr
    from src.ui.widgets import ai_approval_dialog

    # 隔离请求创建耗时，停止真实计时后由测试逐次发送节拍。
    monkeypatch.setattr(ai_approval_dialog, "_remaining_timeout", lambda *_args: 9.0)
    _broker, dialog = _dialog(qapp, timeout_s=9.0)
    dialog._timer.stop()
    try:
        dialog.show()
        qapp.processEvents()
        hint = tr("dialog.ai_approval.hint")
        for seconds in range(9, 0, -1):
            assert dialog._remaining == float(seconds)
            assert dialog._countdown.text() == (
                f"{hint}\n剩余 {seconds} 秒，超时按拒绝处理。"
            )
            assert dialog.isVisible()
            assert dialog._countdown.isVisible()
            assert not dialog._countdown.rect().isEmpty()
            dialog._timer.timeout.emit()

        # 当前实现归零时关闭弹窗，不要求关闭后的标签显示“0 秒”。
        assert dialog._remaining == 0.0
        assert dialog.timed_out is True
        assert dialog.gesture_id == ""
        assert not dialog.isVisible()
    finally:
        dialog._timer.stop()
        dialog.close()


@pytest.mark.parametrize(
    ("timed_out", "expected_reason"),
    [(True, ai_approval.TIMEOUT), (False, ai_approval.DENIED)],
    ids=["timeout", "user-denied"],
)
def test_prompt_timeout_is_recorded_as_timeout(
    qapp, monkeypatch, timed_out: bool, expected_reason: str,
) -> None:
    """相同 Rejected 返回码下，超时与用户拒绝必须由 timed_out 标志区分。"""
    from PySide6.QtWidgets import QDialog

    from src.ui.widgets import ai_approval_dialog

    class _RejectedDialog:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.gesture_id = ""
            self.timed_out = timed_out

        def exec(self) -> QDialog.DialogCode:
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ai_approval_dialog, "ApprovalDialog", _RejectedDialog)
    broker = ai_approval.ApprovalBroker(timeout_s=5)
    prompt = ai_approval_dialog.ApprovalPrompt(broker, None)   # attach + connect
    try:
        outcome = broker.request(_request(broker))
    finally:
        prompt.shutdown()
    assert outcome.granted is False
    assert outcome.reason == expected_reason
    assert outcome.gesture_id == ""
    assert broker.pending == 0
