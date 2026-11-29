"""等待调度提醒：出现新提醒或超时后退出，让主进程被唤醒。

用法：
    python watch.py --dir 提醒 --max-wait 1800
"""
import argparse
import time
from datetime import datetime
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True, type=Path)
    parser.add_argument("--max-wait", type=int, default=1800)
    args = parser.parse_args()
    args.dir.mkdir(parents=True, exist_ok=True)
    start = time.time()
    baseline = {p.name: p.stat().st_mtime for p in args.dir.glob("*.md")}
    while True:
        time.sleep(30)
        files = sorted(args.dir.glob("*.md"), key=lambda p: p.stat().st_mtime)
        new = [p for p in files if p.name not in baseline
               or p.stat().st_mtime > baseline.get(p.name, 0)]
        if new:
            latest = new[-1]
            print(f"[watch] 新提醒 {latest.name} @ {datetime.now():%H:%M:%S}")
            print(latest.read_text(encoding="utf-8", errors="replace"))
            return
        if time.time() - start >= args.max_wait:
            print(f"[watch] 超时 {args.max_wait}s，无新提醒")
            return


if __name__ == "__main__":
    main()
