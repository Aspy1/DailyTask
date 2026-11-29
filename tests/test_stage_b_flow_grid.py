# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-018 / A05-0014 (host verification required)."""

import pytest

from src.ui.widgets.flow_grid import FlowGrid


@pytest.mark.parametrize("min_item_width", [0, -1, -210])
def test_flow_grid_rejects_non_positive_minimum(qapp, min_item_width) -> None:
    with pytest.raises(ValueError, match="min_item_width"):
        FlowGrid(min_item_width=min_item_width)


@pytest.mark.parametrize("spacing", [-1, -210])
def test_flow_grid_rejects_negative_spacing_without_changing_layout(qapp, spacing) -> None:
    grid = FlowGrid(min_item_width=210)
    original = grid._metrics(630)
    with pytest.raises(ValueError, match="spacing"):
        grid.setSpacing(spacing)
    assert grid._metrics(630) == original


def test_flow_grid_accepts_zero_spacing_and_narrow_width(qapp) -> None:
    grid = FlowGrid(min_item_width=210)
    grid.setSpacing(0)
    assert grid._metrics(630) == (3, 210)
    assert grid._metrics(0) == (1, 210)
