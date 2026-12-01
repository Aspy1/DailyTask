# ruff: noqa: ANN003, ANN202, RUF024
"""P1：门禁必须能**证明**结论（审计 2026-11-21）。

复现：把外部检查工具模拟为缺失，严格工程门禁仍然得到**零项失败**；
密钥扫描遇到无效 JSON 退成空结果；Git 调用忽略退出码；部分工具用输出推断成功。
于是"门禁通过"可能只是"根本没检查"。

验收（审计原文）：为检查定义 PASS / VIOLATION / UNAVAILABLE；
严格模式后两项都退出非零并列明检查名；反例测试覆盖工具缺失、失败且无输出、
输出无法解析和 Git 不可用。
"""

import json
from pathlib import Path

import pytest

import scripts.check_quality as cq

# ── 三态本身 ───────────────────────────────────────────────

def test_report_distinguishes_unavailable_from_pass() -> None:
    rep = cq.Report()
    rep.unavailable("VULTURE", "未安装")

    assert rep.outcome("VULTURE") == cq.UNAVAILABLE
    assert rep.outcome("RADON") == cq.STATE_OK
    assert rep.unavailable_items == ["VULTURE 未安装"]


def test_evaluate_registers_all_required_checks(monkeypatch, tmp_path) -> None:
    """未登记的 outcome 默认值不能充当已执行证据。"""
    def unavailable_check():
        raise cq.ToolUnavailable("synthetic unavailable check")

    monkeypatch.setattr(cq, "BASELINE_FILE", tmp_path / "missing-baseline.json")
    for name in (
        "check_sizes", "check_silent_swallow", "check_id_generation",
        "check_log_embedded", "check_log_sole_statement", "check_token_names",
        "count_ui_chinese_literals_by_file",
    ):
        monkeypatch.setattr(cq, name, unavailable_check)
    monkeypatch.setattr(cq, "data_write_violations", lambda _root: [])
    monkeypatch.setattr(cq, "check_redlines", lambda _root: [])
    monkeypatch.setattr(cq, "magic_report", lambda _root: [])
    monkeypatch.setattr(cq, "_git_lines", lambda *_args: None)
    monkeypatch.setattr(cq, "_console_script", lambda _name: None)
    monkeypatch.setattr(cq, "run_tool", lambda _args: ("skip", "synthetic missing tool"))

    rep = cq.evaluate(with_tools=True)

    required_checks = {
        "BASELINE", "SIZE", "SILENT", "ID-GEN", "DATA-WRITE", "REDLINE",
        "LOG-STRIP", "LOG-ONLY", "TOKEN-NAME", "I18N", "TOP-DIR", "SECRET",
        "SECRETS", "VULTURE", "RADON", "IMPORT-LINTER",
    }
    assert required_checks <= rep._states.keys()
    unavailable_checks = required_checks - {"BASELINE", "DATA-WRITE", "REDLINE"}
    assert all(rep.outcome(tag) == cq.UNAVAILABLE for tag in unavailable_checks)


def test_report_unavailable_is_not_a_violation() -> None:
    """非严格模式：缺工具只提示，不红（本地开发不该被环境卡住）。"""
    rep = cq.Report()
    rep.unavailable("VULTURE", "未安装")

    assert rep.has_violations is False


@pytest.mark.parametrize(("argv", "expected_exit"), [([], 0), (["--strict"], 1)])
def test_main_reports_unavailable_tools(monkeypatch, capsys, argv, expected_exit) -> None:
    rep = cq.Report()
    rep.unavailable("VULTURE", "synthetic missing tool")
    monkeypatch.setattr(cq, "evaluate", lambda: rep)
    monkeypatch.setattr(cq, "_configure_stdout", lambda: None)

    assert cq.main(argv) == expected_exit

    output = capsys.readouterr().out
    assert "VULTURE" in output
    assert "synthetic missing tool" in output
    assert "无法执行" in output
    assert "全部通过" not in output


