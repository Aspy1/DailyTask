"""Settings panel — theme-aware card grouping."""

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.i18n.loader import tr
from src.services.email_sender import EmailConfig
from src.services.hermes_gateway import gateway_online, launch_gateway
from src.services.paths import get_data_dir
from src.services.reminder_preference import publish_reminder_preference
from src.services.settings_manager import SettingsManager
from src.ui.styles.cards import card
from src.ui.styles.theme import (
    LAYOUT,
    SIZE_BODY,
    SIZE_BODY_L,
    SIZE_BODY_S,
    btn_primary_qss,
    btn_secondary_qss,
    combo_qss,
    font,
    get_colors,
    input_qss,
    size_small_button,
)
from src.ui.widgets.dialog_shell import form_row
from src.ui.widgets.email_test_worker import EmailTestWorker
from src.ui.widgets.rounded_button import RoundedButton
from src.ui.widgets.rounded_input import RoundedLineEdit
from src.ui.widgets.toggle_switch import ToggleSwitch

# 数据目录（与 App / CLI 同一入口；可用环境变量指到沙箱）
_DATA_DIR = get_data_dir()
_HERMES_POLL_MS = 3000
_SMTP_PORT_MIN = 1
_SMTP_PORT_MAX = 65535
_LATITUDE_MAX = 90
_LONGITUDE_MAX = 180

logger = logging.getLogger(__name__)


def _email_server_or_warn(panel) -> tuple[str, int] | None:
    host = panel._smtp_host.text().strip()
    try:
        port = int(panel._smtp_port.text().strip())
    except ValueError:
        port = 0
    if host and _SMTP_PORT_MIN <= port <= _SMTP_PORT_MAX:
        return host, port
    QMessageBox.warning(
        panel, tr("panel.settings.dialog_title_error"),
        f"{tr('panel.settings.label_smtp_host')}\n"
        f"{tr('panel.settings.label_smtp_port')}: {_SMTP_PORT_MIN}–{_SMTP_PORT_MAX}")
    return None


def _weather_coordinates_or_warn(panel) -> tuple[str, str] | None:
    lat = panel._weather_lat.text().strip()
    lon = panel._weather_lon.text().strip()
    try:
        valid = (-_LATITUDE_MAX <= float(lat) <= _LATITUDE_MAX
                 and -_LONGITUDE_MAX <= float(lon) <= _LONGITUDE_MAX)
    except ValueError:
        valid = False
    if not valid:
        QMessageBox.warning(
            panel, tr("panel.settings.dialog_title_error"),
            f"{tr('dialog.api_test.msg_invalid_coords')}\n"
            f"{tr('panel.settings.label_weather_lat')}: -{_LATITUDE_MAX}…{_LATITUDE_MAX}\n"
            f"{tr('panel.settings.label_weather_lon')}: -{_LONGITUDE_MAX}…{_LONGITUDE_MAX}")
        return None
    return lat, lon


def _show_test_email_result(parent, ok: bool, error: str, user: str) -> None:
    """测试邮件的结果提示（放模块级：SettingsPanel 类已到尺寸上限）。"""
    if ok:
        QMessageBox.information(
            parent, tr("panel.settings.dialog_title_success"),
            tr("panel.settings.msg_test_email_sent", user=user))
    else:
        QMessageBox.warning(
            parent, tr("panel.settings.dialog_title_failed"),
            tr("panel.settings.msg_send_failed", error=error))


