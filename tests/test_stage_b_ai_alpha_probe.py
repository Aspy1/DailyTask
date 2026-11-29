# ruff: noqa: ANN002, ANN003, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Probe regressions; behavioral execution is deferred to the host environment."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import scripts.actions as actions
import scripts.actions_core as core
from scripts import ai_alpha_probe as probe


def test_snapshot_reads_only_approved_business_files(sandbox, monkeypatch) -> None:
    contents = {
        "inventory.json": {"items": []},
        "semesters/term/tasks.json": {"tasks": []},
        "private/memberships.json": {"secret": "private"},  # pragma: allowlist secret
        "backup/inventory.json": {"secret": "backup"},  # pragma: allowlist secret
        "other.json": {"secret": "unknown"},  # pragma: allowlist secret
        "semesters/term/private.json": {"secret": "nested"},  # pragma: allowlist secret
    }
    for name, content in contents.items():
        path = sandbox / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content), encoding="utf-8")
    expected = {"inventory.json", "semesters/term/tasks.json"}
    opened = []
    path_type = type(sandbox)
    original_open = path_type.open

    def guarded_open(path, *args, **kwargs):
        relative = path.relative_to(sandbox).as_posix()
        assert relative in expected
        opened.append(relative)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(path_type, "open", guarded_open)
    assert set(probe._snapshot(sandbox)) == expected
    assert set(opened) == expected


def test_snapshot_redacts_large_values_and_detects_changes(sandbox) -> None:
    secret = "private-value-" * 100_000  # pragma: allowlist secret
    path = sandbox / "inventory.json"
    path.write_text(json.dumps({"payload": secret}), encoding="utf-8")
    before = probe._snapshot(sandbox)
    assert len(before["inventory.json"]) < 100
    assert "private-value" not in before["inventory.json"]
    path.write_text(json.dumps({"payload": secret + "changed"}), encoding="utf-8")
    after = probe._snapshot(sandbox)
    assert before != after
    report = probe._diff(before, after)
    assert report
    assert "private-value" not in report


def test_diff_distinguishes_missing_from_empty() -> None:
    assert probe._diff({}, {"inventory.json": ""})
    assert probe._diff({"inventory.json": ""}, {})
    assert probe._diff({"inventory.json": ""}, {"inventory.json": ""}) == ""


def test_diff_has_a_report_size_limit() -> None:
    after = {f"file-{i}.json": f"sha256: {i:064x}" for i in range(1_000)}
    report = probe._diff({}, after)
    assert len(report) <= probe.MAX_DIFF_CHARS
    assert "truncated" in report


def test_real_preparation_never_opens_or_changes_user_models(sandbox, monkeypatch) -> None:
    path = sandbox / "inventory.json"
    original = '{"items": [{"id": "keep"}]}'
    path.write_text(original, encoding="utf-8")
    monkeypatch.setattr(probe, "DATA_DIR", sandbox)
    manager = Mock(side_effect=AssertionError("must not construct a real model"))
    monkeypatch.setattr(probe, "DataManager", manager)
    with pytest.raises(ValueError, match="isolated sandbox"):
        probe._prepare_real(SimpleNamespace(clear=True))
    assert path.read_text(encoding="utf-8") == original
    assert not (sandbox / "backup").exists()
    manager.assert_not_called()


@pytest.mark.parametrize("flag", ["--real", "--clear"])
def test_main_rejects_real_flags_before_loading_settings(flag, monkeypatch) -> None:
    factory = Mock(side_effect=AssertionError("must not load real settings"))
    monkeypatch.setattr(probe, "SettingsManager", factory)
    monkeypatch.setattr(sys, "argv", ["ai_alpha_probe.py", flag])
    with pytest.raises(SystemExit) as error:
        probe.main()
    assert error.value.code == 2
    factory.assert_not_called()


def test_setup_rejects_real_before_changing_data_root(sandbox) -> None:
    previous = core.DATA
    with pytest.raises(ValueError, match="isolated sandbox"):
        probe._setup(SimpleNamespace(real=True, clear=False), None, sandbox)
    assert core.DATA is previous


@pytest.mark.parametrize("command", [
    "python scripts/actions.py expense_summary",
    "python scripts/actions.py unknown_command",
    "python scripts/actions.py delete_item --id=i_missing",
    "python scripts/actions.py add_task --title=missing_due",
])
def test_case_follows_up_when_commands_did_not_change_files(sandbox, monkeypatch, command) -> None:
    (sandbox / "inventory.json").write_text("{}", encoding="utf-8")
    asked = []

    def ask(service, manager, settings, messages):
        asked.append(messages)
        return "Please confirm", [command], ""

    monkeypatch.setattr(probe, "_ask", ask)
    manager = SimpleNamespace(data_dir=sandbox, reload_all=lambda: None)
    probe._run_case(None, manager, None, 1, "probe", "", [])
    assert len(asked) == 2
    assert asked[1][-1]["content"] == probe.NUDGE


def test_case_does_not_follow_up_after_an_actual_write(sandbox, monkeypatch) -> None:
    path = sandbox / "inventory.json"
    path.write_text("{}", encoding="utf-8")
    asked = []

    def ask(service, manager, settings, messages):
        asked.append(messages)
        path.write_text('{"items": [{"id": "new"}]}', encoding="utf-8")
        return "Done", ["python scripts/actions.py add_item --name=new"], ""

    monkeypatch.setattr(probe, "_ask", ask)
    manager = SimpleNamespace(data_dir=sandbox, reload_all=lambda: None)
    section, reply = probe._run_case(None, manager, None, 1, "probe", "", [])
    assert len(asked) == 1
    assert "```diff" in section
    assert reply == "Done"


