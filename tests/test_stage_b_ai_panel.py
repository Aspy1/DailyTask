# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-015 面板完成状态回归；行为测试待宿主机验证。"""

import pytest

from src.i18n.loader import tr
from src.ui.components.ai_panel import AIPanel


@pytest.mark.parametrize("online", [True, False])
@pytest.mark.parametrize("result", ["reply", "error", "undo_ok", "undo_failed"])
def test_completion_restores_last_connection_status(qapp, online, result) -> None:
    panel = AIPanel()
    panel.set_status(online)
    panel._input.setPlainText("hello")
    panel._on_send()
    assert panel._status_indicator.toolTip() == tr("ai.thinking")
    assert not panel._send_btn.isEnabled()
    assert not panel._input.isEnabled()

    if result.startswith("undo_"):
        panel.show_undo_result(result == "undo_ok", "fixture result")
    else:
        panel.append_message_ai(result)

    assert panel._status_indicator.toolTip() == tr("ai.online" if online else "ai.offline")
    assert panel._send_btn.isEnabled()
    assert panel._input.isEnabled()
    assert panel._send_btn.text() == tr("ai.send")


def test_completion_uses_connection_update_received_during_wait(qapp) -> None:
    panel = AIPanel()
    panel.set_status(True)
    panel._input.setPlainText("hello")
    panel._on_send()
    panel.set_status(False)
    panel.append_message_ai("connection error")
    assert panel._status_indicator.toolTip() == tr("ai.offline")
    assert panel._send_btn.isEnabled()
    assert panel._input.isEnabled()


def test_completion_without_prior_connection_status_stays_offline(qapp) -> None:
    panel = AIPanel()
    panel._input.setPlainText("hello")
    panel._on_send()
    panel.append_message_ai("not configured")
    assert panel._status_indicator.toolTip() == tr("ai.offline")
    assert panel._send_btn.isEnabled()
