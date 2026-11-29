# ruff: noqa: ANN003, ANN201, ANN202
"""日期/时间解析回归测试（scripts/actions.py）。

覆盖两个真实缺陷：

1. **具体时间被静默丢弃**：`cmd_add_task` 先调 `parse_date`（只保留年月日），
   再调 `normalize_time` 兜底 → `--due 2026-10-20T14:30` / `下午3点` 全变成 `T23:00:00`，
   连带 DDL 倒计时、"6 小时内邮件"、日程 DDL 线全部错位。
2. **"下周X" 普遍晚一周**：`_parse_relative_date` 里多余的 `days_ahead += 7`。

另外守住：只给日期补 23:00、非法日期必须报错而不是写坏数据。
"""

from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from helpers import read_json, run

import scripts.actions as actions
import scripts.actions_core as actions_core


def _due(sandbox, arg: str) -> str:
    out = run(f'python scripts/actions.py add_task --title "T" --due {arg}')
    assert out.startswith("OK"), out
    return read_json(sandbox, "tasks.json")["tasks"][-1]["due_date"]


def _sandbox_snapshot(sandbox) -> dict:
    """记录路径及原始字节，同时发现新增目录、备份和临时文件。"""
    return {
        path.relative_to(sandbox).as_posix(): path.read_bytes() if path.is_file() else None
        for path in sandbox.rglob("*")
    }


def _seed_task_snapshot(sandbox) -> dict:
    title = 'existing "quoted" task'
    notes = "first line\nsecond --due literal"
    out = actions.run_argv_in_process([
        "add_task", "--title", title, "--due", "2026-10-20T14:30",
        "--notes", notes, "--tags", "seed,keep",
    ])
    assert out.startswith("OK"), out
    task = read_json(sandbox, "tasks.json")["tasks"][-1]
    assert task["title"] == title
    assert task["notes"] == notes
    assert task["tags"] == ["seed", "keep"]
    assert task["due_date"] == "2026-10-20T14:30:00"
    return _sandbox_snapshot(sandbox)


# ── 时间保留 ────────────────────────────────────────────────

@pytest.mark.parametrize(("arg", "expected"), [
    ("2026-10-20T14:30", "2026-10-20T14:30:00"),
    ("2026-10-20T14:30:00", "2026-10-20T14:30:00"),
    ("2026-10-20T09:05", "2026-10-20T09:05:00"),
    ('"2026-10-20 14:30"', "2026-10-20T14:30:00"),
])
def test_iso_time_is_preserved(sandbox, arg, expected) -> None:
    assert _due(sandbox, arg) == expected


@pytest.mark.parametrize(("arg", "expected"), [
    ("2026-10-20T下午3点", "2026-10-20T15:00:00"),
    ("2026-10-20T晚上8点半", "2026-10-20T20:30:00"),
    ("2026-10-20T晚上8点30", "2026-10-20T20:30:00"),
    ("2026-10-20T下午2点15分", "2026-10-20T14:15:00"),
    ("2026-10-20T中午12点", "2026-10-20T12:00:00"),
    ("2026-10-20T上午9点", "2026-10-20T09:00:00"),
])
def test_chinese_time_is_preserved(sandbox, arg, expected) -> None:
    assert _due(sandbox, arg) == expected


def test_date_only_defaults_to_end_of_day(sandbox) -> None:
    assert _due(sandbox, "2026-10-20") == "2026-10-20T23:00:00"


def test_month_day_forms_normalize_to_iso(sandbox) -> None:
    """回归：`10-25` 以前会被原样写成 `10-25T23:00:00`（非法日期）。"""
    due = _due(sandbox, "10-25")
    d = date.fromisoformat(due[:10])          # 必须能解析
    assert (d.month, d.day) == (10, 25)
    assert d >= date.today()                  # 月日形式自动补年份，取未来的一次
    assert _due(sandbox, "10.25")[:10] == due[:10]


def test_relative_dates(sandbox) -> None:
    tomorrow = date.today() + timedelta(days=1)
    assert _due(sandbox, "明天") == f"{tomorrow.isoformat()}T23:00:00"
    assert _due(sandbox, "今天") == f"{date.today().isoformat()}T23:00:00"
    n3 = date.today() + timedelta(days=3)
    assert _due(sandbox, "3天后") == f"{n3.isoformat()}T23:00:00"


