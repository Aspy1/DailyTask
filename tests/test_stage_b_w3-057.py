"""w3-057 color parsing regressions; execution requires host pytest/PySide6."""

import json
from pathlib import Path

import pytest

from src.ui.styles.color import _qcolor_from_rgb, qcolor


@pytest.mark.parametrize(
    ("css", "expected"),
    [
        ("rgb(11, 22, 33)", (11, 22, 33, 255)),
        ("rgba(11, 22, 33, 0.5)", (11, 22, 33, 127)),
        ("rgb(11.9, 22.1, 33.8)", (11, 22, 33, 255)),
        ("rgba(0, 255, 0, 0)", (0, 255, 0, 0)),
    ],
)
def test_numeric_rgb_values_preserve_existing_conversion(css, expected) -> None:
    assert _qcolor_from_rgb(css, None).getRgb() == expected


@pytest.mark.parametrize(
    "css",
    [
        "rgb1,2,3)",
        "rgb(1,2,3",
        "rgb((1,2,3))",
        "rgb(1,2,3)extra",
        "rgb(1,2)",
        "rgb(1,2,3,0.5)",
        "rgba(1,2,3)",
        "rgba(1,2,3,0.5,1)",
        "rgb(,2,3)",
        "rgb(red,2,3)",
        "rgb()",
    ],
)
def test_rgb_syntax_errors_raise_value_error(css) -> None:
    with pytest.raises(ValueError):
        _qcolor_from_rgb(css, None)


@pytest.mark.parametrize(
    "css",
    [
        "rgb(-1,2,3)",
        "rgb(-0.1,2,3)",
        "rgb(256,2,3)",
        "rgb(255.9,2,3)",
        "rgb(1,NaN,3)",
        "rgb(1,2,Infinity)",
        "rgb(-Infinity,2,3)",
        "rgba(1,2,3,-0.1)",
        "rgba(1,2,3,1.1)",
        "rgba(1,2,3,NaN)",
        "rgba(1,2,3,Infinity)",
    ],
)
def test_rgb_channels_are_finite_and_in_range(css) -> None:
    with pytest.raises(ValueError, match=r"finite|range|within"):
        _qcolor_from_rgb(css, None)


@pytest.mark.parametrize("css", ["rgb(50%,0%,0%)", "rgba(1,2,3,50%)"])
def test_unsupported_percentages_report_a_clear_error(css) -> None:
    with pytest.raises(ValueError, match=r"[Pp]ercentage"):
        qcolor(css)


@pytest.mark.parametrize("alpha", [-0.1, 1.1, float("nan"), float("inf")])
def test_direct_rgb_alpha_override_is_validated(alpha) -> None:
    with pytest.raises(ValueError, match=r"finite|range|within"):
        _qcolor_from_rgb("rgb(11,22,33)", alpha)


def test_alpha_override_does_not_hide_an_invalid_embedded_alpha() -> None:
    with pytest.raises(ValueError, match=r"finite|range|within"):
        _qcolor_from_rgb("rgba(11,22,33,NaN)", 0.5)


@pytest.mark.parametrize(
    ("css", "equivalent"),
    [
        ("#0b1621", "#0b1621"),
        ("#0b162180", "#0b1621"),
        ("rgb(11,22,33)", "#0b1621"),
        ("rgba(11,22,33,0.9)", "#0b1621"),
        ("RGB(11,22,33)", "#0b1621"),
        ("RGBA(11,22,33,0.9)", "#0b1621"),
        ("red", "#ff0000"),
        ("transparent", "#000000"),
        ("TrAnSpArEnT", "#000000"),
        ("none", "#000000"),
        ("", "#000000"),
    ],
)
@pytest.mark.parametrize("alpha", [0.0, 0.5, 1.0])
def test_alpha_override_is_consistent_for_every_supported_format(css, equivalent, alpha) -> None:
    color = qcolor(css, alpha)
    assert color.isValid()
    assert color.getRgb() == qcolor(equivalent, alpha).getRgb()
    assert color.alphaF() == pytest.approx(alpha, abs=1 / 65535)


@pytest.mark.parametrize("css", ["#0b1621", "rgb(11,22,33)", "red", "transparent", ""])
@pytest.mark.parametrize("alpha", [-0.1, 1.1, float("nan"), float("inf")])
def test_invalid_alpha_overrides_are_rejected_for_every_format(css, alpha) -> None:
    with pytest.raises(ValueError, match=r"finite|range|within"):
        qcolor(css, alpha)


@pytest.mark.parametrize("css", ["#gggggg", "#12", "not-a-color", "RGB(1,2)"])
def test_invalid_colors_are_distinct_from_transparent(css) -> None:
    with pytest.raises(ValueError):
        qcolor(css)


@pytest.mark.parametrize("css", ["transparent", "none", "", "NONE"])
def test_transparent_sentinels_remain_transparent_without_override(css) -> None:
    color = qcolor(css)
    assert color.isValid()
    assert color.getRgb() == (0, 0, 0, 0)


def test_css_hex_alpha_and_named_colors_keep_their_existing_meaning() -> None:
    assert qcolor("#0b162180").getRgb() == (11, 22, 33, 128)
    assert qcolor("red").getRgb() == (255, 0, 0, 255)
    assert qcolor(" RGB(11,22,33) ").getRgb() == (11, 22, 33, 255)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_current_design_color_tokens_still_parse(mode) -> None:
    path = Path(__file__).resolve().parents[1] / "design" / "tokens.json"
    tokens = json.loads(path.read_text(encoding="utf-8"))
    values = [value for value in tokens["colors"][mode].values() if isinstance(value, str)]
    assert values
    for value in values:
        assert qcolor(value).isValid(), value
