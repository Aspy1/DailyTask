"""API 测试窗口 - 用于验证外部 API 调用"""

from datetime import datetime
from math import isfinite, nan

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QGroupBox,
    QLabel,
    QTextEdit,
    QVBoxLayout,
)

from src.i18n.loader import tr
from src.services.api_service import ApiService
from src.ui.styles.theme import LAYOUT, SIZE_BODY, SIZE_BODY_S, SIZE_CAPTION, font, get_colors
from src.ui.widgets.dialog_shell import action_row, form_row
from src.ui.widgets.rounded_button import RoundedButton
from src.ui.widgets.rounded_input import RoundedLineEdit

_LATITUDE_MAX = 90
_LONGITUDE_MAX = 180


class _PlainTextLog(QTextEdit):
    """Keep external API output literal while preserving append callers."""

    def append(self, text: str) -> None:
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.document().isEmpty():
            cursor.insertBlock()
        cursor.insertText(text)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()


class ApiTestDialog(QDialog):
    """API 测试对话框"""

    def __init__(self, api_service: ApiService, parent=None) -> None:
        super().__init__(parent)
        self._api = api_service
        c = get_colors()

        self.setWindowTitle(tr("dialog.api_test.title"))
        self.setMinimumSize(LAYOUT["dialog_width_xxl"], LAYOUT["api_test_height"])
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {c['bg_card']};
                color: {c['fg_primary']};
            }}
            QLabel {{
                color: {c['fg_primary']};
                background: transparent;
            }}
            QLineEdit, QSpinBox {{
                background-color: {c['bg_input']};
                color: {c['fg_primary']};
                border: 1px solid {c['border']};
                border-radius: 4px;
                padding: 6px 10px;
                font-size: {SIZE_BODY_S}px;
            }}
            QTextEdit {{
                background-color: {c['bg_input']};
                color: {c['fg_primary']};
                border: 1px solid {c['border']};
                border-radius: 4px;
                padding: 8px;
                font-family: Consolas;
                font-size: {SIZE_CAPTION}px;
            }}
            QPushButton {{
                background-color: {c['accent']};
                color: {c['fg_on_fill']};
                border: none;
                border-radius: 8px;
                padding: 8px 16px;
                font-size: {SIZE_BODY_S}px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: {c['accent_hover']};
            }}
            QPushButton:pressed {{
                background-color: {c['accent_dim']};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 20, 24, 20)

        # 标题
        title = QLabel(tr("dialog.api_test.heading"))
        title.setFont(font("pageTitle"))
        layout.addWidget(title)

        # 天气预报测试
        weather_group = QGroupBox(tr("dialog.api_test.group_weather"))
        weather_layout = QVBoxLayout()
        weather_group.setLayout(weather_layout)

        self._lat_input = RoundedLineEdit()
        self._lat_input.setPlaceholderText(tr("dialog.api_test.placeholder_lat"))
        self._lat_input.setText("31")
        weather_layout.addWidget(form_row(tr("dialog.api_test.label_lat"), self._lat_input))

        self._lon_input = RoundedLineEdit()
        self._lon_input.setPlaceholderText(tr("dialog.api_test.placeholder_lon"))
        self._lon_input.setText("121")
        weather_layout.addWidget(form_row(tr("dialog.api_test.label_lon"), self._lon_input))

        self._weather_btn = RoundedButton(tr("dialog.api_test.btn_weather"))
        self._weather_btn.clicked.connect(self._test_weather)
        weather_layout.addWidget(form_row("", self._weather_btn))

        layout.addWidget(weather_group)

        # DeepSeek 额度测试
        balance_group = QGroupBox(tr("dialog.api_test.group_balance"))
        balance_layout = QVBoxLayout()
        balance_group.setLayout(balance_layout)

        self._api_key_input = self._create_api_key_input()
        self._api_key_input.setPlaceholderText("sk-...")
        balance_layout.addWidget(form_row(tr("dialog.api_test.label_api_key"), self._api_key_input))

        self._balance_btn = RoundedButton(tr("dialog.api_test.btn_balance"))
        self._balance_btn.clicked.connect(self._test_balance)
        balance_layout.addWidget(form_row("", self._balance_btn))

        layout.addWidget(balance_group)

        # 结果显示
        result_label = QLabel(tr("dialog.api_test.label_result"))
        result_label.setFont(font(SIZE_BODY, 600))
        layout.addWidget(result_label)

        self._result_text = _PlainTextLog()
        self._result_text.setReadOnly(True)
        self._result_text.setMaximumHeight(LAYOUT["api_test_output_max_height"])
        layout.addWidget(self._result_text)

        # 按钮（只有"确定" → 主操作在最右）
        layout.addWidget(action_row(tr("widget.dialog.btn_confirm"), self.accept))

        # 连接信号
        self._api.weather_ready.connect(self._on_weather_result)
        self._api.balance_ready.connect(self._on_balance_result)
        self._api.error_occurred.connect(self._on_error)

    @staticmethod
    def _create_api_key_input() -> RoundedLineEdit:
        api_key_input = RoundedLineEdit()
        api_key_input.setEchoMode(RoundedLineEdit.EchoMode.Password)
        return api_key_input

    def _test_weather(self) -> None:
        try:
            lat = float(self._lat_input.text().strip())
            lon = float(self._lon_input.text().strip())
            if not (-_LATITUDE_MAX <= lat <= _LATITUDE_MAX
                    and -_LONGITUDE_MAX <= lon <= _LONGITUDE_MAX):
                raise ValueError("Coordinates out of range")
        except ValueError:
            self._result_text.append(tr("dialog.api_test.msg_invalid_coords"))
            return
        self._result_text.append(tr(
            "dialog.api_test.status_weather_request",
            time=datetime.now().strftime('%H:%M:%S'), lat=lat, lon=lon))
        self._api.fetch_weather(lat, lon)

    def _test_balance(self) -> None:
        api_key = self._api_key_input.text().strip()
        if not api_key:
            self._result_text.append(tr("dialog.api_test.msg_api_key_required"))
            return
        self._result_text.append(tr(
            "dialog.api_test.status_balance_request",
            time=datetime.now().strftime('%H:%M:%S')))
        self._api.fetch_deepseek_balance(api_key)

    def _on_weather_result(self, result: dict) -> None:
        if "error" in result:
            self._result_text.append(
                tr("dialog.api_test.result_weather_error", error=result['error']))
        else:
            self._result_text.append(tr(
                "dialog.api_test.result_weather_success",
                weather=result.get('weather_text', tr("dialog.api_test.value_unknown")),
                temperature=result.get('temperature', '?'),
                humidity=result.get('humidity', '?'),
                wind=result.get('wind_speed', '?'),
                time=result.get('timestamp', '?')))

    def _on_balance_result(self, result: dict) -> None:
        if "error" in result:
            self._result_text.append(
                tr("dialog.api_test.result_balance_error", error=result['error']))
        else:
            raw_total = result.get("total_balance")
            try:
                total = float(raw_total) if not isinstance(raw_total, bool) else nan
            except (TypeError, ValueError, OverflowError):
                total = nan
            self._result_text.append(tr(
                "dialog.api_test.result_balance_success",
                total=f"{total:.4f}" if isfinite(total) else tr("dialog.api_test.value_unknown"),
                currency=result.get('currency', 'CNY'),
                available=(tr("dialog.api_test.value_yes") if result.get('is_available')
                           else tr("dialog.api_test.value_no")),
                time=result.get('timestamp', '?')))

    def _on_error(self, error: str) -> None:
        self._result_text.append(tr("dialog.api_test.result_network_error", error=error))
