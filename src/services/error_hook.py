"""未捕获异常的统一落日志（主线程 + 子线程）。

Qt 的 Python 槽异常通常由 PySide 打印到 stderr；但**线程里的异常**默认只打印一次，
应用日志（`data/app.log`）里看不到。这里把两类都接到 `logging`，用户报障时能直接查日志。

⚠ 不弹模态框：未捕获异常可能发生在任意线程；弹窗会阻塞/递归。
"""

import logging
import sys
import threading
import traceback
from types import TracebackType

from src.services.ai_audit import redact

LOGGER_NAME = "unhandled"
_INSTALLED = False


def _redacted_exception(exc_type: type[BaseException], exc: BaseException,
                        tb: TracebackType | None) -> str:
    """Apply shared log redaction per line to preserve traceback frames."""
    detail = "".join(traceback.format_exception(exc_type, exc, tb))
    return "\n".join(redact(line) for line in detail.splitlines())


def install_exception_hooks() -> None:
    """安装一次（重复调用无副作用）。"""
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    previous = sys.excepthook

    def _hook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            previous(exc_type, exc, tb)
            return
        try:
            detail = _redacted_exception(exc_type, exc, tb)
            logging.getLogger(LOGGER_NAME).error("主线程未捕获异常：%s", detail)
        finally:
            # 保留默认行为；日志格式化或 handler 失败也必须转发原异常。
            previous(exc_type, exc, tb)

    def _thread_hook(args: threading.ExceptHookArgs) -> None:
        if args.exc_type is SystemExit:
            return
        name = redact(getattr(args.thread, "name", "?"))
        logging.getLogger(LOGGER_NAME).error(
            "线程 %s 未捕获异常：%s", name,
            _redacted_exception(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = _hook
    threading.excepthook = _thread_hook
