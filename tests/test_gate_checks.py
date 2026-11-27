"""门禁探测器纯函数自检；不导入 Qt，不运行应用，不访问用户数据。"""

import ast

from scripts import check_architecture as architecture
from scripts import check_data_writes as writes
from scripts import quality_ast


def test_architecture_rejects_unparseable_source() -> None:
    issues = architecture.redline_violations({"src/broken.py": "def broken(:"})
    assert any("src/broken.py:1" in issue for issue in issues)
    assert any("SINGLE_INSTANCE_KEY" in issue for issue in issues)
    assert any("_flash_timer" in issue for issue in issues)


def test_architecture_tracks_annotated_definitions_without_counting_strings() -> None:
    tree = ast.parse('KEY: str = "value"\nobj.KEY = "other"\nnote = "KEY = 3"\n# KEY = 4')
    assert [node.lineno for node in architecture.definitions(tree, "KEY")] == [1, 2]
    assert architecture.definitions(tree, "missing") == []


def test_flash_requires_each_runtime_operation() -> None:
    source = ("self._flash_timer = QTimer(self)\n"
              "self._flash_timer.timeout.connect(self.tick)\n"
              "self._flash_timer.start(INTERVAL)\n"
              "self._flash_timer.stop()")
    assert architecture.flash_violations(ast.parse(source)) == []
    for line, operation in ((1, "connect"), (2, "start"), (3, "stop")):
        lines = source.splitlines()
        del lines[line]
        issues = architecture.flash_violations(ast.parse("\n".join(lines)))
        assert len(issues) == 1
        assert operation in issues[0]


def test_magic_candidates_include_keywords_but_exclude_other_calls() -> None:
    source = "widget.resize(width=320, height=240)\nlogger.info(99)\ntimer.start(False)"
    assert architecture.magic_number_findings(source) == [(1, "widget.resize", [320, 240])]


def test_data_paths_propagate_to_fixed_point_and_keep_exact_owners() -> None:
    source = 'target = alias\nalias = DATA_DIR / "tasks.json"\ntarget.write_text("{}");'
    findings = writes.scan_source(source, "src/ui/probe.py")
    assert len(findings) == 1
    assert findings[0]["line"] == 3
    assert writes.scan_source(source, "src/models/base.py") == []
    assert len(writes.scan_source(source, "src/ui/base.py")) == 1


def test_open_modes_distinguish_reads_and_updates() -> None:
    for mode in ("w", "a", "x", "r+", "wb", "a+b"):
        source = f'open("data/tasks.json", {mode!r})'
        assert len(writes.scan_source(source, "scripts/probe.py")) == 1
    for mode in ("r", "rb"):
        source = f'open("data/tasks.json", {mode!r})'
        assert writes.scan_source(source, "scripts/probe.py") == []


def test_data_write_fingerprint_ignores_line_offsets_but_counts_duplicates() -> None:
    source = 'def save():\n    Path("data/tasks.json").write_text("{}")'
    first = writes.scan_source(source, "scripts/probe.py")[0]
    moved = writes.scan_source("\n\n" + source, "scripts/probe.py")[0]
    assert first["key"] == moved["key"]
    assert first["line"] + 2 == moved["line"]
    assert writes.new_findings([first], {first["key"]: 1}) == []
    assert len(writes.new_findings([first, moved], {first["key"]: 1})) == 1
    assert len(writes.new_findings([first], {})) == 1


def test_data_paths_require_both_data_and_json_markers() -> None:
    for path in ("docs/tasks.json", "data/tasks.txt", "metadata/tasks.json"):
        source = f'Path({path!r}).write_text("value")'
        assert writes.scan_source(source, "scripts/probe.py") == []
    source = 'Path(r"data\\tasks.json").write_bytes(b"{}")'
    assert len(writes.scan_source(source, "scripts/probe.py")) == 1


def test_id_detection_reports_sorted_unique_source_lines() -> None:
    source = ('task_id = (len(tasks) + 1, 1 + len(tasks))\n'
              'count = len(tasks) + 1\n'
              'payload = {"id": len(tasks) + 1}')
    assert quality_ast.id_generation_lines(source) == [1, 3]


def test_id_returns_stop_at_nested_function_boundaries() -> None:
    source = ("def next_id():\n"
              "    def count():\n"
              "        return len(items) + 1\n"
              "    return count()")
    assert quality_ast.id_generation_lines(source) == []
    assert quality_ast.id_generation_lines("async def next_id():\n    return 1 + len(items)") == [2]


def test_id_detector_rejects_non_integer_increments_and_count_keywords() -> None:
    for source in ("task_id = len(items) + 1.0", "task_id = len(items) + True",
                   "task_id = len(items) - 1", "create(count=len(items) + 1)"):
        assert quality_ast.id_generation_lines(source) == []
    assert quality_ast.id_generation_lines("create(task_id=1 + len(items))") == [1]


def test_id_dictionary_only_inherits_the_matching_value_context() -> None:
    source = 'record = {"id": 7, "stats": {"count": len(items) + 1}}'
    assert quality_ast.id_generation_lines(source) == []
    source = 'record = {"id": {"part": len(items) + 1}}'
    assert quality_ast.id_generation_lines(source) == [1]
