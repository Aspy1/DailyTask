"""Git 同步范围与**真实集成**（审查 2026-10-17 #4 / #2 / #6）。

四件事：

1. **同步清单不漂移**：数据文件必须都在数据目录下（目录级暂存才覆盖得到）；
2. **不夹带已暂存的源码**：普通 `commit` 会提交整个暂存区 → 必须 `commit --only`；
3. **删除也要同步**：只挑"存在的文件"会漏掉已跟踪文件的删除；
4. 状态判定（没东西可提交 / 已经是最新）是纯函数。

第 2、3 条用**真实临时仓库 + 本地裸仓库**跑 —— 纯函数测不到 git 的真实行为
（前一轮就是靠真跑才发现 `git add` 对不存在路径会 fatal、push 的 up-to-date 走 stderr）。
"""

import subprocess
from pathlib import Path

import pytest

from src.services.data_manager import DataManager
from src.services.git_sync import (
    DATA_DIRS,
    DATA_FILES,
    PRIVATE_FILES,
    _GitWorker,
    build_sync_commands,
    classify_sync,
    is_nothing_to_commit,
    is_up_to_date,
)


def _model_sync_owners(rel: str) -> tuple[bool, bool]:
    """Return whether a relative model path belongs to sync or private data."""
    sync_file = rel in DATA_FILES
    sync_directory = any(rel.startswith(f"{directory}/") for directory in DATA_DIRS)
    private_file = rel in PRIVATE_FILES
    return sync_file or sync_directory, private_file


def test_manifest_covers_every_model(tmp_path, qapp) -> None:
    """每个模型文件要么在**同步清单**里、要么在**私有清单**里（不能"谁都没登记"）。

    漏登记比报错更糟：该同步的会**悄悄**不同步，该私有的会**悄悄**被推上 GitHub。
    """
    dm = DataManager(tmp_path)
    for model, name in dm._models():
        rel = model.file_path.relative_to(tmp_path).as_posix()
        is_synced, is_private = _model_sync_owners(rel)
        assert is_synced != is_private, (
            f"{name}（{rel}）必须且只能属于同步清单或私有清单，不能两边重叠")
        assert is_synced or is_private, (
            f"{name}（{rel}）不在清单里 —— 该同步的加进 `git_sync.DATA_FILES`/`DATA_DIRS`，"
            f"私有的加进 `PRIVATE_FILES`")


@pytest.mark.parametrize(("rel", "expected"), [
    ("daily_logs.json", (True, False)),
    ("daily_logs.json/nested.json", (False, False)),
    ("semesters/2026/tasks.json", (True, False)),
    ("private/memberships.json", (False, True)),
])
def test_manifest_distinguishes_files_directories_and_private_paths(
    rel: str, expected: tuple[bool, bool]
) -> None:
    assert _model_sync_owners(rel) == expected


