# ruff: noqa: B007
"""从 12 个 wB 组的复核/修补记录里生成下一轮修复任务（每任务 ≤8 条）。"""
import csv
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(r"D:\ClaudeCoding\星驰docker\workspace\日程规划\复盘记录\四家合并\修补\workers")
OUT = Path(r"D:\ClaudeCoding\星驰docker\workspace\日程规划\复盘记录\调度")
JOBS = OUT / "jobs"
FIELDS = ["id", "file", "method", "line_now", "agents", "claim", "severity",
          "status", "evidence", "proposed_fix", "test_hint", "decision"]
EXCLUDE = {"src/services/ai_undo.py", "scripts/check_ui_tokens.py"}

PROMPT = """# 修复任务 {jid}

## 本任务条目

`输入/清单.csv`，共 {n} 条；只改 `输入/文件清单.txt` 里的文件。

## 要求

逐条处理：

1. 读当前代码，确认问题仍在；已修就标 `fixed`，不要重复改；
2. 需要修：先写测试（新建 `tests/test_stage_b_<主题>.py`，或在现有测试文件追加函数），再最小 diff；
3. `python3 -m py_compile <改动文件>`；
4. 每条追加一行到 `结果.csv`：`id,status,files_changed,test,note`，
   `status` 只能是 `fixed` / `skip` / `blocked`；
5. 全部处理完，把 `接力/交接.md` 首行改成「状态: 完成」，最后一行输出 `DONE`。

## 项目门禁（必须遵守）

- **最小 diff**：一条修复只动必要的几行，不顺手重构、不批量加 `isinstance`。
- 如果修复需要给一个函数增加很多分支（可能把圈复杂度推到 C 级），**不要改**，
  在 `结果.csv` 里标 `blocked` 并写原因。
- 不要新增日志语句（`logger.*`），除非它与其它语句在同一个块里。
- `__init__` 不能再变长；需要校验就抽小函数，但**不要**为了抽函数再造一个 C 级函数。
- 新增测试**必须有断言**（`assert` 或 `pytest.raises` 都算）；不要写只调用不检查的测试。
- 容器里没有 ruff/radon/pytest，无法自检；拿不准就标 `blocked`，不要硬改。

## 边界

- 不改公共接口签名、数据 schema、已有测试断言；
- 数据写入/并发文件（`src/models/base.py`、`scripts/actions*.py`、
  `src/services/data_manager.py`、`src/services/git_sync.py`）只写方案，不改；
- 不碰清单外的文件；不 commit、不 push、不联网、不读 `data/`；
- 容器里没有 pytest/PySide6，**不能运行项目测试**；测试标「待宿主机验证」，
  不得声称 PASS。

## 上限

本任务最多 {n} 条；修不完的标 `blocked` 并写原因，不要硬改。
"""


def handled(text: str, item_id: str) -> bool:
    lines = [line for line in text.splitlines() if item_id in line]
    if not lines:
        return False
    blob = "\n".join(lines)
    return "已修" in blob or "放弃" in blob or "不改" in blob


rows = []
for i in range(1, 13):
    d = BASE / f"wB{i:02d}"
    try:
        review = {r["id"]: r for r in csv.DictReader(
            (d / "复核.csv").open(encoding="utf-8-sig"))}
        queue = list(csv.DictReader(
            (d / "输入" / "修复队列.csv").open(encoding="utf-8-sig")))
        log = (d / "修补记录.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        continue
    for r in queue:
        if r["file"] in EXCLUDE:
            continue
        if review.get(r["id"], {}).get("verdict") != "确认":
            continue
        if handled(log, r["id"]):
            continue
        rows.append(r)

by_file: dict[str, list[dict]] = {}
for r in rows:
    by_file.setdefault(r["file"], []).append(r)

for items in by_file.values():
    items.sort(key=lambda r: (r["severity"] != "P0", r["id"]))

# 装任务：文件不拆（>8 才拆），小文件贪心合并到 ≤8 条
units: list[list[dict]] = []
for f, items in sorted(by_file.items(), key=lambda kv: -len(kv[1])):
    if len(items) > 8:
        for k in range(0, len(items), 6):
            units.append(items[k:k + 6])
        continue
    for unit in units:
        if len(unit) + len(items) <= 6:
            unit.extend(items)
            break
    else:
        units.append(list(items))

units.sort(key=lambda u: (-sum(1 for r in u if r["severity"] == "P0"), -len(u)))

jobs = []
JOBS.mkdir(parents=True, exist_ok=True)
for n, unit in enumerate(units, 1):
    jid = f"fix-{n:03d}"
    d = JOBS / jid
    (d / "输入").mkdir(parents=True, exist_ok=True)
    (d / "接力").mkdir(parents=True, exist_ok=True)
    with (d / "输入" / "清单.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in unit:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    files = sorted({r["file"] for r in unit})
    (d / "输入" / "文件清单.txt").write_bytes(("\n".join(files) + "\n").encode("utf-8"))
    with (d / "结果.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        fh.write("id,status,files_changed,test,note\n")
    (d / "本次提示词.md").write_text(PROMPT.format(jid=jid, n=len(unit)), encoding="utf-8")
    (d / "接力" / "交接.md").write_text(
        "# 交接文档\n\n状态: 进行中\n\n## 当前进度\n（还没开始）\n\n"
        "## 下一步\n读 `输入/清单.csv`，逐条确认并修复。\n\n## 未决问题\n（无）\n",
        encoding="utf-8")
    jobs.append({
        "id": jid,
        "dir": f"复盘记录/调度/jobs/{jid}",
        "files": files,
        "priority": sum(1 for r in unit if r["severity"] == "P0"),
    })

(OUT / "jobs.json").write_text(
    json.dumps({"jobs": jobs}, ensure_ascii=False, indent=1), encoding="utf-8")
print("剩余条目", len(rows), "文件", len(by_file), "任务", len(jobs))
for job in jobs[:5]:
    print(" ", job["id"], len(job["files"]), "文件", job["priority"], "P0")
