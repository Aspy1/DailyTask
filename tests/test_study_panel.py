# ruff: noqa: PLR0913
"""考研备考面板的离屏冒烟：构造 / 统计 / 复习按钮。"""

from datetime import date, timedelta

import pytest

from src.models import study as study_model
from src.services.data_manager import DataManager
from src.ui.panels import study_panel
from src.ui.panels.study_panel import StudyPanel


class _FixedDate(date):
    @classmethod
    def today(cls) -> "_FixedDate":
        return cls(2026, 12, 1)


def _panel(sandbox, qapp, monkeypatch) -> tuple[StudyPanel, DataManager, str]:
    # 种子、模型统计和面板复习按钮共用同一天，不受真实午夜影响。
    monkeypatch.setattr(study_model, "date", _FixedDate)
    monkeypatch.setattr(study_panel, "date", _FixedDate)
    today = _FixedDate.today()
    dm = DataManager(sandbox)
    dm.study.set_target("2027-12-25")
    assert dm.study.set_daily_goal(200) == 200
    dm.study.add_session("math", 100, day=today)
    dm.study.add_session("cs408", 80, day=today)
    mid = dm.study.add_mistake("math", "极限", day=today - timedelta(days=3))
    mock_id = dm.study.add_mock("math", 110, day=today)
    assert dm.study.save() is True, "学习种子保存失败"
    dm.study.reload()
    assert dm.study.target_date == "2027-12-25"
    assert dm.study.minutes_on() == 180
    assert [m["id"] for m in dm.study.due_reviews()] == [mid]
    mock = dm.study.latest_mock()
    assert mock is not None and mock["id"] == mock_id and mock["score"] == 110
    return StudyPanel(dm), dm, mid


def test_panel_builds_and_shows_summary(sandbox, qapp, monkeypatch) -> None:
    panel, _dm, _mid = _panel(sandbox, qapp, monkeypatch)
    assert panel._stat_labels["today"].text() == "180 分钟"
    assert panel._stat_labels["week"].text() == "180 分钟"
    assert panel._stat_labels["due"].text() == "1 条"
    assert panel._stat_labels["mock"].text() == "110/150"
    assert panel._countdown.text() == "距 2027-12-25 还有 389 天"


def _review_button(panel: StudyPanel, mid: str) -> study_panel.RoundedButton:
    card, _signature = panel._due_cards[mid]
    buttons = [
        button for button in card.findChildren(study_panel.RoundedButton)
        if button.text() == study_panel.tr("study.btn_review")
    ]
    assert len(buttons) == 1, "目标错题应只有一个复习按钮"
    assert buttons[0].isEnabled()
    return buttons[0]


