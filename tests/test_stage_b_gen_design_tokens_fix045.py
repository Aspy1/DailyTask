# ruff: noqa: ANN002, ANN003, ANN201, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-045 generator regressions; pending host verification."""

import json
from pathlib import Path
from typing import Never

import pytest

from scripts import gen_design_tokens as gen


def _document(motion_block=None):
    blocks = [
        f"<!-- TOKENS:{tag}:BEGIN -->\nold {tag}\n<!-- TOKENS:{tag}:END -->"
        for tag in ("colors", "surfaces", "sizes", "spacing", "layout")
    ]
    blocks.append(motion_block if motion_block is not None else
                  "<!-- TOKENS:motion:BEGIN -->\nold motion\n<!-- TOKENS:motion:END -->")
    return "Manual introduction\n" + "\n".join(blocks) + "\nManual conclusion\n"


@pytest.fixture
def token_case(sandbox, monkeypatch):
    data = {
        "colors": {"light": {"bg_panel": "light"}, "dark": {"bg_panel": "dark"}},
        "surfaces": {"panel": "bg_panel"},
        "sizes": dict.fromkeys(gen.SIZE_ORDER, 14),
        "spacing": dict.fromkeys(gen.SPACING_ORDER, 4),
        "motion": {"duration": 100},
    }
    tokens, doc = sandbox / "tokens.json", sandbox / "tokens.md"
    original = _document()
    tokens.write_text(json.dumps(data), encoding="utf-8")
    doc.write_text(original, encoding="utf-8")
    monkeypatch.setattr(gen, "TOKENS_FILE", tokens)
    monkeypatch.setattr(gen, "DOC_FILE", doc)
    return data, tokens, doc, original


@pytest.mark.parametrize(("section", "order", "renderer", "extra"), [
    ("sizes", gen.SIZE_ORDER, gen._size_table, "SIZE_NEW"),
    ("spacing", gen.SPACING_ORDER, gen._spacing_table, "spacing_new"),
])
def test_new_scale_tokens_are_included(section, order, renderer, extra) -> None:
    values = dict.fromkeys(order, 1)
    values[extra + "_z"] = 99
    values[extra + "_a"] = 98
    table = renderer({section: values})
    assert f"| `{extra}_a` | 98 |" in table
    assert f"| `{extra}_z` | 99 |" in table
    assert table.index(f"`{order[-1]}`") < table.index(f"`{extra}_a`")
    assert table.index(f"`{extra}_a`") < table.index(f"`{extra}_z`")


@pytest.mark.parametrize(("section", "missing"), [
    ("sizes", gen.SIZE_ORDER[0]), ("spacing", gen.SPACING_ORDER[0]),
])
def test_missing_required_scale_token_preserves_document(token_case, section, missing) -> None:
    data, tokens, doc, original = token_case
    del data[section][missing]
    tokens.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit) as caught:
        gen.main()
    assert section in str(caught.value)
    assert missing in str(caught.value)
    assert doc.read_text(encoding="utf-8") == original


@pytest.mark.parametrize(("theme", "drop_theme"), [
    ("light", False), ("dark", False), ("light", True), ("dark", True),
])
def test_surface_error_names_role_token_and_theme(token_case, theme, drop_theme) -> None:
    data, _, _, _ = token_case
    if drop_theme:
        del data["colors"][theme]
    else:
        del data["colors"][theme]["bg_panel"]
    with pytest.raises(SystemExit) as caught:
        gen._surface_table(data)
    assert all(value in str(caught.value) for value in ("panel", "bg_panel", theme))


@pytest.mark.parametrize("missing", ["reference", "light", "dark"])
def test_bad_surface_reference_preserves_document(token_case, missing) -> None:
    data, tokens, doc, original = token_case
    if missing == "reference":
        data["surfaces"]["panel"] = "unknown_color"
    else:
        del data["colors"][missing]
    tokens.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit) as caught:
        gen.main()
    assert "panel" in str(caught.value)
    assert ("unknown_color" if missing == "reference" else missing) in str(caught.value)
    assert doc.read_text(encoding="utf-8") == original


@pytest.mark.parametrize("motion_block", [
    "<!-- TOKENS:motion:END -->",
    "<!-- TOKENS:motion:BEGIN -->",
    "<!-- TOKENS:motion:BEGIN -->\n<!-- TOKENS:motion:BEGIN -->\n<!-- TOKENS:motion:END -->",
    "<!-- TOKENS:motion:BEGIN -->\n<!-- TOKENS:motion:END -->\n<!-- TOKENS:motion:END -->",
    "<!-- TOKENS:motion:END -->\n<!-- TOKENS:motion:BEGIN -->",
])
def test_invalid_markers_preserve_document(token_case, motion_block) -> None:
    _, _, doc, _ = token_case
    original = _document(motion_block)
    doc.write_text(original, encoding="utf-8")
    with pytest.raises(SystemExit, match="motion"):
        gen.main()
    assert doc.read_text(encoding="utf-8") == original


def test_replacement_preserves_handwritten_text() -> None:
    original = "before\n<!-- TOKENS:sizes:BEGIN -->old<!-- TOKENS:sizes:END -->\nafter"
    assert gen._replace_between(original, "sizes", "new") == (
        "before\n<!-- TOKENS:sizes:BEGIN -->\nnew\n<!-- TOKENS:sizes:END -->\nafter"
    )


@pytest.mark.parametrize("stage", ["write", "flush", "replace"])
@pytest.mark.parametrize("error", [OSError, KeyboardInterrupt])
def test_atomic_failure_keeps_old_document(token_case, monkeypatch, stage, error) -> None:
    _, _, doc, original = token_case
    before = set(doc.parent.iterdir())
    if stage == "replace":
        def fail_replace(source, target) -> Never:
            assert source.parent == doc.parent
            assert target == doc
            raise error("injected publication failure")
        monkeypatch.setattr(Path, "replace", fail_replace)
    else:
        original_open = gen.tempfile.NamedTemporaryFile

        def open_failing_temp(*args, **kwargs):
            temp = original_open(*args, **kwargs)
            write = temp.write

            def fail(*args) -> Never:
                write("partial")
                raise error("injected publication failure")

            monkeypatch.setattr(temp, stage, fail)
            return temp

        monkeypatch.setattr(gen.tempfile, "NamedTemporaryFile", open_failing_temp)
    with pytest.raises(error, match="injected publication failure"):
        gen.main()
    assert doc.read_text(encoding="utf-8") == original
    assert set(doc.parent.iterdir()) == before


def test_successful_publication_preserves_manual_text(token_case) -> None:
    data, _, doc, original = token_case
    before = set(doc.parent.iterdir())
    gen.main()
    rendered = doc.read_text(encoding="utf-8")
    assert rendered != original
    assert rendered.startswith("Manual introduction\n")
    assert rendered.endswith("\nManual conclusion\n")
    assert gen._size_table(data) in rendered
    assert set(doc.parent.iterdir()) == before
