"""Build search index for fuzzy matching — call after adding new courses/habits.

⚠ 只索引 `courses` / `habits`：`items`（物品）从未实现过，旧版本却输出一个恒空的
`"items": {}`，让调用方以为“物品也能模糊匹配”（2026-11-25 复盘 2017）。已删除该键。
"""
import json
import sys
from pathlib import Path

# 让 `python scripts/build_index.py`（CWD = 仓库根）也能 import src
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models import semester_paths

DATA = Path(__file__).parent.parent / "data"


def build_index() -> None:
    index = {"courses": {}, "habits": {}}

    # Courses（按学期分文件：读**当前学期**那份）
    with open(semester_paths.resolve(DATA, "courses.json"), encoding="utf-8") as f:
        courses = json.load(f).get("courses", [])
    for c in courses:
        name = c["name"]
        # Generate abbreviations
        keys = {name.lower()}
        # Remove 课/程 suffix
        short = name.replace("课", "").replace("程", "")
        if short != name:
            keys.add(short.lower())
        # Split and add individual words
        for w in name.replace("(", " ").replace(")", " ").split():
            if len(w) >= 2:
                keys.add(w.lower())
        for k in keys:
            index["courses"].setdefault(k, []).append(name)

    # Habits
    with open(DATA / "habits.json", encoding="utf-8") as f:
        habits = json.load(f).get("habits", [])
    for h in habits:
        name = h["name"]
        keys = {name.lower()}
        for w in name.split():
            if len(w) >= 1:
                keys.add(w.lower())
        for k in keys:
            index["habits"].setdefault(k, []).append(name)

    # 原子写：先写 .tmp 再替换，写一半崩溃不会留下坏 JSON（R-002 的同一套思路）。
    target = DATA / "search_index.json"
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(target)
    print(f"Index built: {len(index['courses'])} course keys, {len(index['habits'])} habit keys")

if __name__ == "__main__":
    build_index()
