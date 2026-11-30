# ruff: noqa: ANN001, ANN201, S603, S607
"""Keep the Claude proxy listening on 8787; restart it if it dies."""

import contextlib
import socket
import subprocess
import sys
import time
from pathlib import Path

PROXY = Path(__file__).resolve().with_name("claude_proxy.py")
HOST, PORT = "127.0.0.1", 8787


def alive() -> bool:
    with contextlib.suppress(OSError):
        with socket.create_connection((HOST, PORT), timeout=2):
            return True
    return False


def main() -> int:
    while True:
        if not alive():
            subprocess.Popen([sys.executable, str(PROXY), "--port", str(PORT)],
                             cwd=str(PROXY.parent), stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        time.sleep(30)


if __name__ == "__main__":
    sys.exit(main())
