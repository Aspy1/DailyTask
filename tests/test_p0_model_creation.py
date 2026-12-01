"""P0：模型首次创建的跨进程竞争与留档唯一性。"""

import json
from datetime import datetime as real_datetime

from src.models import base as base_module
from src.models.habit import HabitModel


def test_initial_creation_does_not_overwrite_race_winner(tmp_path, monkeypatch) -> None:
    path = tmp_path / "habits.json"
    winner = {"_version": 1, "habits": [{"id": "h_winner", "name": "先写者"}]}

    class _RacingLock:
        def __enter__(self) -> None:
            path.write_text(json.dumps(winner, ensure_ascii=False), encoding="utf-8")

        def __exit__(self, *_exc: object) -> None:
            return None

    monkeypatch.setattr(base_module, "file_lock", lambda _path: _RacingLock())

    HabitModel(path)

    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["habits"][0]["id"] == "h_winner", "后到者用默认模板覆盖了先写者"


def test_quarantine_keeps_each_corrupt_copy(tmp_path, monkeypatch) -> None:
    class _FixedDateTime:
        @classmethod
        def now(cls):
            return real_datetime(2026, 12, 1, 12, 0, 0)

    monkeypatch.setattr(base_module, "datetime", _FixedDateTime)
    path = tmp_path / "habits.json"
    model = HabitModel(path)

    path.write_text("bad-1", encoding="utf-8")
    first = model._quarantine()
    path.write_text("bad-2", encoding="utf-8")
    second = model._quarantine()

    assert first is not None and second is not None and first != second
    assert first.read_text(encoding="utf-8") == "bad-1"
    assert second.read_text(encoding="utf-8") == "bad-2"
