# ruff: noqa: ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-019 execution receipts; behavioral tests require the host environment."""

from typing import Never
from unittest.mock import Mock

import pytest

from src.services import ai_guard, ai_policy, ai_undo, ai_verify
from src.services.ai_verify_coverage import Verdict

COMMANDS = [f'python scripts/actions.py add_item --name "paper-{i}"' for i in range(3)]


def _stub_observers(monkeypatch):
    monkeypatch.setattr(ai_guard.ai_verify, "label_of", Mock(return_value="paper"))
    observe = Mock(return_value={})
    monkeypatch.setattr(ai_guard.ai_verify, "observe", observe)
    verify = Mock(return_value=Verdict(ai_verify.VERIFIED, "checked"))
    monkeypatch.setattr(ai_guard, "check_ex", verify)
    monkeypatch.setattr(ai_guard, "_receipt_for", Mock(return_value=None))
    return observe, verify


def test_batch_keeps_completed_run_and_marks_unstarted_commands(sandbox, monkeypatch) -> None:
    completed = ai_guard.CommandRun(COMMANDS[0], result="OK committed", executed=True)
    run_one = Mock(side_effect=[completed, RuntimeError("preflight failed")])
    monkeypatch.setattr(ai_guard, "_run_one", run_one)

    batch = ai_guard.run_batch(COMMANDS, data_dir=sandbox, executor=Mock())

    assert len(batch.runs) == len(COMMANDS)
    assert batch.runs[0] is completed
    assert run_one.call_count == 2
    assert [run.command for run in batch.runs] == COMMANDS
    assert all(not run.executed for run in batch.runs[1:])
    assert "RuntimeError" in batch.runs[1].blocked_reason
    assert batch.runs[2].blocked_reason


def test_batch_keeps_actual_write_when_next_executor_raises(sandbox, monkeypatch) -> None:
    _stub_observers(monkeypatch)
    target = sandbox / "guard-fix019.txt"
    calls = []

    def execute(command) -> str:
        calls.append(command)
        if command == COMMANDS[1]:
            raise RuntimeError("executor failed")
        target.write_text(command, encoding="utf-8")
        return "OK committed"

    batch = ai_guard.run_batch(COMMANDS[:2], data_dir=sandbox, executor=execute)

    assert calls == COMMANDS[:2]
    assert target.read_text(encoding="utf-8") == COMMANDS[0]
    assert batch.runs[0].result == "OK committed"
    assert batch.runs[1].executed is True
    assert batch.runs[1].verdict.state == ai_verify.UNVERIFIED
    assert "RuntimeError" in batch.runs[1].result
    assert batch.blocked == []


@pytest.mark.parametrize("stage", ["observe", "verify", "audit_action", "audit_verify"])
def test_post_execution_failure_retains_result_and_snapshot(sandbox, monkeypatch, stage) -> None:
    observe, verify = _stub_observers(monkeypatch)
    snapshot = ai_undo.Snapshot("fix019-snapshot")
    store = Mock()
    store.capture.return_value = snapshot
    store.finalize.return_value = snapshot
    audit = Mock()
    if stage == "observe":
        observe.side_effect = [{}, RuntimeError("post-observation failed")]
    elif stage == "verify":
        verify.side_effect = RuntimeError("verification failed")
    else:
        getattr(audit, stage.removeprefix("audit_")).side_effect = RuntimeError(stage)
    target = sandbox / "guard-fix019.txt"

    def execute(_command) -> str:
        target.write_text("committed", encoding="utf-8")
        return "OK committed"

    batch = ai_guard.run_batch([COMMANDS[0]], data_dir=sandbox, undo=store,
                               audit=audit, executor=execute)

    run = batch.runs[0]
    assert target.read_text(encoding="utf-8") == "committed"
    assert run.executed is True
    assert run.snapshot_id == snapshot.snapshot_id
    assert "OK committed" in run.result and "RuntimeError" in run.result
    assert run.verdict.state == ai_verify.UNVERIFIED
    assert batch.blocked == []
    store.finalize.assert_called_once_with(snapshot, receipt=None)
    assert audit.action.called


