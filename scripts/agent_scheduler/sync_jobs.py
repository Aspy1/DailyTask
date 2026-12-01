# ruff: noqa: ANN001, ANN201, S603
"""Copy fixed files from newly completed wave jobs, once per job."""

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

WS = Path(r"D:\ClaudeCoding\星驰docker\workspace\日程规划")
SCHED = WS / "复盘记录" / "调度"
REAL = Path(r"D:\ClaudeCoding\日程规划")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", default="state-wave11-claude.json")
    parser.add_argument("--synced", default="synced-jobs.txt")
    parser.add_argument("--include-src", action="store_true")
    parser.add_argument("--mark-only", action="store_true")
    args = parser.parse_args()
    state = json.loads((SCHED / args.state).read_text(encoding="utf-8"))["jobs"]
    synced_path = SCHED / args.synced
    synced = set(synced_path.read_text(encoding="utf-8").split()) if synced_path.exists() else set()
    copied = marked = 0
    for key, job in state.items():
        if job["status"] != "done" or key in synced:
            continue
        rows_path = SCHED / "jobs-wave11" / key / "结果.csv"
        try:
            rows = list(csv.DictReader(rows_path.open(encoding="utf-8-sig")))
        except OSError:
            rows = []
        for row in rows:
            if row.get("status") != "fixed":
                continue
            for item in (row.get("files_changed") or "").replace("|", ";").replace(",", ";").split(";"):
                item = item.strip().strip("`")
                if not item or not item.startswith("tests/") and not args.include_src:
                    continue
                src, dst = WS / item, REAL / item
                if src.exists() and not args.mark_only:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src, dst)
                    copied += 1
        synced.add(key)
        marked += 1
    synced_path.write_text("\n".join(sorted(synced)) + "\n", encoding="utf-8")
    print("jobs marked", marked, "files copied", copied, "total synced", len(synced))
    return 0


if __name__ == "__main__":
    sys.exit(main())
