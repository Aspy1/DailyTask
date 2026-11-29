"""学期功能的 UI 与集成守卫：状态文案、面板周标签、对话框、AI 口径、邮件摘要口径。"""

from datetime import date, timedelta

import pytest

from src.models import semester as sem
from src.services.data_manager import DataManager
from src.ui.components.semester_text import issue_text, semester_state_text


def _status(state: str, **extra: object) -> dict:
    base = {"state": state, "week": None, "total_weeks": 20, "issues": []}
    base.update(extra)
    return base


# ── 文案映射 ────────────────────────────────────────────────

def test_state_text_matches_state(qapp) -> None:
    assert semester_state_text(_status(sem.STATE_NONE)) == "未设置学期"
    assert semester_state_text(_status(sem.STATE_INVALID)) == "学期数据异常"
    assert semester_state_text(_status(sem.STATE_NOT_STARTED)) == "学期未开始"
    assert semester_state_text(_status(sem.STATE_EXPIRED)) == "学期已结束"
    assert semester_state_text(_status(sem.STATE_ACTIVE, week=3)) == "第 3 / 20 周"


def test_every_issue_code_has_text(qapp) -> None:
    """问题码必须有对应文案，否则界面会显示裸码（`tr` 的兜底行为）。"""
    import json
    from pathlib import Path

    codes = [
        sem.ISSUE_ID_MISSING, sem.ISSUE_START_MISSING, sem.ISSUE_START_UNPARSABLE,
        sem.ISSUE_START_OUT_OF_RANGE, sem.ISSUE_TOTAL_MISSING, sem.ISSUE_TOTAL_OUT_OF_RANGE,
        sem.ISSUE_PERIOD_OUT_OF_RANGE, sem.ISSUE_CURRENT_MISSING, sem.ISSUE_NO_SEMESTER,
        sem.ISSUE_DUPLICATE_IDS, sem.ISSUE_OVERLAP, sem.ISSUE_COURSE_WEEKS,
        sem.ISSUE_COURSE_DAY, sem.ISSUE_COURSE_SLOTS,
        sem.ISSUE_EXAM_OUT_OF_RANGE,
    ]
    authoritative_codes = {value for name, value in vars(sem).items()
                           if name.startswith("ISSUE_")}
    assert set(codes) == authoritative_codes
    catalog_path = Path(__file__).resolve().parents[1] / "src/i18n/zh-CN.d/semester.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert len({issue_text(code) for code in codes}) == len(codes)
    for code in codes:
        text = issue_text(code)
        assert text != f"semester.issue.{code}", f"{code} 缺文案"
        assert text
        assert text != code
        assert text == catalog[f"semester.issue.{code}"]


# ── 课程表面板的周标签 ──────────────────────────────────────

def _set_semester(dm, semester: dict) -> None:
    """直接把某个学期设为当前（绕过 UI）—— 学期元信息在**注册表**里，不在课程模型上。"""
    dm.semesters._data["semesters"] = [semester]
    dm.semesters._data["current_semester"] = semester["id"]


def test_week_label_says_expired_instead_of_nonsense_week(qapp, tmp_path) -> None:
    """回归：过期学期不得显示"第 32 / 16 周"这种没意义的数字。"""
    dm = DataManager(tmp_path)
    _set_semester(dm, {
        "id": "old", "start_date": (date.today() - timedelta(days=32 * 7)).isoformat(),
        "total_weeks": 20, "period_count": 5})

    from src.ui.panels.course_panel import CoursePanel

    panel = CoursePanel(dm)
    panel._refresh()
    label = panel._week_label.text()
    assert "学期已结束" in label
    assert "第 20 / 20 周" in label          # 仍告诉用户在看哪一周
    assert "32" not in label


def test_week_label_active_shows_plain_week(qapp, tmp_path) -> None:
    dm = DataManager(tmp_path)
    _set_semester(dm, {
        "id": "s", "start_date": (date.today() - timedelta(days=7)).isoformat(),
        "total_weeks": 20, "period_count": 5})

    from src.ui.panels.course_panel import CoursePanel

    panel = CoursePanel(dm)
    panel._refresh()
    assert panel._week_label.text() == "第 2 / 20 周"


