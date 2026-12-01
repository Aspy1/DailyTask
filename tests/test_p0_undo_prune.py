"""P0：撤销索引裁剪的顺序与在途记录保护。"""

import json
from unittest.mock import Mock

import pytest

from src.services import ai_undo


def _store(tmp_path) -> ai_undo.SnapshotStore:
    (tmp_path / "inventory.json").write_text(
        json.dumps({"_version": 1, "items": []}), encoding="utf-8")
    return ai_undo.SnapshotStore(tmp_path / ai_undo.DIR_NAME, keep=1)


def _finalize(store: ai_undo.SnapshotStore, snapshot: ai_undo.Snapshot) -> None:
    snapshot.after_hash = "changed"
    snapshot.operation_id = "op"
    store._write_index([snapshot])


def test_prune_keeps_blob_when_index_write_fails(tmp_path) -> None:
    store = _store(tmp_path)
    first = store.capture("first", "add_item")
    assert first is not None
    _finalize(store, first)
    blob = store.root / first.blob
    assert blob.exists()

    store._write_index = Mock(side_effect=OSError("index locked"))  # type: ignore[method-assign]
    with pytest.raises(OSError, match="index locked"):
        store.capture("second", "add_item")

    assert blob.exists(), "索引没写成功就删了旧 blob"
    assert [item.snapshot_id for item in store.list()] == [first.snapshot_id]


def test_in_flight_snapshot_is_not_pruned(tmp_path) -> None:
    store = _store(tmp_path)
    first = store.capture("first", "add_item")
    assert first is not None

    second = store.capture("second", "add_item")

    assert second is not None
    ids = [item.snapshot_id for item in store.list()]
    assert ids == [first.snapshot_id, second.snapshot_id]
    assert (store.root / first.blob).exists()


def test_pending_repair_snapshot_is_not_pruned(tmp_path) -> None:
    store = _store(tmp_path)
    first = store.capture("first", "add_item")
    assert first is not None
    first.pending_repair = True
    store._write_index([first])

    second = store.capture("second", "add_item")

    assert second is not None
    assert (store.root / first.blob).exists()
    assert first.snapshot_id in [item.snapshot_id for item in store.list()]
