"""semester_text 的未知状态与脏周次回退。"""

from src.models.semester import STATE_ACTIVE
from src.ui.components import semester_text


def test_unknown_state_falls_back_to_invalid() -> None:
    assert semester_text.semester_state_text({"state": "bogus"}) == "学期数据异常"


def test_active_with_dirty_week_shows_question_mark() -> None:
    text = semester_text.semester_state_text(
        {"state": STATE_ACTIVE, "week": 0, "total_weeks": 18})
    assert "?" in text
