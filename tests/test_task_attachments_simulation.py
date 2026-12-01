"""端到端**模拟**：种子作业 → 加附件 / 重复 / 拒绝 / 缺失 / 删除 → 换一个 DataManager 重读。

这不是"单元测试的重复"，而是把一次真实的用户流程按顺序走完：
`TaskModel.add()` 只改内存、`save()` 才落盘、附件文件与 JSON 的先后顺序、
以及"换一个 `DataManager`（= 重启应用）之后还能不能读回来"。

产出：末尾打印一份摘要（`pytest -q -s` 可见），供人工核对。
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json
from pathlib import Path, PurePosixPath, PureWindowsPath

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget

from src.models import semester_paths
from src.services.attachments import AttachmentError
from src.services.data_manager import DataManager
from src.ui.panels import task_detail_dialog as tdd
from src.ui.panels.task_detail_dialog import TaskDetailDialog


def _click_button(parent: QWidget, qapp, *, object_name: str = "", text: str = "") -> None:
    """通过真实按钮信号触发槽并处理 Qt 事件，不代表完整应用交互验收。"""
    parent.window().show()
    qapp.processEvents()
    buttons = [button for button in parent.findChildren(QAbstractButton)
               if (not object_name or button.objectName() == object_name)
               and (not text or button.text() == text)]
    assert len(buttons) == 1
    assert buttons[0].isVisible() and buttons[0].isEnabled()
    QTest.mouseClick(buttons[0], Qt.MouseButton.LeftButton)
    qapp.processEvents()


def _write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _tasks(tmp_path: Path) -> dict:
    return json.loads(semester_paths.resolve(tmp_path, "tasks.json").read_text(encoding="utf-8"))


def _seed_semester_layout(tmp_path: Path) -> tuple[Path, dict[Path, bytes]]:
    """当前学期位于列表中间，前后学期各留一份不可改动的作业。"""
    registry = {
        "_version": 1,
        "semesters": [
            {"id": sid, "name": sid, "start_date": start,
             "total_weeks": 16, "exam_weeks": 1, "period_count": 5}
            for sid, start in (
                ("sem_before", "2026-03-02"),
                ("sem_attachments", "2026-09-21"),
                ("sem_after", "2027-03-02"),
            )
        ],
        "current_semester": "sem_attachments",
    }
    _write(tmp_path / "semesters.json", json.dumps(registry).encode("utf-8"))
    untouched_files = {}
    for sid in ("sem_before", "sem_after"):
        content = json.dumps({
            "_version": 2,
            "tasks": [{"id": f"{sid}_sentinel", "title": sid,
                       "status": "pending", "attachments": []}],
            "archived": [],
        }).encode("utf-8")
        other_path = tmp_path / "semesters" / sid / "tasks.json"
        _write(other_path, content)
        untouched_files[other_path] = content
    # 预期路径来自测试给定的学期，不调用生产路径解析器。
    return tmp_path / "semesters" / "sem_attachments" / "tasks.json", untouched_files


def _assert_task_layout(tmp_path: Path, expected_path: Path,
                        untouched_files: dict[Path, bytes]) -> dict:
    assert expected_path.is_file()
    assert not (tmp_path / "tasks.json").exists()
    for other_path, before in untouched_files.items():
        assert other_path.read_bytes() == before
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    # 保留生产 helper 做内容读回，但独立的固定路径才是布局契约。
    assert _tasks(tmp_path) == expected
    return expected


def _assert_portable_metadata(value: object) -> None:
    """检查解析后的字段，而非会转义 Windows 反斜杠的 JSON 字符串。"""
    if isinstance(value, dict):
        for key, item in value.items():
            _assert_portable_metadata(key)
            _assert_portable_metadata(item)
    elif isinstance(value, list):
        for item in value:
            _assert_portable_metadata(item)
    elif isinstance(value, str):
        assert not PurePosixPath(value).is_absolute(), value
        windows_path = PureWindowsPath(value)
        assert not windows_path.drive and not windows_path.root, value


def test_full_attachment_lifecycle_simulation(tmp_path, qapp, monkeypatch, capsys) -> None:
    warnings: list[tuple[QWidget, str, str]] = []
    monkeypatch.setattr(tdd.QMessageBox, "warning", staticmethod(
        lambda parent, title, text: warnings.append((parent, title, text))))
    expected_path, untouched_files = _seed_semester_layout(tmp_path)
    dm = DataManager(tmp_path)
    assert dm.tasks.file_path == expected_path
    inbox = tmp_path / "inbox"

    # ① 种子：3 条作业，其中一条带备注
    ids = [
        dm.tasks.add({"title": "算法实验报告", "course_name": "算法",
                      "due_date": "2026-12-01T23:59:00"}),
        dm.tasks.add({"title": "物理习题", "course_name": "物理",
                      "due_date": "2026-12-03T23:59:00", "notes": "第 5 章 1-8 题"}),
        dm.tasks.add({"title": "英语作文", "course_name": "英语"}),
    ]
    dm.tasks.save()

    task_a = next(t for t in dm.tasks.active if t["id"] == ids[0])
    task_b = next(t for t in dm.tasks.active if t["id"] == ids[1])

    # ② 添加：只替换文件选择器，点击真实按钮验证信号连接及重复复用
    spec = _write(inbox / "实验报告要求.pdf", b"%PDF spec" * 100)
    data = _write(inbox / "数据.csv", b"a,b\n1,2\n")
    dup = _write(inbox / "数据-副本.csv", b"a,b\n1,2\n")
    selected = iter((spec, data, dup))
    monkeypatch.setattr(tdd, "ask_open_file", lambda parent: str(next(selected)))

    dialog = TaskDetailDialog(dm, task_a)
    dialog._notes.setPlainText("先写实验思路，再补数据表。")
    for count in (1, 2, 2):
        _click_button(dialog, qapp, object_name="taskAddAttachment")
        assert len(dialog._entries) == count
    duplicate_count = len(dialog._entries)

    # ③ 服务层拒绝：超限 / 目录（不声称覆盖文件选择器交互）
    rejected: list[str] = []
    dm.attachments.max_bytes = 8
    for bad in (_write(inbox / "big.bin", b"x" * 64), inbox):
        try:
            dm.attachments.add(task_a["id"], bad, dialog._entries)
        except AttachmentError as exc:
            rejected.append(exc.code)
    dm.attachments.max_bytes = 25 * 1024 * 1024

    # ④ 保存（索引落盘）→ 两个目标文件都在，来源内容不变
    _click_button(dialog, qapp, text=tdd.tr("dialog.task.btn_save"))
    stored_a = next(t for t in dm.tasks.active if t["id"] == ids[0])
    original_entries = [dict(entry) for entry in stored_a["attachments"]]
    assert len(original_entries) == 2
    for entry, source in zip(original_entries, (spec, data), strict=True):
        target = tmp_path / "attachments" / ids[0] / entry["stored_name"]
        assert target.read_bytes() == source.read_bytes()

    def indexed_a() -> list[dict]:
        persisted = _assert_task_layout(tmp_path, expected_path, untouched_files)
        return next(t for t in persisted["tasks"] if t["id"] == ids[0])["attachments"]

    assert indexed_a() == original_entries
    assert warnings == []

    # ⑤ 缺失：点击对应附件行，必须准确提示且不得调用系统打开
    missing_entry = stored_a["attachments"][1]
    (tmp_path / "attachments" / ids[0] / missing_entry["stored_name"]).unlink()
    opened: list[Path] = []
    monkeypatch.setattr(tdd, "open_path", lambda p: opened.append(p) or True)
    checker = TaskDetailDialog(dm, stored_a)
    missing_rows = [row for row in checker.findChildren(QWidget, "taskAttachmentRow")
                    if row.findChild(QLabel, "taskAttachmentName").text() == missing_entry["name"]]
    assert len(missing_rows) == 1
    assert missing_rows[0].findChild(QLabel, "taskAttachmentMeta").text().endswith(
        tdd.tr("dialog.task.missing_file"))
    _click_button(missing_rows[0], qapp, object_name="taskAttachmentOpen")
    assert opened == []
    assert warnings == [(checker, tdd.tr("dialog.task.missing_title"),
                         tdd.tr("dialog.task.msg_missing", name=missing_entry["name"]))]
    assert indexed_a() == original_entries
    missing_detected = len(warnings) == 1 and not opened
    checker.close()
    qapp.processEvents()

    # ⑥ 删除：逐步观测真实 save/discard，验证落盘先于正确目标的删除
    kept_entry = stored_a["attachments"][0]
    kept_path = tmp_path / "attachments" / ids[0] / kept_entry["stored_name"]
    events: list[str] = []
    save = dm.tasks.save
    discard = dm.attachments.discard

    def observed_save() -> bool:
        assert events == []
        assert kept_path.is_file()
        assert indexed_a() == original_entries
        assert stored_a["attachments"] == [missing_entry]
        saved = save()
        assert saved is True
        assert indexed_a() == [missing_entry]
        assert kept_path.is_file()
        events.append("index_saved")
        return saved

    def observed_discard(task_id: str, stored_name: str) -> bool:
        assert (task_id, stored_name) == (ids[0], kept_entry["stored_name"])
        assert events == ["index_saved"]
        assert indexed_a() == [missing_entry]
        assert kept_path.read_bytes() == spec.read_bytes()
        deleted = discard(task_id, stored_name)
        assert deleted is True
        assert not kept_path.exists()
        events.append("file_deleted")
        return deleted

    remover = TaskDetailDialog(dm, stored_a)
    removal_rows = [row for row in remover.findChildren(QWidget, "taskAttachmentRow")
                    if row.findChild(QLabel, "taskAttachmentName").text() == kept_entry["name"]]
    assert len(removal_rows) == 1
    with monkeypatch.context() as removal_spies:
        removal_spies.setattr(dm.tasks, "save", observed_save)
        removal_spies.setattr(dm.attachments, "discard", observed_discard)
        _click_button(removal_rows[0], qapp, object_name="taskAttachmentRemove")
        assert remover._entries == [missing_entry]
        assert stored_a["attachments"] == original_entries
        assert indexed_a() == original_entries
        assert kept_path.read_bytes() == spec.read_bytes()
        assert events == []
        _click_button(remover, qapp, text=tdd.tr("dialog.task.btn_save"))
    assert events == ["index_saved", "file_deleted"]
    assert indexed_a() == [missing_entry]
    assert not kept_path.exists()
    assert spec.read_bytes() == b"%PDF spec" * 100
    assert data.read_bytes() == dup.read_bytes() == b"a,b\n1,2\n"
    assert len(warnings) == 1

    # ⑦ 第二条作业也挂两个附件（另一个目录）
    other = _write(inbox / "习题答案.txt", b"answers")
    first_b = dm.attachments.add(task_b["id"], _write(inbox / "other.txt", b"o"))
    second = dm.attachments.add(task_b["id"], other)
    dm.tasks.update(task_b["id"], {"attachments": [first_b, second]})
    dm.tasks.save()

    # ⑧ "重启"：换一个 DataManager 从磁盘重读，不等同于完整应用重启
    reloaded = DataManager(tmp_path)
    assert reloaded.tasks.file_path == expected_path
    persisted = _assert_task_layout(tmp_path, expected_path, untouched_files)
    assert {t["id"] for t in persisted["tasks"]} == set(ids)
    tasks = {t["id"]: t for t in reloaded.tasks.active}
    assert tasks[ids[0]]["attachments"] == [missing_entry]
    assert tasks[ids[1]]["attachments"] == [first_b, second]
    summary = {
        "tasks": len(tasks),
        "task_a_attachments": len(tasks[ids[0]]["attachments"]),
        "task_a_notes": tasks[ids[0]]["notes"],
        "task_b_attachments": len(tasks[ids[1]]["attachments"]),
        "duplicate_collapsed_to": duplicate_count,
        "rejected": rejected,
        "missing_detected": missing_detected,
        "deleted_file_gone": not kept_path.exists(),
        "orphans": reloaded.attachments.orphan_report(tasks.values()),
    }
    print("\n[附件模拟摘要] " + json.dumps(summary, ensure_ascii=False, sort_keys=True))

    assert summary["tasks"] == 3
    assert summary["task_a_attachments"] == 1                  # 加 2 删 1
    assert summary["task_a_notes"] == "先写实验思路，再补数据表。"
    assert summary["task_b_attachments"] == 2
    assert summary["duplicate_collapsed_to"] == 2              # 3 次添加 → 2 条
    assert summary["rejected"] == ["too_large", "rejected"]
    assert summary["missing_detected"] is True
    assert summary["deleted_file_gone"] is True
    assert summary["orphans"] == {"task_dirs": [], "files": []}
    # 直接遍历解析后的字段，同时识别 POSIX、Windows 驱动器和 UNC 路径。
    _assert_portable_metadata(persisted)
    for task in persisted["tasks"]:
        for entry in task.get("attachments", []):
            for field in ("name", "stored_name"):
                value = entry[field]
                assert value and PurePosixPath(value).name == value
                assert PureWindowsPath(value).name == value
    assert "模拟摘要" in capsys.readouterr().out


def test_simulation_of_save_failure_keeps_files(tmp_path, qapp, monkeypatch, capsys) -> None:
    """第二幕：磁盘被外部改动（`save()` 返回 False）时，删附件不能动文件。"""
    monkeypatch.setattr(tdd.QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    expected_path, untouched_files = _seed_semester_layout(tmp_path)
    dm = DataManager(tmp_path)
    assert dm.tasks.file_path == expected_path
    task_id = dm.tasks.add({"title": "期末项目"})
    dm.tasks.save()
    task = next(t for t in dm.tasks.active if t["id"] == task_id)
    entry = dm.attachments.add(task_id, _write(tmp_path / "inbox" / "plan.md", b"# plan"))
    dm.tasks.update(task_id, {"attachments": [entry]})
    dm.tasks.save()
    path = tmp_path / "attachments" / task_id / entry["stored_name"]

    dialog = TaskDetailDialog(dm, task)
    dialog._on_remove(entry)
    monkeypatch.setattr(dm.tasks, "save", lambda: False)
    dialog._on_save()

    persisted = _assert_task_layout(tmp_path, expected_path, untouched_files)
    assert [t["id"] for t in persisted["tasks"]] == [task_id]
    assert persisted["tasks"][0]["attachments"] == [entry]

    print(f"\n[保存失败模拟] 文件保留={path.is_file()} 条目数="
          f"{len(_tasks(tmp_path)['tasks'][0]['attachments'])}")
    assert path.is_file()
    assert len(_tasks(tmp_path)["tasks"][0]["attachments"]) == 1
    assert "文件保留=True" in capsys.readouterr().out