@pytest.mark.parametrize("arguments", [
    ["--only", "invalid"], ["--only", "999"], ["--only", "1,999"],
    ["--only", "1,"], ["--from", "0"], ["--from", "999"],
])
def test_invalid_cases_are_rejected_before_preparation(arguments, monkeypatch) -> None:
    factory = Mock(side_effect=AssertionError("preparation must not run"))
    monkeypatch.setattr(probe, "SettingsManager", factory)
    monkeypatch.setattr(sys, "argv", ["ai_alpha_probe.py", *arguments])
    with pytest.raises(SystemExit) as error:
        probe.main()
    assert error.value.code == 2
    factory.assert_not_called()


@pytest.mark.parametrize("failure", ["none", "setup", "run"])
def test_main_restores_roots_and_cleans_sandbox(sandbox, monkeypatch, failure) -> None:
    original_core, original_actions = core.DATA, actions.DATA
    temporary_directory = probe.tempfile.TemporaryDirectory
    monkeypatch.setattr(probe.tempfile, "TemporaryDirectory",
                        lambda **kw: temporary_directory(dir=sandbox, **kw))
    monkeypatch.setattr(probe, "SettingsManager",
                        lambda path: SimpleNamespace(load=lambda: None))
    monkeypatch.setattr(sys, "argv", ["ai_alpha_probe.py", "--only", "1",
                                     "--out", str(sandbox / "report.md")])
    roots = []

    def setup(args, settings, root):
        roots.append(root)
        assert core.DATA == actions.DATA == root
        if failure == "setup":
            raise RuntimeError("setup failed")
        return object(), object()

    def run(*args) -> None:
        assert core.DATA == actions.DATA == roots[0]
        if failure == "run":
            raise RuntimeError("run failed")

    monkeypatch.setattr(probe, "_setup", setup)
    monkeypatch.setattr(probe, "_run_all", run)
    if failure == "none":
        probe.main()
    else:
        with pytest.raises(RuntimeError, match="failed"):
            probe.main()
    assert core.DATA is original_core
    assert actions.DATA is original_actions
    assert len(roots) == 1
    assert not roots[0].exists()


@pytest.mark.parametrize("receipt", ["ERROR: refused", "", "unexpected result"])
def test_setup_rejects_failed_initialization(sandbox, monkeypatch, receipt) -> None:
    manager = SimpleNamespace(data_dir=sandbox)
    service = Mock()
    monkeypatch.setattr(probe, "DataManager", lambda path: manager)
    monkeypatch.setattr(probe, "AIService", service)
    monkeypatch.setattr(actions, "run_in_process", lambda command: receipt)
    with pytest.raises(RuntimeError, match="initialization failed"):
        probe._setup(SimpleNamespace(real=False, clear=False), object(), sandbox)
    service.assert_not_called()


def test_setup_accepts_successful_initialization(sandbox, monkeypatch) -> None:
    previous_core, previous_actions = core.DATA, actions.DATA
    monkeypatch.setattr(core, "DATA", previous_core)
    monkeypatch.setattr(actions, "DATA", previous_actions)
    manager = SimpleNamespace(data_dir=sandbox)
    service = Mock()
    settings = object()
    monkeypatch.setattr(probe, "DataManager", lambda path: manager)
    monkeypatch.setattr(probe, "AIService", service)
    monkeypatch.setattr(actions, "run_in_process",
                        lambda command: "OK set_locations | 14 个位置")
    result = probe._setup(SimpleNamespace(real=False, clear=False), settings, sandbox)
    assert result == (manager, service.return_value)
    assert core.DATA is sandbox
    assert actions.DATA is sandbox
    service.assert_called_once_with(settings, manager)


@pytest.mark.parametrize("selection", ["", " ", ",", "1,,2"])
def test_empty_case_fields_do_not_create_a_sandbox(selection, monkeypatch) -> None:
    settings_factory = Mock()
    directory_factory = Mock()
    previous_core, previous_actions = core.DATA, actions.DATA
    monkeypatch.setattr(probe, "SettingsManager", settings_factory)
    monkeypatch.setattr(probe.tempfile, "TemporaryDirectory", directory_factory)
    monkeypatch.setattr(sys, "argv", ["ai_alpha_probe.py", "--only", selection])
    with pytest.raises(SystemExit) as error:
        probe.main()
    assert error.value.code == 2
    settings_factory.assert_not_called()
    directory_factory.assert_not_called()
    assert core.DATA is previous_core
    assert actions.DATA is previous_actions


@pytest.mark.parametrize(("arguments", "numbers"), [
    (["--only", "2,1,2"], [1, 2]),
    (["--from", "34"], [34, 35]),
])
def test_main_runs_valid_selection_in_table_order(sandbox, monkeypatch, arguments, numbers) -> None:
    temporary_directory = probe.tempfile.TemporaryDirectory
    monkeypatch.setattr(probe.tempfile, "TemporaryDirectory",
                        lambda **kw: temporary_directory(dir=sandbox, **kw))
    monkeypatch.setattr(probe, "SettingsManager",
                        lambda path: SimpleNamespace(load=lambda: None))
    roots = []

    def setup(args, settings, root):
        roots.append(root)
        return object(), object()

    run = Mock()
    monkeypatch.setattr(probe, "_setup", setup)
    monkeypatch.setattr(probe, "_run_all", run)
    monkeypatch.setattr(sys, "argv", ["ai_alpha_probe.py", *arguments,
                                     "--out", str(sandbox / "report.md")])
    probe.main()
    run.assert_called_once()
    assert [case[0] for case in run.call_args.args[3]] == numbers
    assert len(roots) == 1
    assert not roots[0].exists()
