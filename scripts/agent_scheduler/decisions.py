"""决策/待处理台账：提醒里的问题只记账，不要求当场回答。

用法：
    python decisions.py list [--pending]
    python decisions.py add --kind decision --question "..." [--context ...] [--options ...]
    python decisions.py answer D001 "允许"
"""
import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

FIELDS = ["id", "created", "wave", "kind", "question", "context", "options",
          "status", "answer", "answered_at"]


class DecisionLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.rows: list[dict] = []
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as fh:
                self.rows = list(csv.DictReader(fh))

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(self.rows)

    def add(self, kind: str, question: str, context: str = "",
            options: str = "", wave: int = 0) -> str:
        question = question.strip()
        for row in self.rows:
            if row["kind"] == kind and row["question"].strip() == question:
                return row["id"]
        numbers = [int(row["id"][1:]) for row in self.rows if row["id"][1:].isdigit()]
        new_id = f"D{max(numbers, default=0) + 1:03d}"
        self.rows.append({
            "id": new_id,
            "created": datetime.now().strftime("%m-%d %H:%M"),
            "wave": str(wave),
            "kind": kind,
            "question": question,
            "context": context.strip(),
            "options": options.strip(),
            "status": "pending",
            "answer": "",
            "answered_at": "",
        })
        self._save()
        return new_id

    def pending(self) -> list[dict]:
        return [r for r in self.rows if r["status"] == "pending"]

    def answer(self, decision_id: str, answer: str) -> bool:
        for row in self.rows:
            if row["id"] == decision_id:
                row["status"] = "answered"
                row["answer"] = answer
                row["answered_at"] = datetime.now().strftime("%m-%d %H:%M")
                self._save()
                return True
        return False


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["list", "add", "answer"])
    parser.add_argument("value", nargs="?", default="")
    parser.add_argument("--file", type=Path, default=Path("决策台账.csv"))
    parser.add_argument("--kind", default="decision")
    parser.add_argument("--question", default="")
    parser.add_argument("--context", default="")
    parser.add_argument("--options", default="")
    parser.add_argument("--pending", action="store_true")
    parser.add_argument("--answer", default="已处理")
    args = parser.parse_args()
    log = DecisionLog(args.file)
    if args.action == "list":
        rows = log.pending() if args.pending else log.rows
        for row in rows:
            print(f"{row['id']} [{row['status']}] {row['question']}")
            if row["context"]:
                print(f"    {row['context'][:160]}")
        print(f"共 {len(rows)} 条")
    elif args.action == "add":
        print(log.add(args.kind, args.question or args.value, args.context, args.options))
    else:
        print("ok" if log.answer(args.value, args.answer) else "not found")


if __name__ == "__main__":
    main()
