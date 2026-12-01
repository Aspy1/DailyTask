# ruff: noqa: B905
"""UI 样式耦合守卫：**禁止用按钮文案判断样式**（脆弱耦合）。

为什么：文案会随措辞改动与 i18n 迁移而变，用文案判断会让高亮**静默失效**
（改文案的人不会知道有段样式逻辑依赖它）。2026-10-16 实测到的两种表现：

- `task_panel` 用 `txt in ("添加", "记一笔", "开始", "保存", "打开")` 判断强调色 ——
  该面板一个按钮都不匹配，整段是**死代码**；
- `expense_panel` 把次级按钮"记一笔"也列进了强调色名单 → 换主题时它被翻成强调色，
  与创建时的样式不一致（设计上它是"存钱行"的次级按钮）。

正确做法：创建时用 `theme.mark_accent_button(btn)` 打属性，刷新时用
`theme.is_accent_button(btn)` 判断；菜单结果用 `add_action(..., callback)` 或
`action.data()`，不要比较 `chosen.text()`。
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "src" / "ui"


def _iter_trees() -> Iterator[tuple[Path, ast.AST]]:
    for f in sorted(UI.rglob("*.py")):
        if "__pycache__" in f.parts:
            continue
        yield f, ast.parse(f.read_text(encoding="utf-8"))


def _is_tr_call(node: ast.AST) -> bool:
    """只识别直接 tr(...) 语法；不解析属性、导入别名或局部同名绑定。"""
    return isinstance(node, ast.Call) and getattr(node.func, "id", None) == "tr"


_TEXT_RECEIVER_TYPES = frozenset({
    "QAbstractButton", "QPushButton", "QToolButton", "QCheckBox", "QRadioButton",
    "QCommandLinkButton", "QAction",
})


def _qt_receiver_kind(node: ast.AST | None) -> str:
    name = getattr(node, "id", None) if isinstance(node, ast.Name) else getattr(node, "attr", None)
    if name in _TEXT_RECEIVER_TYPES:
        return "receiver"
    return "menu" if name == "QMenu" else ""


def _text_value_kind(node: ast.AST | None, bindings: dict[str, str]) -> str:
    """仅推导显式 Qt 来源、文案和简单别名，不猜测变量名或任意 text()。"""
    if isinstance(node, (ast.Name, ast.Attribute)):
        key = ast.unparse(node)
        if key in bindings:
            return bindings[key]
        if isinstance(node, ast.Attribute) and node.attr == "text" \
                and _text_value_kind(node.value, bindings) == "receiver":
            return "getter"
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return "caption"
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)) and node.elts \
            and all(_text_value_kind(item, bindings) == "caption" for item in node.elts):
        return "captions"
    if isinstance(node, ast.Call):
        if _is_tr_call(node):
            return "caption"
        if not node.args and not node.keywords \
                and _text_value_kind(node.func, bindings) == "getter":
            return "text"
        kind = _qt_receiver_kind(node.func)
        if kind:
            return kind
        if isinstance(node.func, ast.Attribute):
            if node.func.attr in {"findChild", "findChildren"} and node.args \
                    and _qt_receiver_kind(node.args[0]) == "receiver":
                return "receivers" if node.func.attr == "findChildren" else "receiver"
            if node.func.attr in {"exec", "exec_", "addAction", "activeAction"} \
                    and _text_value_kind(node.func.value, bindings) == "menu":
                return "receiver"
    return ""


def _is_text_call(node: ast.AST, bindings: dict[str, str] | None = None) -> bool:
    """只认已知按钮/动作的零参数文本 getter，支持简单方法别名。"""
    return (isinstance(node, ast.Call) and not node.args and not node.keywords
            and _text_value_kind(node.func, bindings or {}) == "getter")


class _TextComparisonVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.bindings: dict[str, str] = {}
        self.hits: list[tuple[int, str]] = []

    def _bind(self, target: ast.AST, kind: str) -> None:
        if isinstance(target, (ast.Name, ast.Attribute)):
            self.bindings[ast.unparse(target)] = kind
        elif isinstance(target, (ast.Tuple, ast.List)):
            for item in target.elts:
                self._bind(item, "")

    def visit_Assign(self, node: ast.Assign) -> None:
        self.generic_visit(node)
        kind = _text_value_kind(node.value, self.bindings)
        for target in node.targets:
            self._bind(target, kind)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.generic_visit(node)
        kind = _text_value_kind(node.value, self.bindings) or _qt_receiver_kind(node.annotation)
        self._bind(node.target, kind)

    def visit_For(self, node: ast.For) -> None:
        self.visit(node.iter)
        kind = "receiver" if _text_value_kind(node.iter, self.bindings) == "receivers" else ""
        self._bind(node.target, kind)
        for statement in node.body + node.orelse:
            self.visit(statement)

    def _visit_scope(self, node: ast.AST) -> None:
        outer = self.bindings
        self.bindings = outer.copy()
        # 局部赋值和未标注的参数不得继承外层同名对象的类型。
        for child in ast.walk(node):
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                self._bind(child, "")
        args = getattr(node, "args", None)
        if args is not None:
            parameters = args.posonlyargs + args.args + args.kwonlyargs
            parameters += [arg for arg in (args.vararg, args.kwarg) if arg is not None]
            for arg in parameters:
                self.bindings[arg.arg] = _qt_receiver_kind(arg.annotation)
        self.generic_visit(node)
        self.bindings = outer

    visit_FunctionDef = _visit_scope
    visit_AsyncFunctionDef = _visit_scope
    visit_Lambda = _visit_scope
    visit_ClassDef = _visit_scope

    def visit_Compare(self, node: ast.Compare) -> None:
        operands = [node.left, *node.comparators]
        for left, operator, right in zip(operands, node.ops, node.comparators):
            kinds = (_text_value_kind(left, self.bindings),
                     _text_value_kind(right, self.bindings))
            equality = isinstance(operator, (ast.Eq, ast.NotEq)) and kinds in {
                ("text", "caption"), ("caption", "text"),
            }
            membership = isinstance(operator, (ast.In, ast.NotIn)) \
                and kinds == ("text", "captions")
            if equality or membership:
                self.hits.append((node.lineno, "button/action text compared with caption"))
                break
        self.generic_visit(node)


def _offenders() -> list[str]:
    """只扫代码；类型信息限于显式 Qt 上下文和简单别名，不做完整数据流分析。"""
    hits = []
    for f, tree in _iter_trees():
        visitor = _TextComparisonVisitor()
        visitor.visit(tree)
        rel = f.relative_to(ROOT).as_posix()
        hits.extend(f"{rel}:{line} {message}" for line, message in visitor.hits)
    return hits


def test_no_style_decided_by_button_text() -> None:
    assert _offenders() == []


@pytest.mark.parametrize(("source", "expected"), [
    ("if txt in ('save',):\n    pass", False),
    ("if label == tr('save'):\n    pass", False),
    ("button = QPushButton()\ntxt = button.text()\nif txt in ('save',):\n    pass", True),
    ("button = QPushButton()\ncaption = button.text()\nif caption in ('save',):\n    pass", True),
    ("button = QPushButton()\ncaption = button.text()\nif caption not in ('save',):\n    pass", True),
    ("button = QPushButton()\ncaption = button.text()\nalias = caption\nalias == 'save'", True),
    ("for button in self.findChildren(QPushButton):\n    button.text() in ('save',)", True),
    ("for button in self.findChildren(QLabel):\n    button.text() in ('save',)", False),
    ("txt = document.text()\ntxt in ('save',)", False),
    ("button = QPushButton()\ntxt = button.text()\ntxt = 'other'\ntxt in ('save',)", False),
])
def test_offenders_detects_synthetic_violation_and_allows_valid_comparison(
        monkeypatch, source: str, expected: bool) -> None:
    path = ROOT / "synthetic_ui.py"
    tree = ast.parse(source)
    monkeypatch.setitem(globals(), "_iter_trees", lambda: iter([(path, tree)]))

    hits = _offenders()
    assert bool(hits) is expected
    if expected:
        comparison = next(node for node in ast.walk(tree) if isinstance(node, ast.Compare))
        assert hits == [f"synthetic_ui.py:{comparison.lineno} button/action text compared with caption"]


@pytest.mark.parametrize(("source", "expected"), [
    ("QPushButton().text()", True),
    ("QtWidgets.QToolButton().text()", True),
    ("QAction().text()", True),
    ("QPushButton().text('save')", False),
    ("QPushButton().text(key='save')", False),
    ("QPushButton().text(*args)", False),
    ("QPushButton().text(**kwargs)", False),
    ("QLabel().text()", False),
    ("QLineEdit().text()", False),
    ("business.text('save')", False),
    ("business.text()", False),
    ("button.text()", False),
    ("QPushButton().text", False),
])
def test_is_text_call_requires_zero_arguments_and_known_receiver(
        source: str, expected: bool) -> None:
    assert _is_text_call(ast.parse(source, mode="eval").body) is expected


@pytest.mark.parametrize(("source", "expected"), [
    ("button = QPushButton()\nbutton.text() == tr('save')", True),
    ("self.button = QPushButton()\nself.button.text() == tr('save')", True),
    ("button: QPushButton\nbutton.text() == tr('save')", True),
    ("def check(action: QAction):\n    action.text() == tr('save')", True),
    ("button = QPushButton()\nalias = button\nalias.text() == tr('save')", True),
    ("button = QPushButton()\nread = button.text\nread() == tr('save')", True),
    ("button = QPushButton()\nread = button.text\nalias = read\nalias() == tr('save')", True),
    ("menu = QMenu()\nchosen = menu.exec()\nchosen.text() == tr('save')", True),
    ("menu = QMenu()\naction = menu.addAction('save')\naction.text() == tr('save')", True),
    ("button = QPushButton()\nbutton.text('save') == tr('save')", False),
    ("button = QPushButton()\nread = button.text\nread(key='save') == tr('save')", False),
    ("document = Document()\ndocument.text('save') == tr('save')", False),
    ("document = Document()\nread = document.text\nread() == tr('save')", False),
    ("button = BusinessObject()\nbutton.text() == tr('save')", False),
    ("label = QLabel()\nlabel.text() == tr('save')", False),
    ("button = QPushButton()\nbutton = BusinessObject()\nbutton.text() == tr('save')", False),
    ("button = QPushButton()\nread = button.text\nread = lookup\nread() == tr('save')", False),
    ("button = QPushButton()\ndef check(button):\n    button.text() == tr('save')", False),
    ("def build():\n    button = QPushButton()\nbutton.text() == tr('save')", False),
])
def test_text_comparisons_use_receiver_context_and_simple_aliases(
        monkeypatch, source: str, expected: bool) -> None:
    path = ROOT / "synthetic_ui.py"
    tree = ast.parse(source)
    monkeypatch.setitem(globals(), "_iter_trees", lambda: iter([(path, tree)]))

    hits = _offenders()
    assert bool(hits) is expected
    if expected:
        comparison = next(node for node in ast.walk(tree) if isinstance(node, ast.Compare))
        assert hits == [f"synthetic_ui.py:{comparison.lineno} button/action text compared with caption"]


@pytest.mark.parametrize("value", ["button.text()", "txt", "caption"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("caption", ["tr('save')", "'保存'"])
@pytest.mark.parametrize("operator", ["==", "!=", "<", "<=", ">", ">=", "is", "is not"])
def test_caption_equality_is_symmetric_and_independent_of_variable_name(
        monkeypatch, value: str, reverse: bool, caption: str, operator: str) -> None:
    left, right = (caption, value) if reverse else (value, caption)
    source = ("button = QPushButton()\ntxt = button.text()\ncaption = txt\n"
              f"{left} {operator} {right}")
    tree = ast.parse(source)
    monkeypatch.setitem(globals(), "_iter_trees",
                        lambda: iter([(ROOT / "synthetic_ui.py", tree)]))

    expected = (["synthetic_ui.py:4 button/action text compared with caption"]
                if operator in {"==", "!="} else [])
    assert _offenders() == expected


@pytest.mark.parametrize(("expression", "expected"), [
    ("button.text() in ('save',)", True),
    ("button.text() not in [tr('save'), '保存']", True),
    ("button.text() in {tr('save'), '保存'}", True),
    ("button.text() == expected_caption", True),
    ("button.text() in expected_captions", True),
    ("expected_caption != button.text()", True),
    ("0 < button.text() == tr('save')", True),
    ("tr('save') == button.text() == 'save'", True),
    ("button.text() < other == tr('save')", False),
    ("button.text() == other < tr('save')", False),
    ("tr('save') == other < button.text()", False),
    ("('save',) in button.text()", False),
    ("button.text() in tr('save')", False),
    ("button.text() in ()", False),
    ("button.text() in ('save', 1)", False),
    ("button.text() == other", False),
    ("button.text() == other_button.text()", False),
])
def test_caption_comparisons_pair_each_operator_with_adjacent_operands(
        monkeypatch, expression: str, expected: bool) -> None:
    tree = ast.parse("button = QPushButton()\nother_button = QPushButton()\n"
                     "expected_caption = tr('save')\nexpected_captions = ('save',)\n"
                     + expression)
    monkeypatch.setitem(globals(), "_iter_trees",
                        lambda: iter([(ROOT / "synthetic_ui.py", tree)]))

    hits = _offenders()
    assert hits == (["synthetic_ui.py:5 button/action text compared with caption"]
                    if expected else [])


@pytest.mark.parametrize(("source", "expected"), [
    ("tr('save')", True),
    ("tr(key='save')", True),
    ("tr", False),
    ("'tr(save)'", False),
    ("i18n.tr('save')", False),
    ("translate('save')", False),
])
def test_is_tr_call_has_a_direct_call_syntax_boundary(source: str, expected: bool) -> None:
    assert _is_tr_call(ast.parse(source, mode="eval").body) is expected


def test_is_tr_call_does_not_resolve_a_local_name_binding() -> None:
    tree = ast.parse("def tr(value):\n    return value\ntr('business')")
    assert _is_tr_call(tree.body[-1].value) is True


def test_accent_helpers_exist_and_default_false(qapp) -> None:
    """强调标记独立于文案，只影响目标按钮，并可由控件生命周期回收。"""
    from PySide6.QtWidgets import QPushButton, QWidget

    from src.ui.styles.theme import is_accent_button, mark_accent_button

    parent = QWidget()
    unmarked = QPushButton("普通按钮", parent)
    marked = QPushButton("原始文案", parent)
    try:
        assert is_accent_button(unmarked) is False
        assert is_accent_button(marked) is False
        mark_accent_button(marked)
        mark_accent_button(marked)
        marked.setText("修改后的文案")
        assert is_accent_button(marked) is True
        assert is_accent_button(unmarked) is False
    finally:
        parent.deleteLater()
        qapp.processEvents()


def test_expense_add_button_is_accent_and_save_is_not(qapp, tmp_path) -> None:
    """记账面板：只有「添加」是主按钮；「记一笔」保持次级（存钱行方案 1）。

    回归：此前按文案判断高亮，把「记一笔」也列进了强调色名单 →
    换主题时它被翻成强调色，与创建时的次级样式不一致。
    """
    from PySide6.QtWidgets import QPushButton

    from src.i18n.loader import tr
    from src.services.data_manager import DataManager
    from src.ui.panels.expense_panel import ExpensePanel
    from src.ui.styles.theme import get_colors, is_accent_button

    panel = ExpensePanel(DataManager(tmp_path))
    panel.refresh_theme()

    marked = [b for b in panel.findChildren(QPushButton) if is_accent_button(b)]
    assert len(marked) == 1, [b.text() for b in marked]
    assert marked[0].text() == tr("panel.expense.btn_add")

    save = next(b for b in panel.findChildren(QPushButton)
                if b.text() == tr("panel.expense.btn_record_saving"))
    assert is_accent_button(save) is False
    assert get_colors()["accent"] not in save.styleSheet()
