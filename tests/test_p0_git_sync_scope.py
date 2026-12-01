"""P0：git 同步范围运行时核对（清单外的新文件不得被悄悄推送）。"""

import subprocess

from src.services.git_sync import GitSync, scope_violations


def test_scope_allows_manifest_and_tracked_paths() -> None:
    status = (
        " M data/habits.json\0"
        "?? data/daily_logs.json\0"
        "?? data/semesters/2026/tasks.json\0"
        "?? data/legacy.json\0"
        "?? data/evil.bin\0"
    )
    violations = scope_violations(status, {"legacy.json"}, "data")

    assert violations == ["evil.bin"]


def test_scope_flags_private_file_when_not_ignored() -> None:
    status = "?? data/private/memberships.json\0"
    assert scope_violations(status, set(), "data") == ["private/memberships.json"]


def test_data_dir_outside_repo_is_refused(qapp, tmp_path) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    sync = GitSync(repo, tmp_path / "elsewhere" / "data")
    statuses: list[str] = []
    sync.sync_status.connect(statuses.append)

    sync._sync()

    assert sync._data_rel() == ""
    assert statuses[-1] == "error: 数据目录不在 git 仓库内，拒绝同步"


def test_sync_refuses_out_of_scope_file(qapp, tmp_path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "data").mkdir()
    sync = GitSync(repo, repo / "data")
    statuses: list[str] = []
    sync.sync_status.connect(statuses.append)
    monkeypatch.setattr(sync, "_scope_violations", lambda _rel: ["evil.bin"])

    sync._sync()

    assert statuses[-1].startswith("error: 同步范围外文件：evil.bin")
    assert sync._worker is None


def test_scope_check_uses_real_git_status(qapp, tmp_path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "data").mkdir()
    (repo / "data" / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (repo / "data" / "habits.json").write_text('{"_version": 1}\n', encoding="utf-8")

    def git(*args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e", *args],
                       cwd=repo, check=True, capture_output=True)

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "init")

    (repo / "data" / "evil.bin").write_text("x", encoding="utf-8")
    (repo / "data" / "ignored.log").write_text("x", encoding="utf-8")
    sync = GitSync(repo, repo / "data")

    assert sync._scope_violations("data") == ["evil.bin"]