def test_report_violation_is_a_violation() -> None:
    rep = cq.Report()
    rep.fail("SILENT", "x")

    assert rep.outcome("SILENT") == cq.VIOLATION
    assert rep.has_violations is True

    rep.fail("SILENT", "second diagnostic")
    rep.pass_("RADON")
    rep.unavailable("VULTURE", "synthetic missing tool")

    assert rep.outcome("SILENT") == cq.VIOLATION
    assert rep.has_violations is True
    assert len(rep.failures) == 2
    assert all(line.split(maxsplit=1)[0] == "SILENT" for line in rep.failures)
    assert {line.split(maxsplit=1)[1] for line in rep.failures} == {"x", "second diagnostic"}
    assert rep.outcome("RADON") == cq.STATE_OK
    assert rep.outcome("VULTURE") == cq.UNAVAILABLE


# ── 反例：工具缺失 / 失败且无输出 / 输出无法解析 ─────────────

def test_missing_tool_is_unavailable_not_pass(monkeypatch) -> None:
    monkeypatch.setattr(cq, "_console_script", lambda name: None)
    rep = cq.Report()

    cq.probe_console_tool(rep, "IMPORT-LINTER", "lint-imports", [])

    assert rep.outcome("IMPORT-LINTER") == cq.UNAVAILABLE


def test_failing_tool_without_output_is_a_violation(monkeypatch) -> None:
    """退出码非零但**没有任何输出** —— 旧实现会把它写成 posixpath 对象，几乎等于放行。"""
    class _Proc:
        returncode = 3
        stdout = ""
        stderr = ""

    monkeypatch.setattr(cq.subprocess, "run", lambda *a, **k: _Proc())
    monkeypatch.setattr(cq, "_console_script", lambda name: Path("dummy-tool"))
    rep = cq.Report()

    cq.probe_console_tool(rep, "IMPORT-LINTER", "lint-imports", [])

    assert rep.outcome("IMPORT-LINTER") == cq.VIOLATION
    assert any("退出码 3" in line for line in rep.lines)
    assert any(
        line.split(maxsplit=1)[0] == "IMPORT-LINTER" and "退出码 3" in line
        for line in rep.failures
    )


def test_secrets_scan_cannot_parse_output(monkeypatch) -> None:
    """无效 JSON → 不能退成"没有新密钥"（旧实现返回 `{}`，等于全部放行）。"""
    class _Proc:
        returncode = 0
        stdout = b"not json at all"
        stderr = b""

    monkeypatch.setattr(cq.subprocess, "run", lambda *a, **k: _Proc())
    monkeypatch.setattr(cq, "_console_script", lambda name: Path("detect-secrets"))

    with pytest.raises(cq.ToolUnavailable):
        cq.run_secrets_scan()


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        pytest.param(b"not json at all", "输出无法解析", id="invalid-json"),
        pytest.param(b"[]", "缺少有效 results 对象", id="not-an-object"),
        pytest.param(b"{}", "缺少有效 results 对象", id="missing-results"),
        pytest.param(b'{"results": null}', "缺少有效 results 对象", id="null-results"),
        pytest.param(b'{"results": []}', "缺少有效 results 对象", id="list-results"),
        pytest.param(
            b'{"results": {"sample.py": {}}}',
            "results 文件记录格式错误", id="hits-not-a-list",
        ),
        pytest.param(
            b'{"results": {"sample.py": ["invalid"]}}',
            "results 密钥记录格式错误", id="hit-not-an-object",
        ),
        pytest.param(
            b'{"results": {"sample.py": [{}]}}',
            "results 密钥记录格式错误", id="missing-hash",
        ),
        pytest.param(
            b'{"results": {"sample.py": [{"hashed_secret": null}]}}',
            "results 密钥记录格式错误", id="non-string-hash",
        ),
    ],
)
def test_secrets_scan_rejects_invalid_output_with_reason(monkeypatch, payload, reason) -> None:
    class _Proc:
        returncode = 0
        stdout = payload
        stderr = b""

    monkeypatch.setattr(cq.subprocess, "run", lambda *a, **k: _Proc())
    monkeypatch.setattr(cq, "_console_script", lambda _name: Path("detect-secrets"))

    with pytest.raises(cq.ToolUnavailable, match=reason):
        cq.run_secrets_scan()