@pytest.mark.parametrize(
    ("stage", "interval_days", "next_interval"),
    [(0, 1, 2), (1, 2, 4), (2, 4, 7), (3, 7, 15), (4, 15, 30), (5, 30, None)],
)
def test_panel_review_button_advances_mistake(
    sandbox, qapp, monkeypatch, stage, interval_days, next_interval,
) -> None:
    panel, dm, mid = _panel(sandbox, qapp, monkeypatch)
    today = _FixedDate.today()
    mistake = next(m for m in dm.study.mistakes if m["id"] == mid)
    # 独立种下各阶梯边界；次数故意不等于 stage，防止把次数误写成阶段。
    mistake.update(
        stage=stage, interval_days=interval_days, reviewed_count=stage + 3,
        next_review=(today - timedelta(days=1)).isoformat(),
    )
    other_id = dm.study.add_mistake(
        "cs408", "仍需复习", day=today - timedelta(days=4),
    )
    future_id = dm.study.add_mistake("english", "尚未到期", day=today)
    mastered_id = dm.study.add_mistake(
        "math", "已经掌握", day=today - timedelta(days=4),
    )
    assert dm.study.master_mistake(mastered_id) is True
    assert dm.study.save() is True, "复习边界种子保存失败"
    before = [dict(m) for m in dm.study.mistakes]
    panel._refresh()
    # 目标不是第一张卡，可发现所有按钮误绑到同一错题的回归。
    assert list(panel._due_cards) == [other_id, mid]
    assert panel._due_layout.count() == 2
    assert panel._stat_labels["due"].text() == "2 条"

    next_day = None if next_interval is None else today + timedelta(days=next_interval)
    updates = {
        "stage": stage + 1,
        "reviewed_count": stage + 4,
        "interval_days": interval_days if next_interval is None else next_interval,
        "next_review": None if next_day is None else next_day.isoformat(),
        "mastered": next_interval is None,
    }
    expected = [dict(m, **updates) if m["id"] == mid else m for m in before]
    notifications = []
    warnings = []

    def record_change(domain: str) -> None:
        # 在广播当刻由全新模型读盘，既验保存也验“先保存、后广播”的顺序。
        stored = study_model.StudyModel(sandbox / "study.json")
        notifications.append((domain, [dict(m) for m in stored.mistakes]))

    dm.data_changed.connect(record_change)
    monkeypatch.setattr(study_panel.QMessageBox, "warning", lambda *args: warnings.append(args))
    _review_button(panel, mid).click()

    assert warnings == []
    assert notifications == [("study", expected)]
    assert dm.study.mistakes == expected
    reloaded = study_model.StudyModel(sandbox / "study.json")
    assert reloaded.mistakes is not dm.study.mistakes
    # 完整比对同时保证其他到期、未到期、已掌握错题未被按钮误改。
    assert reloaded.mistakes == expected
    assert {m["id"] for m in reloaded.mistakes} == {mid, other_id, future_id, mastered_id}
    assert [m["id"] for m in reloaded.due_reviews()] == [other_id]
    assert list(panel._due_cards) == [other_id]
    assert panel._due_layout.count() == 1
    assert panel._due_layout.itemAt(0).widget() is panel._due_cards[other_id][0]
    assert panel._stat_labels["due"].text() == "1 条"
    if next_day is None:
        assert mid not in {
            m["id"] for m in reloaded.due_reviews(today + timedelta(days=365))
        }
    else:
        assert mid not in {
            m["id"] for m in reloaded.due_reviews(next_day - timedelta(days=1))
        }
        assert [m["id"] for m in reloaded.due_reviews(next_day)] == [other_id, future_id, mid]


def test_panel_review_button_rejects_failed_save(sandbox, qapp, monkeypatch) -> None:
    panel, dm, mid = _panel(sandbox, qapp, monkeypatch)
    before = [dict(m) for m in dm.study.mistakes]
    card = panel._due_cards[mid][0]
    notifications = []
    warnings = []
    dm.data_changed.connect(notifications.append)
    monkeypatch.setattr(dm.study, "save", lambda: False)
    monkeypatch.setattr(study_panel.QMessageBox, "warning", lambda *args: warnings.append(args))

    _review_button(panel, mid).click()

    assert len(warnings) == 1
    assert warnings[0][1:] == (
        study_panel.tr("study.dialog.error_title"),
        study_panel.tr("study.msg_save_conflict"),
    )
    assert notifications == []
    reloaded = study_model.StudyModel(sandbox / "study.json")
    assert reloaded.mistakes == before
    assert [m["id"] for m in reloaded.due_reviews()] == [mid]
    assert list(panel._due_cards) == [mid]
    assert panel._due_cards[mid][0] is card
    assert panel._due_layout.count() == 1
    assert panel._stat_labels["due"].text() == "1 条"


def test_panel_refresh_theme_does_not_crash(sandbox, qapp, monkeypatch) -> None:
    panel, _dm, _mid = _panel(sandbox, qapp, monkeypatch)
    panel.refresh_theme()
    assert panel._stat_labels["today"].text()


def test_panel_setup_rejects_failed_save(sandbox, qapp, monkeypatch) -> None:
    monkeypatch.setattr(study_model.StudyModel, "save", lambda self: False)
    with pytest.raises(AssertionError, match="学习种子保存失败"):
        _panel(sandbox, qapp, monkeypatch)