# ── 对话框 ──────────────────────────────────────────────────

def test_dialog_creates_semester_and_sets_current(qapp, tmp_path, monkeypatch) -> None:
    from src.models.semester import season_start_for
    from src.ui.widgets import semester_dialog

    # 新建学期现在先弹确认（复盘 409）：测试里直接答 Yes
    monkeypatch.setattr(semester_dialog.QMessageBox, "question",
                        staticmethod(lambda *a, **k: semester_dialog.QMessageBox.StandardButton.Yes))
    from src.ui.widgets.semester_dialog import SemesterDialog

    dm = DataManager(tmp_path)
    dialog = SemesterDialog(dm)
    assert dialog._switch_combo.count() == 1          # 全新目录已自动建一个默认学期
    # 默认开始日按季节预设（秋 9/21 / 春 3/2），总周数 16 + 期末周 1
    assert dialog._start_input.date().toPython() == season_start_for(date.today())
    assert dialog._weeks_input.value() == 16
    assert dialog._exam_input.value() == 1

    dialog._name_input.setText("2026 秋")
    dialog._periods_input.setValue(6)
    dialog._on_create()

    assert dm.semesters.current_semester
    created = dm.semesters.get_semester(dm.semesters.current_semester)
    assert created["name"] == "2026 秋"
    assert created["total_weeks"] == 16
    assert created["exam_weeks"] == 1
    assert created["period_count"] == 6
    assert dialog._switch_combo.count() == 2          # 默认学期 + 新建的
    # 新学期的数据文件已就位（切学期 = 换一份数据）
    assert dm.courses.file_path.parent.name == dm.semesters.current_semester


def test_dialog_switch_semester(qapp, tmp_path) -> None:
    from src.ui.widgets.semester_dialog import SemesterDialog

    dm = DataManager(tmp_path)
    default_id = dm.semesters.current_semester
    first = dm.create_semester("旧", date(2020, 2, 24))
    second = dm.create_semester("新", date.today())

    dialog = SemesterDialog(dm)
    dialog._switch_combo.setCurrentIndex(
        [dialog._switch_combo.itemData(i) for i in range(dialog._switch_combo.count())]
        .index(first))
    dialog._on_switch()
    assert dm.semesters.current_semester == first
    assert dm.courses.file_path.parent.name == first
    assert second not in (default_id, first)


def test_state_text_covers_exam_week(qapp) -> None:
    assert semester_state_text(_status(sem.STATE_EXAM)) == "期末周"


def test_dialog_issue_line_names_courses_out_of_week_range(qapp, tmp_path) -> None:
    """数据检查里"周次超范围"必须点出**哪门课**（否则用户找不到是哪门）。"""
    from src.ui.widgets.semester_dialog import SemesterDialog

    dm = DataManager(tmp_path)
    dm.courses.add_course({"name": "高数", "day_of_week": 1,
                           "weeks": {"start": 1, "end": 99},
                           "time_slots": [{"start": 1, "end": 2}]})
    dialog = SemesterDialog(dm)
    text = dialog._issues_label.text()
    assert "高数" in text
    assert "周次范围超出学期" in text


# ── 口径一致：AI 提示词与邮件摘要 ───────────────────────────

def test_ai_current_week_respects_current_semester(tmp_path) -> None:
    """回归：旧实现取 `semesters` 里**第一个**学期，多个学期时算错。"""
    from src.services.ai_service import AIService
    from src.services.settings_manager import SettingsManager

    dm = DataManager(tmp_path)
    dm.semesters._data["semesters"] = [
        {"id": "old", "start_date": "2020-02-24", "total_weeks": 20, "period_count": 5},
        {"id": "new", "start_date": (date.today() - timedelta(days=7)).isoformat(),
         "total_weeks": 20, "period_count": 5},
    ]
    dm.semesters._data["current_semester"] = "new"

    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    service = AIService(settings, dm)
    assert service._get_current_week() == 2
    assert service._get_week_parity() == "双周"


