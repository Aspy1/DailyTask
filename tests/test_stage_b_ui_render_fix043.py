# ruff: noqa: ANN201, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-043 screenshot regressions; pending host verification."""

from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def make_renderer(sandbox, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from scripts.ui_render import _Renderer

    def build():
        renderer = object.__new__(_Renderer)
        renderer.out = sandbox
        renderer.shots = 0
        renderer.settle = Mock()
        renderer.mw = Mock()
        return renderer

    return build


@pytest.mark.parametrize("is_null,saved", [(True, True), (False, False)])
def test_capture_rejects_empty_pixmap_or_failed_save(make_renderer, is_null, saved) -> None:
    renderer = make_renderer()
    pixmap = renderer.mw.grab.return_value
    pixmap.isNull.return_value = is_null
    pixmap.save.return_value = saved

    with pytest.raises(RuntimeError) as failure:
        renderer.capture("failed-scene")

    assert "failed-scene" in str(failure.value)
    assert str(renderer.out / "failed-scene.png") in str(failure.value)
    assert renderer.shots == 0
    assert list(renderer.out.glob("manifest-*.txt")) == []
    assert pixmap.save.call_count == (0 if is_null else 1)


def test_capture_rejects_existing_name_without_overwriting(make_renderer) -> None:
    renderer = make_renderer()
    target = renderer.out / "existing.png"
    target.write_bytes(b"previous screenshot")

    with pytest.raises(ValueError) as failure:
        renderer.capture("existing")

    assert str(target) in str(failure.value)
    assert target.read_bytes() == b"previous screenshot"
    assert renderer.shots == 0
    renderer.mw.grab.assert_not_called()


def test_capture_rejects_name_outside_output_directory(make_renderer) -> None:
    renderer = make_renderer()

    with pytest.raises(ValueError):
        renderer.capture("../outside")

    assert renderer.shots == 0
    renderer.mw.grab.assert_not_called()


def _save_pixmap(path) -> bool:
    Path(path).write_bytes(b"saved screenshot")
    return True


def test_capture_counts_successes_and_keeps_one_manifest_per_renderer(make_renderer) -> None:
    first, second = make_renderer(), make_renderer()
    for renderer in (first, second):
        pixmap = renderer.mw.grab.return_value
        pixmap.isNull.return_value = False
        pixmap.save.side_effect = _save_pixmap

    first.capture("first")
    first.capture("first-extra")
    second.capture("second")

    assert (first.shots, second.shots) == (2, 1)
    manifests = sorted(path.read_text(encoding="utf-8")
                       for path in first.out.glob("manifest-*.txt"))
    assert manifests == ["first.png\nfirst-extra.png\n", "second.png\n"]
    assert sorted(path.name for path in first.out.glob("*.png")) == [
        "first-extra.png", "first.png", "second.png",
    ]


def test_capture_reports_manifest_write_failure_without_counting(make_renderer) -> None:
    renderer = make_renderer()
    renderer._manifest_path = renderer.out / "missing" / "manifest.txt"
    pixmap = renderer.mw.grab.return_value
    pixmap.isNull.return_value = False
    pixmap.save.side_effect = _save_pixmap

    with pytest.raises(OSError):
        renderer.capture("unrecorded")

    assert renderer.shots == 0
    assert (renderer.out / "unrecorded.png").read_bytes() == b"saved screenshot"