@pytest.mark.parametrize(
    ("payload", "expected_results"),
    [(b'{"results": {}}', {}), (b'{"results": {"sample.py": []}}', {"sample.py": []})],
)
def test_secrets_scan_accepts_valid_empty_results(monkeypatch, payload, expected_results) -> None:
    class _Proc:
        returncode = 0
        stdout = payload
        stderr = b""

    monkeypatch.setattr(cq.subprocess, "run", lambda *a, **k: _Proc())
    monkeypatch.setattr(cq, "_console_script", lambda _name: Path("detect-secrets"))

    assert cq.run_secrets_scan() == {"results": expected_results}


def test_secrets_check_reports_unparseable_as_violation(monkeypatch) -> None:
    def broken() -> None:
        raise cq.ToolUnavailable("输出无法解析")

    monkeypatch.setattr(cq, "run_secrets_scan", broken)
    rep = cq.Report()

    cq.report_secrets(rep)

    assert rep.outcome("SECRETS") == cq.VIOLATION


def test_git_unavailable_is_a_violation(monkeypatch) -> None:
    """Git 不可用（未安装 / 不在仓库里）→ 顶层目录与密钥检查必须报无法执行。"""
    monkeypatch.setattr(cq, "_git_lines", lambda *a: None)
    rep = cq.Report()

    cq.report_git_checks(rep)

    assert rep.outcome("TOP-DIR") == cq.UNAVAILABLE
    assert rep.outcome("SECRET") == cq.UNAVAILABLE


def test_git_failure_is_not_treated_as_clean(monkeypatch) -> None:
    """退出码非零（比如不在 git 工作区）旧实现当成"没有跟踪项"= 通过。"""
    class _Proc:
        returncode = 128
        stdout = b"fatal: not a git repository"
        stderr = b""

    monkeypatch.setattr(cq.subprocess, "run", lambda *a, **k: _Proc())

    with pytest.raises(cq.ToolUnavailable):
        cq._tracked_entries()


def test_git_failure_reports_reason_and_uses_repository_cwd(monkeypatch, tmp_path, caplog) -> None:
    class _Proc:
        returncode = 128
        stdout = b""
        stderr = b"fatal: not a git repository"

    calls = []

    def fake_run(argv, **kwargs):
        calls.append((list(argv), kwargs))
        return _Proc()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cq.subprocess, "run", fake_run)
    caplog.set_level("DEBUG", logger=cq.__name__)

    with pytest.raises(cq.ToolUnavailable, match="git 不可用"):
        cq._tracked_entries()

    assert len(calls) == 1
    argv, kwargs = calls[0]
    assert argv == ["git", "-c", "core.quotepath=false", "ls-files"]
    assert kwargs["cwd"] == Path(cq.__file__).resolve().parent.parent
    assert kwargs["capture_output"] is True
    assert any(
        record.name == cq.__name__
        and "git" in record.getMessage()
        and "ls-files" in record.getMessage()
        and "退出码 128" in record.getMessage()
        and "fatal: not a git repository" in record.getMessage()
        for record in caplog.records
    )


# ── 严格模式端到端 ────────────────────────────────────────

def test_tool_report_identifies_the_missing_import_linter(monkeypatch) -> None:
    """仅 lint-imports 缺失；其他工具通过，不能借无关违规蒙混过关。"""
    monkeypatch.setattr(cq, "_console_script", lambda _name: None)
    monkeypatch.setattr(cq, "run_tool", lambda _args: ("ok", ""))
    rep = cq.Report()

    cq.report_tools(rep)

    assert rep.has_violations is False
    assert rep.outcome("VULTURE") == cq.STATE_OK
    assert rep.outcome("RADON") == cq.STATE_OK
    assert rep.outcome("IMPORT-LINTER") == cq.UNAVAILABLE
    assert rep.unavailable_items == ["IMPORT-LINTER 未安装"]