# ── "下周X" ────────────────────────────────────────────────

@pytest.mark.parametrize("wd", range(7))
def test_next_week_lands_in_next_calendar_week(sandbox, wd) -> None:
    """回归：以前周一到周五的结果普遍晚一周（下周五会算成 14 天后）。"""
    name = "一二三四五六日"[wd]
    today = date.today()
    next_monday = today + timedelta(days=7 - today.weekday())
    expected = next_monday + timedelta(days=wd)
    assert _due(sandbox, f"下周{name}") == f"{expected.isoformat()}T23:00:00"


def test_this_week_weekday_is_within_seven_days(sandbox) -> None:
    """`周五`/`这周五` 指本周尚未到来的那天（已过则顺延一周内）。"""
    today = date.today()
    for wd in range(7):
        name = "一二三四五六日"[wd]
        d = date.fromisoformat(_due(sandbox, f"周{name}")[:10])
        assert 1 <= (d - today).days <= 7, (name, d)
        assert d.weekday() == wd, (name, d)


@pytest.mark.parametrize(("reference", "expected_dates"), [
    ("2026-12-28", ("2027-01-04", "2026-12-29", "2026-12-30", "2026-12-31",
                    "2027-01-01", "2027-01-02", "2027-01-03")),
    ("2026-12-30", ("2027-01-04", "2027-01-05", "2027-01-06", "2026-12-31",
                    "2027-01-01", "2027-01-02", "2027-01-03")),
    ("2027-01-03", ("2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07",
                    "2027-01-08", "2027-01-09", "2027-01-10")),
])
@pytest.mark.parametrize("prefix", ["周", "这周", "本周"])
def test_this_week_weekday_has_exact_date(
        sandbox, monkeypatch, reference, expected_dates, prefix) -> None:
    """固定周一/周三/周日，逐项守住同日顺延、已过星期和跨年。"""
    fixed_today = date.fromisoformat(reference)

    class FixedDate(date):
        @classmethod
        def today(cls) -> date:
            return fixed_today

    monkeypatch.setattr(actions_core, "date", FixedDate)
    for wd, (name, expected) in enumerate(zip("一二三四五六日", expected_dates, strict=True)):
        due = _due(sandbox, f"{prefix}{name}")
        assert due == f"{expected}T23:00:00"
        assert date.fromisoformat(due[:10]).weekday() == wd


# ── 非法输入必须报错，不得写坏数据 ──────────────────────────

@pytest.mark.parametrize("bad", ["瞎写的日期", "下下周", "2026/10/20", "13月45日"])
def test_unparsable_date_is_rejected(sandbox, bad) -> None:
    before = _sandbox_snapshot(sandbox)
    assert before == {}
    out = run(f'python scripts/actions.py add_task --title "T" --due "{bad}"')
    assert out.startswith("ERROR"), out
    assert out == f"ERROR --due 无法识别：{bad!r}（用 YYYY-MM-DD 或 YYYY-MM-DDThh:mm）"
    assert _sandbox_snapshot(sandbox) == before
    assert not list(sandbox.rglob("tasks.json"))
    assert read_json(sandbox, "tasks.json") == {}


@pytest.mark.parametrize("bad", [
    "瞎写的日期", "下下周", "2026/10/20", "13月45日",
    "2026-02-30", "2026-13-01", 'not a date "quoted"',
])
def test_unparsable_due_argv_preserves_existing_files(sandbox, bad) -> None:
    before = _seed_task_snapshot(sandbox)
    out = actions.run_argv_in_process([
        "add_task", "--title", 'rejected "quoted" task', "--due", bad,
    ])
    assert out == f"ERROR --due 无法识别：{bad!r}（用 YYYY-MM-DD 或 YYYY-MM-DDThh:mm）"
    assert _sandbox_snapshot(sandbox) == before


def test_missing_due_is_rejected(sandbox) -> None:
    before = _sandbox_snapshot(sandbox)
    assert before == {}
    out = run('python scripts/actions.py add_task --title "T"')
    assert out.startswith("ERROR"), out
    assert out == "ERROR 缺少必填参数 --due"
    assert _sandbox_snapshot(sandbox) == before
    assert not list(sandbox.rglob("tasks.json"))
    assert read_json(sandbox, "tasks.json") == {}


