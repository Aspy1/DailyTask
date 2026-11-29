"""支出/存钱金额校验：正数通过，空/非法/非正数弹提示并返回 None。"""

from src.ui.panels import expense_panel


class _Panel:
    pass


def _read(monkeypatch, value: str) -> float | None:
    monkeypatch.setattr(expense_panel.QMessageBox, "warning",
                        staticmethod(lambda *args, **kwargs: None))
    return expense_panel.ExpensePanel._read_positive_amount(_Panel(), value)


def test_positive_amount_passes(monkeypatch) -> None:
    assert _read(monkeypatch, " 12.5 ") == 12.5


def test_empty_invalid_and_nonpositive_return_none(monkeypatch) -> None:
    for value in ("", "   ", "abc", "0", "-1"):
        assert _read(monkeypatch, value) is None
