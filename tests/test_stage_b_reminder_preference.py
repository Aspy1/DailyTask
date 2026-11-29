# ruff: noqa: ANN002, ANN003, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Reminder preference parsing regressions for fix-013."""

from io import BytesIO
from pathlib import Path
from typing import Never

import pytest

from src.services import reminder_preference as preference


@pytest.mark.parametrize(("value", "enabled"), [
    (b"on", True),
    (b"off", False),
    (b"ON\n", True),
    (b"OFF\r\n", False),
    (b" on \n", True),
    (b" off \n", False),
    (b"", False),
    (b" \n", False),
    (b"broken", False),
    (b"on\x00", False),
    (b"on" + b" " * 1024, False),
    (b"off" + b"x" * 1024, False),
])
def test_preference_accepts_only_bounded_normalized_tokens(sandbox, value, enabled) -> None:
    target = sandbox / "backup" / "reminder-preference"
    target.parent.mkdir()
    target.write_bytes(value)
    assert preference.reminders_enabled(sandbox) is enabled


@pytest.mark.parametrize(("extra", "enabled"), [(0, True), (1, False)])
def test_preference_enforces_exact_size_boundary(sandbox, extra, enabled) -> None:
    target = sandbox / "backup" / "reminder-preference"
    target.parent.mkdir()
    padding = preference.MAX_PREFERENCE_BYTES - len(b"on") + extra
    target.write_bytes(b"on" + b" " * padding)
    assert preference.reminders_enabled(sandbox) is enabled


def test_missing_preference_keeps_legacy_enabled_default(sandbox) -> None:
    assert preference.reminders_enabled(sandbox) is True


def test_unreadable_preference_disables_reminders(sandbox, monkeypatch) -> None:
    def denied(path, *args, **kwargs) -> Never:
        raise PermissionError("preference unavailable")

    monkeypatch.setattr(Path, "open", denied)
    assert preference.reminders_enabled(sandbox) is False


def test_directory_in_place_of_preference_disables_reminders(sandbox) -> None:
    (sandbox / "backup" / "reminder-preference").mkdir(parents=True)
    assert preference.reminders_enabled(sandbox) is False


def test_preference_read_has_an_explicit_byte_limit(sandbox, monkeypatch) -> None:
    requested = []

    class RecordingReader(BytesIO):
        def read(self, size=-1):
            requested.append(size)
            return super().read(size)

    reader = RecordingReader(b"on" + b" " * 1024)
    monkeypatch.setattr(Path, "open", lambda *args, **kwargs: reader)
    assert preference.reminders_enabled(sandbox) is False
    assert requested == [preference.MAX_PREFERENCE_BYTES + 1]
