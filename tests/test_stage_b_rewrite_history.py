# ruff: noqa: ANN201, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-015 人工历史构建回归；只用命令替身，待宿主机验证。"""

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import rewrite_history as history


@pytest.fixture
def build(sandbox, monkeypatch):
    source = sandbox / "source"
    source.mkdir()
    (source / "sample.py").write_text("value = 1\n", encoding="utf-8")
    artifact = sandbox / "artifact"
    artifact.mkdir()
    state = SimpleNamespace(source=source, artifact=artifact, calls=[],
                            tracked={"sample.py"}, built={"sample.py"}, fail=None)
    monkeypatch.setattr(history, "PROJECT_ROOT", str(source))
    monkeypatch.setattr(history, "COMMITS", [
        {"date": "2026-05-06T14:30:00 +0800", "msg": "Synthetic fixture",
         "files": ["sample.py"]},
    ])
    monkeypatch.setattr(history.tempfile, "mkdtemp", lambda **kwargs: str(artifact))
    monkeypatch.chdir(sandbox)

    def record(cmd, cwd=None, env=None, check=True):
        state.calls.append((cmd, cwd))
        assert cmd[1] not in {"push", "fetch", "reset", "remote"}
        if cmd[1] == state.fail and cwd == str(artifact):
            raise subprocess.CalledProcessError(1, cmd)
        if cmd[1:3] == ["ls-files", "-z"]:
            files = state.built if cwd == str(artifact) else state.tracked
            return SimpleNamespace(stdout="".join(f"{name}\0" for name in sorted(files)))
        return SimpleNamespace(stdout="synthetic commit\n")

    monkeypatch.setattr(history, "run", record)
    return state


def test_default_build_is_local_and_retains_verified_artifact(build, capsys) -> None:
    history.main()
    assert (build.artifact / "sample.py").read_bytes() == (build.source / "sample.py").read_bytes()
    assert any(cmd[1] == "commit" for cmd, _ in build.calls)
    assert all(cmd[1] not in {"push", "fetch", "reset", "remote"} for cmd, _ in build.calls)
    output = capsys.readouterr().out
    assert "synthetic" in output.lower()
    assert "verified" in output.lower()
    assert str(build.artifact) in output


def test_missing_manifest_file_fails_before_build(build) -> None:
    (build.source / "sample.py").unlink()
    with pytest.raises(FileNotFoundError, match=r"sample\.py"):
        history.main()
    assert not any(cmd[1] == "init" for cmd, _ in build.calls)


def test_unlisted_tracked_file_fails_before_build(build) -> None:
    build.tracked.add("unlisted.py")
    with pytest.raises(ValueError, match="manifest"):
        history.main()
    assert not any(cmd[1] == "init" for cmd, _ in build.calls)


@pytest.mark.parametrize("path", ["data/settings.ini", "../outside.py", "/outside.py",
                                  "src/../../outside.py", ".git/config", "C:/outside.py"])
def test_unsafe_manifest_is_rejected_before_git_or_copy(build, monkeypatch, path) -> None:
    monkeypatch.setattr(history, "COMMITS", [
        {"date": "unused", "msg": "fixture", "files": [path]},
    ])
    with pytest.raises(ValueError, match="Unsafe"):
        history.main()
    assert build.calls == []
    assert not list(build.artifact.iterdir())


def test_symlink_source_is_rejected_without_copying_target(build) -> None:
    sample = build.source / "sample.py"
    sample.unlink()
    try:
        sample.symlink_to(build.source / "missing-target.py")
    except OSError:
        pytest.skip("Host does not permit symlink creation")
    with pytest.raises(ValueError, match="Symlink"):
        history.main()
    assert not any(cmd[1] == "init" for cmd, _ in build.calls)


def test_incomplete_built_tree_fails_and_keeps_artifact(build) -> None:
    build.built.clear()
    with pytest.raises(ValueError, match="snapshot"):
        history.main()
    assert build.artifact.is_dir()
    assert (build.artifact / "sample.py").is_file()


def test_changed_copy_fails_content_verification(build, monkeypatch) -> None:
    def corrupt_copy(src, dst) -> None:
        Path(dst).write_text("value = 999\n", encoding="utf-8")

    monkeypatch.setattr(history.shutil, "copy2", corrupt_copy)
    with pytest.raises(ValueError, match="snapshot"):
        history.main()
    assert build.artifact.is_dir()
    assert (build.source / "sample.py").read_text(encoding="utf-8") == "value = 1\n"


@pytest.mark.parametrize("stage", ["init", "config", "add", "commit", "log", "ls-files"])
def test_stage_failure_keeps_recovery_artifact(build, capsys, stage) -> None:
    build.fail = stage
    with pytest.raises(subprocess.CalledProcessError):
        history.main()
    assert build.artifact.is_dir()
    output = capsys.readouterr().out
    assert "retained" in output.lower()
    assert str(build.artifact) in output
