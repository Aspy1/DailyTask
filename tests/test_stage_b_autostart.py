# ruff: noqa: ANN002
"""自启注册表服务的纯单元测试（不碰真实注册表）。"""

from src.services import autostart


class _Key:
    closed = False

    def Close(self) -> None:
        self.closed = True


def test_set_autostart_writes_and_deletes(monkeypatch) -> None:
    key = _Key()
    writes: list[tuple] = []
    deletes: list[tuple] = []
    monkeypatch.setattr(autostart.winreg, "OpenKey", lambda *args: key)
    monkeypatch.setattr(autostart.winreg, "SetValueEx",
                        lambda *args: writes.append(args))
    monkeypatch.setattr(autostart.winreg, "DeleteValue",
                        lambda *args: deletes.append(args))

    autostart.set_autostart(True)
    assert writes and writes[0][1] == autostart.APP_REGISTRY_NAME
    assert key.closed is True

    key.closed = False
    autostart.set_autostart(False)
    assert deletes and deletes[0][1] == autostart.APP_REGISTRY_NAME
    assert key.closed is True


def test_set_autostart_ignores_missing_registry(monkeypatch) -> None:
    calls: list[int] = []

    def fail(*_args) -> None:
        calls.append(1)
        raise OSError("no registry")

    monkeypatch.setattr(autostart.winreg, "OpenKey", fail)
    autostart.set_autostart(True)
    assert calls == [1]


def test_startup_command_quotes_executable_and_main() -> None:
    command = autostart._get_startup_command()
    assert command.count('"') >= 4
    assert "main.py" in command
