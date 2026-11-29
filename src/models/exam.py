"""Exam model — stores exam dates and related info."""

import logging
from datetime import date, datetime
from pathlib import Path

from src.models.base import BaseJsonModel, next_id

DEFAULT_EXAMS = {
    "_version": 1,
    "exams": [],
}

# 考试的可写字段（**唯一清单**）—— `add_exam` / `update_exam` 都读它，不许各写一份 ✗。
# 为什么：`inventory.py` 就是吃了这个亏（2026-10-19：两份白名单漂移 → 会员弹窗存不上 ✗）。
EXAM_FIELDS = ("course_name", "exam_date", "scope", "location", "notes", "tags")


logger = logging.getLogger(__name__)


def _parse_exam_datetime(value: object) -> datetime | None:
    """Parse ISO dates/timestamps; compare aware values in local time."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone().replace(tzinfo=None)
        return parsed
    except (ValueError, OverflowError):
        return None


def _copy_exam_tags(value: object) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(tag, str) for tag in value):
        raise ValueError("tags must be a list of strings")
    return list(value)


def _validate_exam_text(field: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    if field == "exam_date" and value and _parse_exam_datetime(value) is None:
        raise ValueError("exam_date must be an ISO date or datetime")
    return value


def _validated_exam_fields(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("exam data must be a dictionary")
    fields = {}
    for field in EXAM_FIELDS:
        if field not in data:
            continue
        value = data[field]
        fields[field] = (_copy_exam_tags(value) if field == "tags"
                         else _validate_exam_text(field, value))
    return fields


class ExamModel(BaseJsonModel):
    def __init__(self, file_path: Path) -> None:
        super().__init__(file_path, DEFAULT_EXAMS)

    @property
    def exams(self) -> list[dict]:
        return self._data.get("exams", [])

    def add_exam(self, data: dict) -> str:
        fields = _validated_exam_fields(data)
        exams = self._data.setdefault("exams", [])
        # 统一走 `next_id()`（最大后缀 +1）：删过考试后不能复用旧 id，
        # 否则提醒去重集合 / 备份回执会指向另一场考试（同 R-008）。
        eid = next_id("e", (e.get("id", "") for e in exams if isinstance(e, dict)))
        exam = {"id": eid}
        for k in EXAM_FIELDS:
            exam[k] = fields.get(k, [] if k == "tags" else "")
        exam["created_at"] = datetime.now().isoformat()
        exam["updated_at"] = datetime.now().isoformat()
        exams.append(exam)
        return eid

    def update_exam(self, eid: str, data: dict) -> bool:
        for e in self.exams:
            if isinstance(e, dict) and e.get("id") == eid:
                e.update(_validated_exam_fields(data))
                e["updated_at"] = datetime.now().isoformat()
                return True
        return False

    def delete_exam(self, eid: str) -> bool:
        exams = self._data.get("exams", [])
        for i, e in enumerate(exams):
            if isinstance(e, dict) and e.get("id") == eid:
                exams.pop(i)
                return True
        return False

    def get_upcoming(self, limit: int = 10) -> list[dict]:
        """Include all of today, ordered by parsed local date and time."""
        today = date.today()
        upcoming = []
        for exam in self.exams:
            if not isinstance(exam, dict):
                continue
            exam_date = _parse_exam_datetime(exam.get("exam_date"))
            if exam_date is not None and exam_date.date() >= today:
                upcoming.append((exam_date, exam))
        upcoming.sort(key=lambda item: item[0])
        return [exam for _, exam in upcoming[:limit]]