@pytest.mark.parametrize("due_args", [[], ["--due", ""], ["--due", " \t "]])
def test_missing_due_argv_preserves_existing_files(sandbox, due_args) -> None:
    before = _seed_task_snapshot(sandbox)
    out = actions.run_argv_in_process([
        "add_task", "--title", 'rejected "quoted" task', *due_args,
    ])
    assert out == "ERROR 缺少必填参数 --due"
    assert _sandbox_snapshot(sandbox) == before


def test_missing_due_cli_parser_reports_required_option(sandbox, capsys) -> None:
    before = _seed_task_snapshot(sandbox)
    with pytest.raises(SystemExit) as caught:
        actions.build_parser().parse_args(["add_task", "--title", 'T "quoted" task'])
    assert caught.value.code == 2
    assert "--due" in capsys.readouterr().err
    assert _sandbox_snapshot(sandbox) == before


@pytest.fixture
def api_test_view(qapp):
    from src.ui.widgets.api_test_dialog import ApiTestDialog

    service = SimpleNamespace(
        weather_ready=Mock(), balance_ready=Mock(), error_occurred=Mock(),
        fetch_weather=Mock(), fetch_deepseek_balance=Mock(),
    )
    return ApiTestDialog(service)


def test_api_key_input_is_masked_by_default(api_test_view) -> None:
    from PySide6.QtWidgets import QLineEdit

    view = api_test_view
    assert view._api_key_input.echoMode() == QLineEdit.EchoMode.Password
    assert view._lat_input.echoMode() == QLineEdit.EchoMode.Normal
    assert view._lon_input.echoMode() == QLineEdit.EchoMode.Normal
    key_text = "synthetic-key-for-mask-test"
    view._api_key_input.setText(key_text)
    assert view._api_key_input.text() == key_text
    assert view._api_key_input.displayText() != key_text
    assert len(view._api_key_input.displayText()) == len(key_text)
    view._test_balance()
    view._api.fetch_deepseek_balance.assert_called_once_with(key_text)


@pytest.mark.parametrize(("handler", "field"), [
    ("_on_error", None),
    ("_on_weather_result", "error"),
    ("_on_weather_result", "weather_text"),
    ("_on_weather_result", "temperature"),
    ("_on_weather_result", "humidity"),
    ("_on_weather_result", "wind_speed"),
    ("_on_weather_result", "timestamp"),
    ("_on_balance_result", "error"),
    ("_on_balance_result", "currency"),
    ("_on_balance_result", "timestamp"),
])
def test_api_result_fields_remain_literal_text(
        api_test_view, monkeypatch, handler, field) -> None:
    from PySide6.QtGui import QTextCursor

    from src.ui.widgets import api_test_dialog

    translated = []
    original_tr = api_test_dialog.tr

    def record_translation(key, **kwargs):
        rendered = original_tr(key, **kwargs)
        translated.append(rendered)
        return rendered

    monkeypatch.setattr(api_test_dialog, "tr", record_translation)
    literal = '<b>synthetic &amp; marker</b>\n\n  <i>second line</i>'
    argument = literal if field is None else {field: literal}
    getattr(api_test_view, handler)(argument)
    expected = translated[-1]
    assert literal in expected
    assert api_test_view._result_text.toPlainText() == expected
    cursor = api_test_view._result_text.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    assert cursor.selectedText().split("\u2029") == expected.split("\n")


def test_api_result_log_appends_after_selected_text(api_test_view) -> None:
    from PySide6.QtGui import QTextCursor

    from src.i18n.loader import tr

    view = api_test_view
    first = '<b>synthetic first</b>\nfirst continuation'
    second = '<i>synthetic second &amp;</i>\nsecond continuation'
    view._on_error(first)
    cursor = view._result_text.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    view._result_text.setTextCursor(cursor)
    view._on_error(second)
    expected = "\n".join([
        tr("dialog.api_test.result_network_error", error=first),
        tr("dialog.api_test.result_network_error", error=second),
    ])
    assert view._result_text.isReadOnly()
    assert view._result_text.toPlainText() == expected
