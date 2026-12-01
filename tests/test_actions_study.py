"""考研备考命令：学习 / 错题 / 模考 / 汇总 / 目标。"""

from datetime import date

from helpers import read_json, run


def test_log_study_and_summary(sandbox) -> None:
    study_date = "2026-10-16"
    out = run(f'log_study --subject "数学一" --minutes 90 --note "极限" --date {study_date}')
    assert out.startswith("OK"), out
    data = read_json(sandbox, "study.json")
    session = data["sessions"][0]
    assert session["subject"] == "math" and session["minutes"] == 90
    assert session["note"] == "极限"
    assert session["date"] == study_date
    assert data["_version"] == 1

    summary = run(f"study_summary --date {study_date}")
    assert "今日学习 90 分钟" in summary
    assert "数学一" in summary
    assert "倒计时" in summary


def test_add_and_review_mistake(sandbox, monkeypatch) -> None:
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 10, 16)

    monkeypatch.setattr("scripts.actions_cmds_study.date", FixedDate)
    monkeypatch.setattr("src.models.study.date", FixedDate)

    out = run('add_mistake --subject "408" --topic "页面置换"')
    assert out.startswith("OK"), out
    mid = out.split()[2]
    mistake = next(m for m in read_json(sandbox, "study.json")["mistakes"]
                   if m["id"] == mid)
    assert mistake["next_review"] == "2026-10-17"

    out = run(f'review_mistake --id {mid}')
    assert out.startswith("OK"), out
    mistake = next(m for m in read_json(sandbox, "study.json")["mistakes"]
                   if m["id"] == mid)
    assert mistake["stage"] == 1 and mistake["reviewed_count"] == 1
    assert mistake["next_review"] == "2026-10-18"

    assert run(f"master_mistake --id {mid}").startswith("OK")
    mistake = next(m for m in read_json(sandbox, "study.json")["mistakes"]
                   if m["id"] == mid)
    assert mistake["mastered"] is True
    assert mistake["next_review"] is None


def test_add_mock_and_latest(sandbox) -> None:
    # 先录较新的考试，再补录旧考试；最近模考不能按追加顺序选择。
    assert run('add_mock --subject "408" --score 100 --duration 180 --date 2026-10-16').startswith("OK")
    assert run('add_mock --subject "数学一" --score 120 --full-score 150 --date 2026-10-15').startswith("OK")
    data = read_json(sandbox, "study.json")
    assert [mock["date"] for mock in data["mocks"]] == ["2026-10-16", "2026-10-15"]
    assert data["mocks"][-1]["score"] == 120
    summary = run("study_summary --date 2026-10-16")
    assert "最近模考" in summary and "100/150（2026-10-16）" in summary
    assert "120/150" not in summary


def test_set_target_and_goal(sandbox) -> None:
    out = run('study_set_target --date 2027-12-25 --daily-goal 300')
    assert out.startswith("OK"), out
    data = read_json(sandbox, "study.json")
    assert data["target_date"] == "2027-12-25"
    assert data["daily_goal_minutes"] == 300


def test_list_mistakes_due_only(sandbox) -> None:
    run('add_mistake --subject "math" --topic "极限"')
    # 今天新增的错题默认明天复习 → 今天 due=yes 应该为空
    out = run("list_mistakes --due yes")
    assert "NO_MISTAKE" in out or "FOUND 0" in out


def test_invalid_subject_and_date_are_refused_without_writing(sandbox) -> None:
    assert run('log_study --subject "玄学" --minutes 30').startswith("ERROR")
    assert run('log_study --subject "math" --minutes 0').startswith("ERROR")
    assert run('add_mock --subject "math" --score 120 --date 2026-02-30').startswith("ERROR")
    assert not (sandbox / "study.json").exists() or not read_json(sandbox, "study.json")["sessions"]