class SettingsPanel(QWidget):
    def __init__(self, settings: SettingsManager, plugin_manager=None, data_manager=None, parent=None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._plugin_manager = plugin_manager
        self._data_manager = data_manager
        self._open_plugin_windows = []

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)
        layout.addWidget(self._section_heading(tr("settings.general")))
        layout.addWidget(self._build_general_card())
        layout.addWidget(self._section_heading(tr("hermes.section")))
        layout.addWidget(self._build_hermes_card())
        layout.addWidget(self._section_heading(tr("panel.settings.section_email")))
        layout.addWidget(self._build_email_card())
        layout.addWidget(self._section_heading(tr("panel.settings.section_balance")))
        layout.addWidget(self._build_balance_card())
        layout.addWidget(self._section_heading(tr("panel.settings.section_weather")))
        layout.addWidget(self._build_weather_card())
        if self._plugin_manager is not None:
            layout.addWidget(self._section_heading(tr("panel.settings.section_plugins")))
            layout.addWidget(self._build_plugins_card())
        layout.addWidget(self._section_heading(tr("panel.settings.section_about")))
        layout.addWidget(self._build_about_card())
        layout.addStretch()
        scroll.setWidget(container)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)


    def _c(self) -> dict:
        return get_colors()

    def _section_heading(self, title: str) -> QLabel:
        c = self._c()
        lbl = QLabel(title)
        lbl.setFont(font(SIZE_BODY_L))
        lbl.setStyleSheet(f"color: {c['section_heading']}; font-weight: 600; padding: 0 2px;")
        return lbl

    def _card(self) -> QFrame:
        return card("panel", pad="spacing_none")

    def _row(self, label: str, widget: QWidget, hint: QWidget | None = None) -> QWidget:
        """设置页的行**也走唯一行工厂**（`Q-H9`）。

        2026-10-20：`form_row` 的 docstring 早就写着"已统一 settings_panel._row" ✗，
        但这儿一直留着自己那套（100px 定宽 + **居中** + 粗体）→ 标签位置和弹窗里不一致 ✗。
        帮助文字放在控件**下面**（工厂只负责"标签 + 控件"那一行）。
        """
        if hint is None:
            return form_row(label, widget)
        box = QVBoxLayout()
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        box.addWidget(widget)
        box.addWidget(hint)
        return form_row(label, box)

    def _divider(self) -> QFrame:
        c = self._c()
        d = QFrame()
        d.setFrameShape(QFrame.Shape.HLine)
        d.setStyleSheet(f"border: none; background-color: {c['divider']}; max-height: 1px; margin: 0 18px;")
        return d

    def _input_qss(self) -> str:
        """委托 theme 的统一样式（Q-H18）。"""
        return input_qss()

    def _combo_qss(self) -> str:
        """委托 theme 的统一样式（Q-H18）。"""
        return combo_qss()


    def _build_hermes_card(self) -> QFrame:
        frame = self._card()
        layout = QVBoxLayout(frame)
        buttons = QWidget(frame)
        row = QHBoxLayout(buttons)
        for key, restart in (("start", False), ("restart", True)):
            button = RoundedButton(tr(f"hermes.{key}"))
            button.setObjectName(f"hermes_{key}")
            button.setStyleSheet(btn_secondary_qss())
            button.clicked.connect(lambda _checked=False, value=restart: self._launch_hermes(value))
            row.addWidget(button)
        self._hermes_status = QLabel(tr("hermes.hint"), frame)
        self._hermes_status.setWordWrap(True)
        self._hermes_connection = QLabel(frame)
        self._hermes_connection.setObjectName("hermes_connection")
        layout.addWidget(self._hermes_connection)
        layout.addWidget(buttons)
        layout.addWidget(self._hermes_status)
        self._hermes_status_timer = QTimer(frame)
        self._hermes_status_timer.timeout.connect(self._refresh_hermes_connection)
        self._hermes_status_timer.start(_HERMES_POLL_MS)
        self._refresh_hermes_connection()
        return frame

    def _refresh_hermes_connection(self) -> None:
        online = gateway_online()
        color = self._c()["green" if online else "fg_hint"]
        label = self._hermes_connection
        label.setText(tr("hermes.online" if online else "hermes.offline"))
        label.setStyleSheet(f"#hermes_connection {{ color: {color}; }}")

    def _launch_hermes(self, restart: bool) -> None:
        state = launch_gateway(restart=restart)
        self._hermes_status.setText(tr(f"hermes.{state}"))

    def _build_general_card(self) -> QFrame:
        c = get_colors()
        c = self._c()
        card = self._card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(0)

        self._auto_start = ToggleSwitch()
        self._auto_start.setChecked(self._settings.get_bool("General", "auto_start"))
        layout.addWidget(self._row(tr("settings.auto_start"), self._auto_start))
        layout.addWidget(self._divider())

        self._minimize_tray = ToggleSwitch()
        self._minimize_tray.setChecked(self._settings.get_bool("General", "minimize_to_tray"))
        layout.addWidget(self._row(tr("settings.minimize_to_tray"), self._minimize_tray))
        layout.addWidget(self._divider())

        self._reminder = ToggleSwitch()
        self._reminder.setChecked(self._settings.get_bool("General", "reminder_enabled"))
        layout.addWidget(self._row(tr("settings.reminder_enabled"), self._reminder))
        layout.addWidget(self._divider())

        self._animations = ToggleSwitch()
        self._animations.setChecked(
            self._settings.get_bool("General", "animations_enabled", True))
        layout.addWidget(self._row(tr("settings.animations_enabled"), self._animations))
        layout.addWidget(self._divider())

        btn_row = QWidget()
        btn_row.setStyleSheet("background: transparent;")
        br = QHBoxLayout(btn_row)
        br.setContentsMargins(16, 12, 16, 12)
        br.addStretch()
        save_btn = RoundedButton(tr("panel.settings.btn_save"))
        size_small_button(save_btn)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['fg_primary']}; border: none;
                border-radius: 8px; font-weight: 600; font-size: {SIZE_BODY_S}px; }}
            QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; }}
        """)
        save_btn.clicked.connect(self._save_general_settings)
        br.addWidget(save_btn)
        layout.addWidget(btn_row)
        return card


    def _build_email_card(self) -> QFrame:
        c = get_colors()
        c = self._c()
        card = self._card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(0)

        self._smtp_host = RoundedLineEdit(self._settings.get("Email", "smtp_host", fallback="smtp.qq.com"))
        self._smtp_host.setStyleSheet(self._input_qss())
        layout.addWidget(self._row(tr("panel.settings.label_smtp_host"), self._smtp_host))
        layout.addWidget(self._divider())

        self._smtp_port = RoundedLineEdit(self._settings.get("Email", "smtp_port", fallback="587"))
        self._smtp_port.setStyleSheet(self._input_qss())
        layout.addWidget(self._row(tr("panel.settings.label_smtp_port"), self._smtp_port))
        layout.addWidget(self._divider())

        self._smtp_user = RoundedLineEdit(self._settings.get("Email", "smtp_user", fallback=""))
        self._smtp_user.setStyleSheet(self._input_qss())
        self._smtp_user.setPlaceholderText(tr("panel.settings.placeholder_smtp_user"))
        layout.addWidget(self._row(tr("panel.settings.label_smtp_user"), self._smtp_user))
        layout.addWidget(self._divider())

        self._smtp_pass = RoundedLineEdit(self._settings.get("Email", "smtp_pass", fallback=""))
        self._smtp_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self._smtp_pass.setStyleSheet(self._input_qss())
        self._smtp_pass.setPlaceholderText(tr("panel.settings.placeholder_smtp_pass"))
        layout.addWidget(self._row(tr("panel.settings.label_smtp_pass"), self._smtp_pass))

        help_lbl = QLabel(tr("panel.settings.hint_email_help"))
        help_lbl.setStyleSheet(f"color: {c['fg_hint']}; font-size: {SIZE_BODY_S}px; padding: 0 18px;")
        layout.addWidget(help_lbl)

        layout.addWidget(self._divider())
        test_row = QWidget()
        test_row.setStyleSheet("background: transparent;")
        trl = QHBoxLayout(test_row)
        trl.setContentsMargins(16, 8, 16, 8)
        test_btn = RoundedButton(tr("panel.settings.btn_send_test_email"))
        test_btn.setMinimumWidth(LAYOUT["button_width_lg"])
        test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        test_btn.setStyleSheet(btn_secondary_qss())
        test_btn.clicked.connect(self._send_test_email)
        trl.addWidget(test_btn)
        trl.addStretch()
        layout.addWidget(test_row)

        layout.addWidget(self._divider())
        btn_row = QWidget()
        btn_row.setStyleSheet("background: transparent;")
        br = QHBoxLayout(btn_row)
        br.setContentsMargins(16, 12, 16, 12)
        br.addStretch()
        save_btn = RoundedButton(tr("panel.settings.btn_save"))
        size_small_button(save_btn)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(btn_primary_qss())
        save_btn.clicked.connect(self._save_email_settings)
        br.addWidget(save_btn)
        layout.addWidget(btn_row)
        return card

    def _send_test_email(self) -> None:
        """发送测试邮件 —— **后台线程**（SMTP 10s 超时不能卡住界面）。"""
        server = _email_server_or_warn(self)
        if server is None:
            return
        host, port = server
        user = self._smtp_user.text().strip()
        pwd = self._smtp_pass.text().strip()

        if not user or not pwd:
            QMessageBox.warning(self, tr("panel.settings.dialog_title_error"),
                                tr("panel.settings.msg_email_required"))
            return
        if getattr(self, "_email_test_worker", None) is not None and \
                self._email_test_worker.isRunning():
            return

        config = EmailConfig(host=host, port=port, user=user, password=pwd,
                             recipient=user)
        self._email_test_worker = EmailTestWorker(config, self)
        self._email_test_worker.done.connect(
            lambda ok, err: _show_test_email_result(self, ok, err, user))
        self._email_test_worker.finished.connect(self._email_test_worker.deleteLater)
        self._email_test_worker.start()

    def _save_settings_or_warn(self) -> bool:
        """设置落盘；失败时提示并返回 False（调用方据此**不弹“已保存”**）。

        此前四处 `settings.save()` 的返回值都被丢弃，磁盘写失败也照样弹成功
        （复盘 342/345/348/350）。
        """
        if self._settings.save():
            return True
        QMessageBox.warning(self, tr("common.save_failed_title"),
                            tr("common.msg_save_failed"))
        return False

    def _save_email_settings(self) -> None:
        server = _email_server_or_warn(self)
        if server is None:
            return
        host, port = server
        self._settings.set("Email", "smtp_host", host)
        self._settings.set("Email", "smtp_port", str(port))
        self._settings.set("Email", "smtp_user", self._smtp_user.text().strip())
        self._settings.set("Email", "smtp_pass", self._smtp_pass.text().strip())
        if not self._save_settings_or_warn():
            return
        QMessageBox.information(self, tr("panel.settings.dialog_title"), tr("panel.settings.msg_email_saved"))

    def _build_weather_card(self) -> QFrame:
        """天气设置卡片"""
        c = self._c()
        card = self._card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(0)

        # API Key
        self._weather_api_key = RoundedLineEdit()
        self._weather_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._weather_api_key.setStyleSheet(self._input_qss())
        self._weather_api_key.setText(self._settings.weather_api_key)
        self._weather_api_key.setPlaceholderText(tr("panel.settings.placeholder_weather_api_key"))
        layout.addWidget(self._row(tr("panel.settings.label_api_key"), self._weather_api_key))
        layout.addWidget(self._divider())

        # API Host
        self._weather_api_host = RoundedLineEdit()
        self._weather_api_host.setStyleSheet(self._input_qss())
        self._weather_api_host.setText(self._settings.weather_api_host)
        self._weather_api_host.setPlaceholderText(tr("panel.settings.placeholder_weather_api_host"))
        layout.addWidget(self._row(tr("panel.settings.label_weather_api_host"), self._weather_api_host))
        layout.addWidget(self._divider())

        # 位置（经度/纬度）：原「场景存档」的位置并入此处
        self._weather_lat = RoundedLineEdit()
        self._weather_lat.setStyleSheet(self._input_qss())
        self._weather_lat.setText(self._settings.weather_lat)
        self._weather_lat.setPlaceholderText(tr("panel.settings.placeholder_weather_lat"))
        layout.addWidget(self._row(tr("panel.settings.label_weather_lat"), self._weather_lat))
        layout.addWidget(self._divider())

        self._weather_lon = RoundedLineEdit()
        self._weather_lon.setStyleSheet(self._input_qss())
        self._weather_lon.setText(self._settings.weather_lon)
        self._weather_lon.setPlaceholderText(tr("panel.settings.placeholder_weather_lon"))
        layout.addWidget(self._row(tr("panel.settings.label_weather_lon"), self._weather_lon))
        layout.addWidget(self._divider())

        # 定时更新
        self._weather_auto_update = ToggleSwitch()
        self._weather_auto_update.setChecked(self._settings.weather_auto_update)
        layout.addWidget(self._row(tr("panel.settings.label_weather_auto_update"), self._weather_auto_update))
        layout.addWidget(self._divider())

        # 调用统计
        stats_row = QWidget()
        stats_row.setStyleSheet("background: transparent;")
        sr = QHBoxLayout(stats_row)
        sr.setContentsMargins(16, 12, 16, 12)
        self._weather_stats_label = QLabel(tr("panel.settings.label_weather_stats", count=0))
        self._weather_stats_label.setStyleSheet(f"color: {c['fg_hint']}; font-size: {SIZE_BODY_S}px;")
        sr.addWidget(self._weather_stats_label)
        sr.addStretch()
        layout.addWidget(stats_row)
        layout.addWidget(self._divider())

        # 保存按钮
        btn_row = QWidget()
        btn_row.setStyleSheet("background: transparent;")
        br = QHBoxLayout(btn_row)
        br.setContentsMargins(16, 12, 16, 12)
        br.addStretch()
        save_btn = RoundedButton(tr("panel.settings.btn_save"))
        size_small_button(save_btn)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['fg_primary']}; border: none;
                border-radius: 8px; font-weight: 600; font-size: {SIZE_BODY_S}px; }}
            QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; }}
        """)
        save_btn.clicked.connect(self._save_weather_settings)
        br.addWidget(save_btn)
        layout.addWidget(btn_row)

        # 初始化后更新统计
        self._update_weather_stats()
        return card

    def _update_weather_stats(self) -> None:
        """更新天气 API 调用统计显示（**坏文件不能让应用崩** —— 这是启动路径）。"""
        from datetime import datetime

        from src.services.weather_store import read_json_safe

        data_dir = (getattr(self._data_manager, "data_dir", None) or _DATA_DIR)
        stats_file = Path(data_dir) / "weather_stats.json"
        stats = read_json_safe(stats_file)          # 缺文件/损坏 → {}，不抛
        month = datetime.now().strftime("%Y-%m")
        monthly = stats.get("monthly", {}).get(month, {}).get("total", 0)
        self._weather_stats_label.setText(tr("panel.settings.label_weather_stats", count=monthly))

    def _save_weather_settings(self) -> None:
        """保存天气设置"""
        coordinates = _weather_coordinates_or_warn(self)
        if coordinates is None:
            return
        self._settings.weather_api_key = self._weather_api_key.text().strip()
        self._settings.weather_api_host = self._weather_api_host.text().strip()
        self._settings.weather_auto_update = self._weather_auto_update.isChecked()
        self._settings.weather_lat, self._settings.weather_lon = coordinates
        if not self._save_settings_or_warn():
            return
        self._update_weather_stats()
        QMessageBox.information(self, tr("panel.settings.dialog_title"), tr("panel.settings.msg_weather_saved"))

    def _build_about_card(self) -> QFrame:
        """关于：版本 / 说明 / 仓库链接 / 数据目录（原侧边栏弹窗并入设置）。"""
        c = self._c()
        card = self._card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)

        title = QLabel(f"{tr('app.name')}  v{tr('app.version')}")
        title.setStyleSheet(
            f"color: {c['fg_primary']}; font-size: {SIZE_BODY_L}px; font-weight: 600;"
            f" background: transparent;")
        layout.addWidget(title)

        desc = QLabel(tr("panel.settings.about_desc"))
        desc.setStyleSheet(
            f"color: {c['fg_secondary']}; font-size: {SIZE_BODY_S}px; background: transparent;")
        layout.addWidget(desc)

        link = QLabel(f'<a href="https://github.com/Aspy1/DailyTask">{tr("panel.settings.about_link")}</a>')
        link.setOpenExternalLinks(True)
        link.setStyleSheet(f"background: transparent; font-size: {SIZE_BODY_S}px;")
        layout.addWidget(link)

        data_btn = RoundedButton(tr("panel.settings.btn_open_data_dir"))
        data_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        data_btn.setStyleSheet(btn_secondary_qss())
        data_btn.clicked.connect(self._open_data_dir)
        layout.addWidget(data_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        return card

    def _open_data_dir(self) -> None:
        """在文件管理器里打开 data/（数据是本地 JSON，用户可能想直接看）。"""
        data_dir = getattr(self._data_manager, "data_dir", None) or _DATA_DIR
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir))):
            QMessageBox.warning(
                self, tr("panel.settings.dialog_title_failed"),
                f"{tr('panel.plugins.msg_open_failed')}\n{data_dir}")

    def _build_plugins_card(self) -> QFrame:
        self._c()
        card = self._card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        self._plugins_container = QWidget()
        pcl = QVBoxLayout(self._plugins_container)
        pcl.setContentsMargins(8, 8, 8, 8)
        pcl.setSpacing(6)

        layout.addWidget(self._plugins_container)
        self._refresh_plugins()
        return card

    def _refresh_plugins(self) -> None:
        # rebuild plugins list
        for i in reversed(range(self._plugins_container.layout().count())):
            w = self._plugins_container.layout().itemAt(i).widget()
            if w:
                w.setParent(None)
                w.deleteLater()          # 不 deleteLater 会在反复刷新时累积孤儿控件

        if self._plugin_manager is None:
            return

        for pinfo in self._plugin_manager.list_plugins():
            row = QWidget()
            row.setStyleSheet(f"background-color: {self._c()['card_bg']}; border-radius: 8px; padding: 6px;")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(8, 8, 8, 8)
            rl.setSpacing(8)
            name_lbl = QLabel(pinfo.name)
            name_lbl.setFixedWidth(LAYOUT["name_width"])
            name_lbl.setStyleSheet(
                f"font-weight: 600; font-size: {SIZE_BODY}px;"
                f" color: {self._c()['fg_primary']}; background: transparent;")
            rl.addWidget(name_lbl)
            enabled_cb = ToggleSwitch()
            enabled_cb.setChecked(bool(pinfo.enabled))
            # ToggleSwitch 的 setChecked 不发信号（只有用户操作发 toggled），不会回环
            enabled_cb.toggled.connect(lambda checked, n=pinfo.name: self._toggle_plugin(n, checked))
            rl.addWidget(enabled_cb)
            panels = self._plugin_manager.get_panels(pinfo.name)
            open_btn = RoundedButton(tr("panel.settings.btn_open_plugin_panel"))
            open_btn.setEnabled(bool(panels) and pinfo.enabled)
            open_btn.clicked.connect(lambda _=None, n=pinfo.name: self._open_plugin(n))
            open_btn.setStyleSheet(f"background-color: {self._c()['accent']}; color: {self._c()['fg_on_fill']}; border-radius: 8px; padding:6px 10px; font-weight:600;")
            rl.addWidget(open_btn)
            rl.addStretch()
            self._plugins_container.layout().addWidget(row)

    def _open_plugin(self, plugin_name: str) -> None:
        if not self._plugin_manager:
            return
        panels = self._plugin_manager.get_panels(plugin_name)
        if not panels:
            QMessageBox.information(self, tr("panel.settings.dialog_title_plugin"), tr("panel.settings.msg_plugin_no_panel"))
            return
        # open the first registered panel
        display_name, _ = panels[0]
        widget = self._plugin_manager.create_panel(plugin_name, display_name, self._settings, None, self._data_manager, None)
        if widget is None:
            QMessageBox.warning(self, tr("panel.settings.dialog_title_plugin"), tr("panel.settings.msg_plugin_open_failed"))
            return
        widget.setWindowTitle(display_name)
        widget.setAttribute(Qt.WA_DeleteOnClose, True)
        # keep reference to avoid GC closing the window immediately
        try:
            self._open_plugin_windows.append(widget)
            widget.destroyed.connect(lambda _, w=widget: self._open_plugin_windows.remove(w) if w in self._open_plugin_windows else None)
        except Exception:
            logger.debug("SettingsPanel._open_plugin 中忽略异常", exc_info=True)
        widget.show()

    def _toggle_plugin(self, plugin_name: str, enable: bool) -> None:
        if not self._plugin_manager:
            return
        ok = self._plugin_manager.enable(plugin_name) if enable else self._plugin_manager.disable(plugin_name)
        if not ok:
            QMessageBox.warning(self, tr("panel.settings.dialog_title_plugin"), tr("panel.settings.msg_plugin_toggle_failed"))
        self._refresh_plugins()

    def refresh_theme(self) -> None:
        self._refresh_hermes_connection()
        # Re-apply dynamic styles for settings panel widgets
        try:
            # inputs
            for le in self.findChildren(QLineEdit):
                le.setStyleSheet(self._input_qss())
        except Exception:
            logger.debug("SettingsPanel.refresh_theme 中忽略异常", exc_info=True)
        try:
            for cb in self.findChildren(QComboBox):
                cb.setStyleSheet(self._combo_qss())
        except Exception:
            logger.debug("SettingsPanel.refresh_theme 中忽略异常", exc_info=True)
        try:
            # refresh plugin list styling
            if self._plugin_manager is not None:
                self._refresh_plugins()
        except Exception:
            logger.debug("SettingsPanel.refresh_theme 中忽略异常", exc_info=True)


    def _build_balance_card(self) -> QFrame:
        c = get_colors()
        c = self._c()
        card = self._card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(0)

        self._balance_widgets: dict[str, dict] = {}

        for idx, (key, label) in enumerate([
            ("campus_card", tr("panel.settings.balance_campus_card")), ("water_card", tr("panel.settings.balance_water_card")), ("electricity", tr("panel.settings.balance_electricity")),
        ]):
            enabled_cb = QCheckBox()
            enabled_cb.setChecked(self._settings.get_bool("Balance", f"{key}_enabled"))
            balance_input = RoundedLineEdit(self._settings.get("Balance", f"{key}_balance"))
            balance_input.setStyleSheet(self._input_qss())
            balance_input.setFixedWidth(LAYOUT["input_width_lg"])
            balance_input.setPlaceholderText(tr("panel.settings.placeholder_balance"))
            threshold_input = RoundedLineEdit(self._settings.get("Balance", f"{key}_threshold"))
            threshold_input.setStyleSheet(self._input_qss())
            threshold_input.setFixedWidth(LAYOUT["input_width_md"])
            threshold_input.setPlaceholderText(tr("panel.settings.placeholder_threshold"))

            row_w = QWidget()
            row_w.setStyleSheet("background: transparent;")
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(16, 8, 16, 8)
            lbl = QLabel(label)
            lbl.setStyleSheet(f"color: {c['fg_primary']}; font-size: {SIZE_BODY_S}px; background: transparent;")
            lbl.setFixedWidth(LAYOUT["input_width_sm"])
            rl.addWidget(lbl)
            rl.addWidget(enabled_cb)
            rl.addWidget(QLabel(tr("panel.settings.label_balance")))
            rl.addWidget(balance_input)
            rl.addWidget(QLabel(tr("panel.settings.label_below")))
            rl.addWidget(threshold_input)
            rl.addWidget(QLabel(tr("panel.settings.label_yuan_remind")))
            rl.addStretch()
            layout.addWidget(row_w)
            if idx < 2:
                layout.addWidget(self._divider())

            self._balance_widgets[key] = {
                "enabled": enabled_cb, "balance": balance_input, "threshold": threshold_input,
            }

        layout.addWidget(self._divider())
        btn_row = QWidget()
        btn_row.setStyleSheet("background: transparent;")
        br = QHBoxLayout(btn_row)
        br.setContentsMargins(16, 12, 16, 12)

        hint = QLabel(tr("panel.settings.hint_balance_electricity"))
        hint.setStyleSheet(f"color: {c['fg_hint']}; font-size: {SIZE_BODY_S}px; background: transparent;")
        br.addWidget(hint)

        br.addStretch()
        save_btn = RoundedButton(tr("panel.settings.btn_save"))
        size_small_button(save_btn)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['fg_primary']}; border: none;
                border-radius: 8px; font-weight: 600; font-size: {SIZE_BODY_S}px; }}
            QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; }}
        """)
        save_btn.clicked.connect(self._save_balance_settings)
        br.addWidget(save_btn)
        layout.addWidget(btn_row)
        return card

    def _save_balance_settings(self) -> None:
        for key, w in self._balance_widgets.items():
            self._settings.set("Balance", f"{key}_enabled", str(w["enabled"].isChecked()).lower())
            self._settings.set("Balance", f"{key}_balance", w["balance"].text().strip())
            self._settings.set("Balance", f"{key}_threshold", w["threshold"].text().strip())
        if not self._save_settings_or_warn():
            return
        QMessageBox.information(self, tr("panel.settings.dialog_title"), tr("panel.settings.msg_balance_saved"))


    def _save_general_settings(self) -> None:
        from src.ui import animations

        self._settings.set("General", "auto_start", str(self._auto_start.isChecked()).lower())
        self._settings.set("General", "minimize_to_tray", str(self._minimize_tray.isChecked()).lower())
        self._settings.set("General", "reminder_enabled", str(self._reminder.isChecked()).lower())
        self._settings.set("General", "animations_enabled",
                           str(self._animations.isChecked()).lower())
        if not self._save_settings_or_warn():
            return
        animations.set_enabled(self._animations.isChecked())
        publish_reminder_preference(self._settings.file_path.parent, self._reminder.isChecked())
        from src.services.autostart import set_autostart
        set_autostart(self._auto_start.isChecked())
        QMessageBox.information(self, tr("panel.settings.dialog_title"), tr("panel.settings.msg_general_saved"))