def test_digest_week_number_matches_model(tmp_path) -> None:
    """邮件摘要与桌面端**同一份实现**（此前是第三套算法）。"""
    from scripts.send_digest import _week_number_for

    start = date.today() - timedelta(days=7)
    data = {
        "current_semester": "s",
        "semesters": [{"id": "s", "start_date": start.isoformat(),
                       "total_weeks": 20, "period_count": 5}],
    }
    assert _week_number_for(data, date.today()) == 2

    expired = {
        "current_semester": "s",
        "semesters": [{"id": "s", "start_date": "2020-02-24",
                       "total_weeks": 20, "period_count": 5}],
    }
    assert _week_number_for(expired, date.today()) is None

    broken = {"current_semester": "s",
              "semesters": [{"id": "s", "start_date": "xx", "total_weeks": 20}]}
    assert _week_number_for(broken, date.today()) is None


def test_dialog_create_preserves_custom_start_date(qapp, sandbox, monkeypatch) -> None:
    from unittest.mock import Mock

    from PySide6.QtCore import QDate

    from src.models.semester_registry import SemesterRegistry
    from src.ui.widgets import semester_dialog

    dm = DataManager(sandbox)
    dialog = semester_dialog.SemesterDialog(dm)
    initial_count = len(dm.semesters.semesters)
    custom_start = date(2026, 5, 13)
    question = Mock(return_value=semester_dialog.QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(semester_dialog.QMessageBox, "question", question)
    dialog._name_input.setText("Custom start")
    dialog._start_input.setDate(QDate(custom_start.year, custom_start.month, custom_start.day))

    dialog._on_create()

    question.assert_called_once()
    assert len(dm.semesters.semesters) == initial_count + 1
    assert dm.semesters.current["name"] == "Custom start"
    assert dm.semesters.current["start_date"] == custom_start.isoformat()
    saved = SemesterRegistry(dm.semesters.file_path)
    assert saved.current_semester == dm.semesters.current_semester
    assert saved.current["start_date"] == custom_start.isoformat()


def test_dialog_create_declined_has_no_side_effects(qapp, sandbox, monkeypatch) -> None:
    from copy import deepcopy
    from unittest.mock import Mock

    from src.ui.widgets import semester_dialog

    dm = DataManager(sandbox)
    dialog = semester_dialog.SemesterDialog(dm)
    dialog._name_input.setText("Declined semester")
    original_registry = deepcopy(dm.semesters.data)
    original_models = (dm.courses, dm.tasks, dm.exams)
    original_files = {path.relative_to(sandbox): path.read_bytes()
                      for path in sandbox.rglob("*") if path.is_file()}
    create = Mock(wraps=dm.create_semester)
    question = Mock(return_value=semester_dialog.QMessageBox.StandardButton.No)
    monkeypatch.setattr(dm, "create_semester", create)
    monkeypatch.setattr(semester_dialog.QMessageBox, "question", question)

    dialog._on_create()

    question.assert_called_once()
    create.assert_not_called()
    assert dm.semesters.data == original_registry
    assert all(current is original for current, original in
               zip((dm.courses, dm.tasks, dm.exams), original_models, strict=True))
    assert {path.relative_to(sandbox): path.read_bytes()
            for path in sandbox.rglob("*") if path.is_file()} == original_files


def test_dialog_switch_restores_courses_tasks_and_exams(qapp, sandbox) -> None:
    from src.ui.widgets.semester_dialog import SemesterDialog

    dm = DataManager(sandbox)
    semester_ids = []
    for label, start in (("First", date(2026, 3, 2)), ("Second", date(2026, 9, 7))):
        semester_ids.append(dm.create_semester(label, start))
        dm.courses.add_course({
            "name": f"{label} course", "day_of_week": 1,
            "weeks": {"start": 1, "end": 8}, "time_slots": [{"start": 1, "end": 2}],
        })
        dm.tasks.add({"title": f"{label} task", "course_name": f"{label} course"})
        dm.exams.add_exam({"course_name": f"{label} course", "exam_date": "2026-12-01"})
        for model in (dm.courses, dm.tasks, dm.exams):
            model.save()
    first, second = semester_ids
    assert dm.semesters.current_semester == second
    assert [course["name"] for course in dm.courses.courses] == ["Second course"]
    assert [task["title"] for task in dm.tasks.tasks] == ["Second task"]
    assert [exam["course_name"] for exam in dm.exams.exams] == ["Second course"]

    dialog = SemesterDialog(dm)
    for semester_id, label in ((first, "First"), (second, "Second")):
        dialog._switch_combo.setCurrentIndex(
            [dialog._switch_combo.itemData(i) for i in range(dialog._switch_combo.count())]
            .index(semester_id))
        dialog._on_switch()

        assert dm.semesters.current_semester == semester_id
        for model in (dm.courses, dm.tasks, dm.exams):
            assert model.file_path.parent.name == semester_id
            assert model.file_path.is_relative_to(sandbox)
        assert [(course["name"], course["weeks"]) for course in dm.courses.courses] == [
            (f"{label} course", {"start": 1, "end": 8})]
        assert [(task["title"], task["course_name"], task["status"])
                for task in dm.tasks.tasks] == [(f"{label} task", f"{label} course", "pending")]
        assert [(exam["course_name"], exam["exam_date"]) for exam in dm.exams.exams] == [
            (f"{label} course", "2026-12-01")]


def test_dialog_week_issue_identifies_only_out_of_range_courses(qapp, sandbox) -> None:
    from src.ui.widgets.semester_dialog import SemesterDialog

    dm = DataManager(sandbox)
    dm.create_semester("Issue check", date(2026, 9, 7), total_weeks=8)
    for name, first_week, last_week in (
        ("Valid course", 1, 8), ("Ends beyond term", 1, 9), ("Starts beyond term", 9, 10),
    ):
        dm.courses.add_course({
            "name": name, "day_of_week": 1,
            "weeks": {"start": first_week, "end": last_week},
            "time_slots": [{"start": 1, "end": 2}],
        })
    dialog = SemesterDialog(dm)
    text = dialog._issues_label.text()
    reason = issue_text(sem.ISSUE_COURSE_WEEKS)
    week_lines = [line for line in text.splitlines() if reason in line]
    assert len(week_lines) == 1
    bad_names = ("Ends beyond term", "Starts beyond term")
    assert all(name in week_lines[0] for name in bad_names)
    assert "Valid course" not in text
    assert all(name not in line for name in bad_names
               for line in text.splitlines() if reason not in line)
    assert dialog._issue_detail(sem.ISSUE_COURSE_DAY, dm.courses.semester_status()) == ""


@pytest.mark.parametrize(("day_offset", "expected_week", "expected_state"), [
    (-1, None, sem.STATE_NOT_STARTED),
    (0, 1, sem.STATE_ACTIVE),
    (7, 2, sem.STATE_ACTIVE),
    (16 * 7 - 1, 16, sem.STATE_ACTIVE),
    (16 * 7, None, sem.STATE_EXAM),
    (17 * 7 - 1, None, sem.STATE_EXAM),
    (17 * 7, None, sem.STATE_EXPIRED),
])
def test_digest_and_registry_agree_for_selected_semester(
    sandbox, day_offset: int, expected_week: int | None, expected_state: str,
) -> None:
    from scripts import send_digest
    from src.models.semester_registry import SemesterRegistry

    start = date(2026, 3, 2)
    target = start + timedelta(days=day_offset)
    registry = SemesterRegistry(sandbox / "semesters.json")
    registry._data.update({
        "current_semester": "selected",
        "semesters": [
            {"id": "old", "start_date": "2020-02-24", "total_weeks": 20,
             "exam_weeks": 1, "period_count": 5},
            {"id": "selected", "start_date": start.isoformat(), "total_weeks": 16,
             "exam_weeks": 1, "period_count": 5},
        ],
    })
    assert registry.semesters[0]["id"] != registry.current_semester
    assert registry.status(today=target)["state"] == expected_state
    assert registry.week_number_for(target) == expected_week
    assert send_digest._week_number_for(registry.data, target) == expected_week
    assert send_digest._week_number_for(registry.data, target) == registry.week_number_for(target)
    assert send_digest.week_number_for is sem.week_number_for