@pytest.fixture
def private_repos(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    """合成代码仓库及嵌套数据仓库，不接触真实 data/ 或用户 Git 配置。"""
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-global-config"))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
    for name in (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
        "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    ):
        monkeypatch.delenv(name, raising=False)
    code_repo = tmp_path / "code"
    data_repo = code_repo / "data"
    data_repo.mkdir(parents=True)
    for repo in (code_repo, data_repo):
        result = _git(repo, "init", "--template=", "-q")
        assert result.returncode == 0, result.stderr
        result = _git(repo, "config", "core.excludesFile", str(tmp_path / "no-excludes"))
        assert result.returncode == 0, result.stderr
    return code_repo, data_repo


def _assert_private_files_ignored(
    repos: tuple[Path, Path], code_rules: str, data_rules: str
) -> None:
    """逐路径询问 Git；不能用外层仓库的忽略结果代替内层结果。"""
    code_repo, data_repo = repos
    # 先清空内层规则，避免它替外层的错误规则兜底。
    (data_repo / ".gitignore").write_text("", encoding="utf-8")
    sensitive = (*PRIVATE_FILES, "settings.ini")
    for rel in sensitive:
        probe = data_repo / rel
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("synthetic probe\n", encoding="utf-8")
    for repo, rules, prefix in (
        (code_repo, code_rules, "data/"), (data_repo, data_rules, ""),
    ):
        (repo / ".gitignore").write_text(rules, encoding="utf-8")
        for rel in sensitive:
            path = f"{prefix}{rel}"
            result = _git(repo, "check-ignore", "--no-index", "--quiet", "--", path)
            assert result.returncode in (0, 1), result.stderr
            assert result.returncode == 0, f"{repo.name}: {path} 未被 Git 忽略"


def test_private_files_are_gitignored(private_repos) -> None:
    """复制代码仓库规则，以合成双仓验证私有路径实际被 Git 忽略。

    内层使用约定的 settings.ini/private/ 规则，不读取真实数据仓库；
    这验证隔离布局与规则契约，不声称验证用户本地 data/.gitignore。
    """
    root = Path(__file__).resolve().parent.parent
    code_rules = (root / ".gitignore").read_text(encoding="utf-8")
    _assert_private_files_ignored(private_repos, code_rules, "settings.ini\nprivate/\n")
    _, data_repo = private_repos
    for rel in (*DATA_FILES, *(f"{directory}/probe.json" for directory in DATA_DIRS)):
        result = _git(data_repo, "check-ignore", "--no-index", "--quiet", "--", rel)
        assert result.returncode == 1, f"同步路径被误忽略：{rel}: {result.stderr}"


@pytest.mark.parametrize("scope", ["code", "data"])
@pytest.mark.parametrize("rule_kind", ["comment", "negated", "similar_path"])
def test_private_ignore_rejects_misleading_rules(private_repos, scope, rule_kind) -> None:
    """注释、否定和前缀相似路径不能冒充任一仓库的有效隐私规则。"""
    rel = PRIVATE_FILES[0]
    path = f"data/{rel}" if scope == "code" else rel
    misleading = {
        "comment": f"# {path}\n",
        "negated": f"{path}\n!{path}\n",
        "similar_path": f"{path}.bak\n",
    }[rule_kind]
    code_rules = misleading if scope == "code" else "data/\n"
    data_rules = misleading if scope == "data" else "settings.ini\nprivate/\n"
    with pytest.raises(AssertionError, match=f"{scope}: .* 未被 Git 忽略"):
        _assert_private_files_ignored(private_repos, code_rules, data_rules)


def test_outer_ignore_does_not_protect_data_repo(private_repos) -> None:
    """外层 data/ 即使生效，内层缺失规则也必须失败。"""
    with pytest.raises(AssertionError, match=r"data: .* 未被 Git 忽略"):
        _assert_private_files_ignored(private_repos, "data/\n", "")


@pytest.mark.parametrize(("data_rel", "message"), [
    ("data", "msg"),
    (".", "data: auto-sync [skip ci]"),
    ("data with spaces/学习 计划", "同步数据：keep spaces and 中文"),
    ("--data [draft];$HOME", "--message 'quoted' \"double quoted\"; $(echo literal)"),
    ("data/单引号'双引号\"与反斜杠\\", "first line\nsecond line: $HOME & *"),
])
def test_add_and_commit_are_scoped_to_data_dir(data_rel: str, message: str) -> None:
    """完整 argv 不得夹带路径；特殊路径和消息必须各自保留为单个原样参数。"""
    add, commit, push = build_sync_commands(data_rel, message)
    assert add == ["git", "add", "-A", "--", data_rel]
    assert commit == ["git", "commit", "--only", "-m", message, "--", data_rel]
    assert push == ["git", "push"]


@pytest.mark.parametrize(("detail", "expected"), [
    ("git commit -m x: nothing to commit, working tree clean", True),
    ("git commit -m x: nothing added to commit but untracked files present", True),
    ("git commit -m x: fatal: not a git repository (or any of the parent directories)", False),
    ("git commit -m x: error: pathspec 'data/x.json' did not match any file(s)", False),
])
def test_is_nothing_to_commit(detail: str, expected: bool) -> None:
    assert is_nothing_to_commit(detail) is expected


@pytest.mark.parametrize(("output", "expected"), [
    ("Everything up-to-date\n", True),
    ("To github.com:Aspy1/DailyTask.git\n   abc..def  master -> master\n", False),
])
def test_is_up_to_date(output: str, expected: bool) -> None:
    assert is_up_to_date(output) is expected


def test_classify_sync() -> None:
    assert classify_sync(pushed=True) == "pushed"
    assert classify_sync(pushed=False) == "up-to-date"


# ── 真实仓库集成（下面这些必须跑真 git）────────────────────────

def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(repo), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def _init_repo(tmp_path: Path) -> Path:
    """临时仓库 + 本地裸仓库当远端；`data/habits.json` 已提交并推送。"""
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    repo.mkdir()
    _git(tmp_path, "init", "--bare", "-q", str(origin))
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "tester")
    (repo / "data").mkdir()
    (repo / "data" / "habits.json").write_text('{"_version": 1}\n', encoding="utf-8")
    _git(repo, "remote", "add", "origin", str(origin))
    _git(repo, "add", "-A", "--", "data")
    _git(repo, "commit", "-q", "-m", "init")
    _git(repo, "push", "-q", "-u", "origin", "HEAD")
    return repo


def _run_sync(repo: Path) -> tuple[bool, str, str]:
    out: list[tuple[bool, str, str]] = []
    worker = _GitWorker(repo, build_sync_commands("data", "data: auto-sync [skip ci]"))
    worker.done.connect(lambda ok, detail, state: out.append((ok, detail, state)))
    worker.run()
    return out[-1]


def test_sync_does_not_swallow_already_staged_source(qapp, tmp_path) -> None:
    """审查 #2：开发者已 `git add` 的源码不许被同步的提交夹带进去。"""
    repo = _init_repo(tmp_path)
    (repo / "source.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", "--", "source.py")                    # 开发者已暂存源码
    (repo / "data" / "habits.json").write_text('{"_version": 1, "x": 1}\n',
                                               encoding="utf-8")

    ok, detail, _state = _run_sync(repo)
    assert ok, detail

    committed = _git(repo, "show", "--name-only", "--format=", "HEAD").stdout
    assert "source.py" not in committed, f"源码被夹带进同步提交：{committed}"
    staged = _git(repo, "diff", "--cached", "--name-only").stdout
    assert "source.py" in staged, "开发者原有的暂存状态必须保留"


def test_sync_stages_deletion_of_tracked_data(qapp, tmp_path) -> None:
    """审查 #6：删掉一个已跟踪的数据文件，同步必须把"删除"也提交上去。"""
    repo = _init_repo(tmp_path)
    (repo / "data" / "inventory.json").write_text('{"_version": 1, "items": []}\n',
                                                  encoding="utf-8")
    _git(repo, "add", "-A", "--", "data")
    _git(repo, "commit", "-q", "-m", "add inv")
    _git(repo, "push", "-q")

    (repo / "data" / "inventory.json").unlink()             # 用户删了它
    ok, detail, _state = _run_sync(repo)
    assert ok, detail

    tree = _git(repo, "ls-tree", "-r", "--name-only", "origin/master").stdout
    assert "data/inventory.json" not in tree, f"远端还留着已删除的文件：{tree}"


def test_sync_runs_inside_the_data_repo(tmp_path) -> None:
    """⭐ 2026-10-20 拆分后：同步必须在 `data/` **内部**执行（它自己是仓库）。

    如果退回 `GitSync(DATA_DIR.parent, ...)`，`git push` 推的就是**代码仓库** →
    个人数据会被推到**公开**仓库 ✗✗。这条守住那个方向。
    """
    from src.services.git_sync import GitSync, build_sync_commands

    data = tmp_path / "data"
    data.mkdir()
    sync = GitSync(data, data)

    assert sync._data_rel() == ".", "拆分后数据目录就是仓库根"
    add, commit, push = build_sync_commands(sync._data_rel(), "msg")
    assert add == ["git", "add", "-A", "--", "."]
    assert commit[-1] == "."
    assert push == ["git", "push"]
