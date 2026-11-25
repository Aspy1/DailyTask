"""「近期安排」的新增 / 编辑弹窗。

只收两样东西：**做什么**（标题）和**备注**（买什么 / 背到哪一课）。
排序不走弹窗（在面板上拖动），所以这里故意没有"序号"字段。
"""

from PySide6.QtWidgets import QLabel, QWidget

from src.i18n.loader import tr
from src.ui.styles.theme import FIELD_H
from src.ui.widgets.dialog_shell import DialogShell, action_row, form_row
from src.ui.widgets.rounded_input import RoundedLineEdit


def _confirm_routine(dlg, title, hint) -> None:
    """「保存」动作：标题为空就提示并留在弹窗里（复盘 331）。

    旧实现先关窗再校验，空标题只会静默什么都不发生 —— 用户不知道是没保存还是没响应。
    """
    if title.text().strip():
        dlg.accept()
        return
    hint.setText(tr("panel.routine.msg_title_required"))
    hint.show()
    title.setFocus()


def ask_routine(parent: QWidget, item: dict | None = None) -> tuple[str, str] | None:
    """弹窗收集 `(标题, 备注)`；取消 → `None`。标题为空时由保存动作拦住，不关窗。"""
    title_key = ("panel.routine.dialog_title_edit" if item
                 else "panel.routine.dialog_title_add")
    dlg = DialogShell(parent, tr(title_key), min_width=380, buttons=False)
    title = RoundedLineEdit(item.get("title", "") if item else "")
    title.setPlaceholderText(tr("panel.routine.placeholder_title"))
    note = RoundedLineEdit(item.get("note", "") if item else "")
    note.setPlaceholderText(tr("panel.routine.placeholder_note"))
    for field in (title, note):
        field.setFixedHeight(FIELD_H)
    dlg.body.addWidget(form_row(tr("panel.routine.label_title"), title))
    dlg.body.addWidget(form_row(tr("panel.routine.label_note"), note))
    hint = QLabel("")
    hint.setWordWrap(True)
    hint.hide()
    dlg.body.addWidget(hint)
    dlg.body.addStretch()
    dlg.add_action_row(action_row(
        tr("widget.dialog.btn_confirm"),
        lambda: _confirm_routine(dlg, title, hint), on_cancel=dlg.reject))
    title.setFocus()
    if not dlg.exec():
        return None
    return title.text().strip(), note.text().strip()