def test_write_then_raise_still_finalizes_and_audits_uncertainty(sandbox, monkeypatch) -> None:
    _stub_observers(monkeypatch)
    snapshot = ai_undo.Snapshot("fix019-interrupted")
    store = Mock()
    store.capture.return_value = snapshot
    audit = Mock()
    target = sandbox / "guard-fix019.txt"

    def execute(_command) -> Never:
        target.write_text("committed", encoding="utf-8")
        raise RuntimeError("raised after commit")

    batch = ai_guard.run_batch([COMMANDS[0]], data_dir=sandbox, undo=store,
                               audit=audit, executor=execute)

    run = batch.runs[0]
    assert target.read_text(encoding="utf-8") == "committed"
    assert run.executed and run.snapshot_id == snapshot.snapshot_id
    assert run.verdict.state == ai_verify.UNVERIFIED
    assert "RuntimeError" in run.result
    assert snapshot.undoable is False
    store.finalize.assert_called_once_with(snapshot, receipt=None)
    assert audit.action.call_args.kwargs["snapshot_id"] == snapshot.snapshot_id
    assert audit.verify.call_args.kwargs["state"] == ai_verify.UNVERIFIED


def test_finalize_exception_preserves_committed_executor_result(sandbox, monkeypatch) -> None:
    _stub_observers(monkeypatch)
    snapshot = ai_undo.Snapshot("fix019-finalize-failed")
    store = Mock()
    store.capture.return_value = snapshot
    store.finalize.side_effect = OSError("index failed")

    batch = ai_guard.run_batch([COMMANDS[0]], data_dir=sandbox, undo=store,
                               executor=Mock(return_value="OK committed"))

    run = batch.runs[0]
    assert run.executed and run.snapshot_id == snapshot.snapshot_id
    assert "OK committed" in run.result and "OSError" in run.result
    assert run.verdict.state == ai_verify.UNVERIFIED
    assert batch.blocked == []


def test_pending_snapshot_repair_is_visible_in_receipt(sandbox, monkeypatch) -> None:
    _stub_observers(monkeypatch)
    snapshot = ai_undo.Snapshot("fix019-pending")
    store = Mock()
    store.capture.return_value = snapshot

    def finalize(_snapshot, receipt=None):
        snapshot.pending_repair = True
        return snapshot

    store.finalize.side_effect = finalize
    batch = ai_guard.run_batch([COMMANDS[0]], data_dir=sandbox, undo=store,
                               executor=Mock(return_value="OK committed"))

    run = batch.runs[0]
    assert run.executed and run.snapshot_id == snapshot.snapshot_id
    assert "OK committed" in run.result
    assert "撤销记录待修复" in run.result
    assert snapshot.undoable is False


def test_receipt_lookup_failure_does_not_claim_executor_was_called(sandbox, monkeypatch) -> None:
    _stub_observers(monkeypatch)
    monkeypatch.setattr(ai_guard, "_receipt_for", Mock(side_effect=RuntimeError("lookup")))
    store = Mock()
    store.capture.return_value = ai_undo.Snapshot("fix019-preflight")
    execute = Mock(return_value="OK committed")

    batch = ai_guard.run_batch([COMMANDS[0]], data_dir=sandbox, undo=store,
                               executor=execute)

    run = batch.runs[0]
    execute.assert_not_called()
    assert run.executed is False
    assert run.verdict.state == ai_guard.BLOCKED
    assert run.blocked_reason and "RuntimeError" in run.result


@pytest.mark.parametrize("fresh", [False, True])
def test_snapshot_finalization_keeps_existing_receipt_filter(monkeypatch, fresh) -> None:
    previous = {"operation_id": "old"}
    current = {"operation_id": "new"} if fresh else previous
    monkeypatch.setattr(ai_guard, "_receipt_for", Mock(side_effect=[previous, current]))
    snapshot = ai_undo.Snapshot("fix019-filter")
    store = Mock()
    decision = ai_policy.decide(COMMANDS[0])

    result = ai_guard._execute_with_snapshot(
        COMMANDS[0], decision, None, Mock(return_value="OK committed"), store, snapshot)

    assert result == "OK committed"
    store.finalize.assert_called_once_with(snapshot, receipt=current if fresh else None)
