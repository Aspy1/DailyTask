"""设计令牌的 QColor 解析（从 `theme.py` 分出：单文件 ≤800 行，Q-A1）。

`theme.py` 重新导出 `qcolor` / `rgba`，所以既有 import 路径不变。
"""

import math
import re

from PySide6.QtGui import QColor


def _qcolor_from_hash(css: str, alpha: float | None) -> QColor:
    """`#rrggbb` / `#rrggbbaa`（**CSS 语义：alpha 在后**）。

    ⚠ Qt 的 `QColor` 把 8 位 hex 按 `#AARRGGBB` 读，而 QSS 按 CSS 的 `#RRGGBBAA` 读 ——
    同一串颜色两种含义，混用会**静默画错色**（实测 `QColor("#d6454512")` →
    `rgba(69,69,18,214)`，一个橄榄绿）。这里统一按 CSS 语义解释。
    """
    if len(css) == 9:
        css = "#" + css[7:9] + css[1:7]
    color = QColor(css)
    if alpha is not None:
        color.setAlphaF(alpha)
    return color


def _parse_color_component(value: str | float, maximum: float) -> float:
    """Parse a finite numeric component; percentage syntax is unsupported."""
    if isinstance(value, str) and "%" in value:
        raise ValueError("Percentage color components are not supported")
    number = float(value)
    if not math.isfinite(number) or not 0 <= number <= maximum:
        raise ValueError(f"Color component must be finite and within 0..{maximum}: {value!r}")
    return number


def _qcolor_from_rgb(css: str, alpha: float | None) -> QColor:
    """Parse numeric comma-separated rgb/rgba; invalid input raises ValueError."""
    match = re.fullmatch(r"(rgb|rgba)\(([^()]*)\)", css, re.IGNORECASE)
    if match is None:
        raise ValueError(f"Invalid rgb/rgba color syntax: {css!r}")
    parts = [p.strip() for p in match.group(2).split(",")]
    expected = 4 if match.group(1).lower() == "rgba" else 3
    if len(parts) != expected:
        raise ValueError(f"Expected {expected} color components: {css!r}")
    r, g, b = (int(_parse_color_component(p, 255)) for p in parts[:3])
    a = _parse_color_component(parts[3], 1.0) if expected == 4 else 1.0
    color = QColor(r, g, b, int(a * 255))
    if alpha is not None:
        color.setAlphaF(_parse_color_component(alpha, 1.0))
    return color


def qcolor(css: str, alpha: float | None = None) -> QColor:
    """token 色值 → QColor（`#rrggbb` / `#rrggbbaa` / `rgba(...)`）。

    自绘控件族（输入/按钮/卡片）都要把令牌值交给 QPainter，`QColor("#rrggbb")`
    能直接吃，但 `rgba(...)` 不行 —— 所以统一在这里解析。
    alpha（0..1）覆盖所有格式的透明度，包括命名色和透明哨兵；
    无效颜色及不支持的百分数语法明确抛出 ValueError。
    """
    css = css.strip().lower()
    if css.startswith("#"):
        color = _qcolor_from_hash(css, None)
    elif css.startswith("rgb"):
        color = _qcolor_from_rgb(css, None)
    elif css in ("transparent", "none", ""):
        color = QColor(0, 0, 0, 0)
    else:
        color = QColor(css)
    if not color.isValid():
        raise ValueError(f"Invalid color: {css!r}")
    if alpha is not None:
        color.setAlphaF(_parse_color_component(alpha, 1.0))
    return color


def rgba(color: str, alpha: float) -> str:
    """把 `#RRGGBB` 加透明度 → `rgba(r, g, b, a)`。

    ⚠ 别写 `f"{color}18"`：Qt 的 QSS 把 8 位十六进制当 **AARRGGBB**（不是 RRGGBBAA），
    于是 `#B93B3B18` 被解释成"透明橄榄色"而不是"浅红"（审查 U4）。
    """
    col = qcolor(color)
    return (f"rgba({col.red()}, {col.green()}, {col.blue()}, "
            f"{max(0.0, min(1.0, alpha)):.3f})")
