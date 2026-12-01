"""同目录唯一临时文件的原子写。

两个写入者若共用固定的 `<name>.tmp`，会互相截断/删除对方的临时文件
（P0：`settings_manager`、`semester_paths`、`data_manager` 的冲突副本）。
这里每次用 `mkstemp` 申请独立临时名，写完 `os.replace`，失败只清理自己的临时文件。
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO


@contextlib.contextmanager
def atomic_text_writer(
    path: Path, *, encoding: str = "utf-8", newline: str = "",
) -> Iterator[TextIO]:
    """向 `path` 原子写文本；`with` 正常退出才替换目标。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline=newline) as handle:
            yield handle
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()