def test_strict_mode_fails_when_a_tool_is_missing(monkeypatch, capsys) -> None:
    """合成无违规但缺工具的报告，单独验证严格模式的退出映射。"""
    rep = cq.Report()
    rep.unavailable("IMPORT-LINTER", "未安装")
    monkeypatch.setattr(cq, "evaluate", lambda: rep)
    monkeypatch.setattr(cq, "_configure_stdout", lambda: None)

    assert rep.has_violations is False
    assert cq.main(["--strict"]) == 1

    output = capsys.readouterr().out
    assert "IMPORT-LINTER" in output
    assert "未安装" in output
    assert "无法执行" in output
    assert "全部通过" not in output


def test_strict_mode_is_clean_when_everything_is_available() -> None:
    """反向回归：当前仓库 + 已装工具 → 严格模式仍应通过。"""
    assert cq.main(["--strict"]) == 0


def test_report_lists_unavailable_checks_by_name() -> None:
    """检查名、无法执行状态及各自原因必须出现在同一诊断行。"""
    rep = cq.Report()
    rep.unavailable("RADON", "未安装")
    rep.unavailable("VULTURE", "启动失败")

    text = rep.render()

    assert [line.split(maxsplit=1) for line in text.splitlines()] == [
        ["RADON", "无法执行（未安装）"],
        ["VULTURE", "无法执行（启动失败）"],
    ]


@pytest.mark.parametrize("unavailable_tag", ["SIZE", "SECRETS"])
def test_baseline_exemption_cannot_hide_a_gate_error(
    monkeypatch, tmp_path, capsys, unavailable_tag,
) -> None:
    """真实汇总豁免匹配的存量债后，不可用检查仍须使严格入口失败。"""
    baseline = {
        "sizes": {"legacy.py:file": 900},
        "token_names": ["legacy.py:1:primary_red"],
        "log_sole_statement": 1,
        "ui_chinese_literals": {"src/ui/legacy.py": 1},
    }
    baseline_file = tmp_path / "quality_baseline.json"
    baseline_file.write_text(json.dumps(baseline), encoding="utf-8")
    monkeypatch.setattr(cq, "ROOT", tmp_path)
    monkeypatch.setattr(cq, "BASELINE_FILE", baseline_file)
    monkeypatch.setattr(cq, "SECRETS_BASELINE", tmp_path / "missing-secrets-baseline.json")
    checks = {
        "check_sizes": baseline["sizes"],
        "check_token_names": baseline["token_names"],
        "check_log_sole_statement": ["legacy.py:2"],
        "count_ui_chinese_literals_by_file": baseline["ui_chinese_literals"],
        **dict.fromkeys((
            "check_silent_swallow", "check_id_generation", "check_log_embedded",
            "data_write_violations", "check_redlines", "magic_report",
            "check_top_level", "check_secret_not_tracked",
        ), []),
    }
    for name, result in checks.items():
        monkeypatch.setattr(cq, name, lambda *_args, result=result: result)

    def unavailable_size():
        raise cq.ToolUnavailable("未安装")

    if unavailable_tag == "SIZE":
        monkeypatch.setattr(cq, "check_sizes", unavailable_size)
    monkeypatch.setattr(
        cq, "_console_script",
        lambda name: None if unavailable_tag == "SECRETS" and name == "detect-secrets"
        else tmp_path / name,
    )
    monkeypatch.setattr(cq, "run_secrets_scan", lambda: {"results": {}})
    monkeypatch.setattr(cq, "run_tool", lambda _args: ("ok", ""))
    monkeypatch.setattr(cq, "run_console_tool", lambda *_args: ("ok", ""))
    monkeypatch.setattr(cq, "_configure_stdout", lambda: None)

    rep = cq.evaluate()

    assert rep.outcome("BASELINE") == cq.STATE_OK
    assert rep.has_violations is False, "匹配基线的存量项应被真实豁免"
    assert "TOKEN-NAME 违规 1 项（baseline 1）；新增 0 项" in rep.render()
    assert rep.outcome(unavailable_tag) == cq.UNAVAILABLE
    assert rep.unavailable_items == [f"{unavailable_tag} 未安装"]
    assert cq.main(["--strict"]) == 1
    output = capsys.readouterr().out
    assert unavailable_tag in output
    assert "无法执行" in output
    assert "全部通过" not in output
