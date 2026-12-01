"""Windows 开机自启：注册表 Run 项的读写。

独立于 `src.app`，让 UI 不必反向依赖组装入口（S-03 / import-linter forbidden）。
"""

from __future__ import annotations

import logging
import sys
import winreg
from pathlib import Path

REGISTRY_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REGISTRY_NAME = "StudentScheduler"

logger = logging.getLogger(__name__)


def _get_startup_command() -> str:
    """Build the command line for auto-start (uses pythonw to avoid console)."""
    main_py = str(Path(__file__).parent.parent.parent / "main.py")
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if pythonw.exists():
        return f'"{pythonw}" "{main_py}"'
    return f'"{sys.executable}" "{main_py}"'


def set_autostart(enabled: bool) -> None:
    """Write or remove the Windows registry Run entry for auto-start."""
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, REGISTRY_RUN_KEY, 0,
            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE,
        )
    except OSError:
        return

    try:
        if enabled:
            winreg.SetValueEx(key, APP_REGISTRY_NAME, 0, winreg.REG_SZ, _get_startup_command())
        else:
            try:
                winreg.DeleteValue(key, APP_REGISTRY_NAME)
            except OSError:
                logger.debug("set_autostart 中忽略异常", exc_info=True)
    finally:
        key.Close()
