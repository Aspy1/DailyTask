"""settings.ini 的读写（**原子写 + 只回写改动过的键**）。

历史坑（`ERRORS #044`）：应用每个提醒 tick 都把整份配置写回，于是外部脚本改的配置
会被**静默回滚**。这里改成：

- `set()` 只登记**脏键**；`save()` 先重读磁盘、只覆盖这些键 → 外部改的其它键保留；
- 写入走 `.tmp` + `os.replace`（崩溃/断电不会留下半份配置）；
- `ConfigParser(interpolation=None)`：邮箱授权码里出现 `%` 不再抛异常；
- 没有脏键时 `save()` **不写文件**（少一次 IO，也少一次回滚机会）。
"""

import configparser
import contextlib
import logging
import math
import os
import shutil
import threading
from datetime import datetime
from pathlib import Path

from src.atomic_io import atomic_text_writer
from src.models.base import file_lock

logger = logging.getLogger(__name__)

DEFAULT_SETTINGS = {
    "General": {
        "language": "zh-CN",
        "theme": "light",
        "auto_start": "true",
        "minimize_to_tray": "true",
        "reminder_enabled": "true",
        "reminder_check_interval_minutes": "1",
        "animations_enabled": "true",
        "first_run": "true",
    },
    "AI": {
        "provider": "deepseek",
        "api_key": "",
        "api_endpoint": "https://api.deepseek.com",
        "model": "deepseek-chat",
        # 输出预算：这类模型先推理再输出，4096 容易被推理吃光（content 变空）
        "max_tokens": "8192",
        "temperature": "0.3",
    },
    "Semester": {
        "current": "",
    },
    "Window": {
        "geometry": "",
        "sidebar_visible": "true",
        "ai_panel_visible": "true",
        "sidebar_width": "200",
        "ai_panel_width": "320",
    },
    "Backup": {
        "auto_backup_enabled": "true",
        "backup_interval_days": "3",
        "max_backups": "10",
    },
    "Email": {
        "smtp_host": "smtp.qq.com",
        "smtp_port": "587",
        "smtp_user": "",
        "smtp_pass": "",
        "last_reminder_check": "",
    },
    "Balance": {
        "campus_card_enabled": "false",
        "campus_card_balance": "",
        "campus_card_threshold": "20",
        "water_card_enabled": "false",
        "water_card_balance": "",
        "water_card_threshold": "10",
        "electricity_enabled": "false",
        "electricity_balance": "",
        "electricity_threshold": "30",
        "last_balance_notify_date": "",
    },
    "Weather": {
        "provider": "qweather",
        "api_key": "",
        "api_host": "",
        "auto_update": "true",
        "show_aqi": "false",
    },
}


class SettingsManager:
    """配置对象。线程安全：所有读写都在同一把可重入锁内。"""

    def __init__(self, file_path: Path) -> None:
        self.file_path = Path(file_path)
        self._lock = threading.RLock()
        self._config = self._new_parser()
        self._dirty: set[tuple[str, str]] = set()
        existed = self.file_path.exists()
        if existed:
            self._read_disk_into(self._config)
        self._apply_defaults()
        if not existed:
            # 首次运行：把默认值真正落盘（否则用户打开设置文件会是空的）
            self._dirty = {(section, key)
                           for section, items in DEFAULT_SETTINGS.items()
                           for key in items}
            self.save()

    @staticmethod
    def _new_parser() -> configparser.ConfigParser:
        """`interpolation=None`：授权码/密码里的 `%` 必须原样保存。

        默认的 `BasicInterpolation` 会把 `%` 当占位符 → `save()` 抛
        `InterpolationSyntaxError`，而异常发生在设置面板的保存按钮里（用户看不懂）。
        """
        return configparser.ConfigParser(interpolation=None)

    def _read_disk_into(self, target: configparser.ConfigParser) -> bool:
        """把磁盘内容读进 `target`；读不出来返回 False（保留现场，不覆盖）。

        先解析到独立 parser，成功后才合并 —— 半截 INI 不会把部分键发布进内存。
        日志只记异常类型/行号，不记异常文本（可能含密钥原行）。
        """
        fresh = self._new_parser()
        try:
            with open(self.file_path, encoding="utf-8") as f:
                fresh.read_file(f)
        except (OSError, configparser.Error, UnicodeDecodeError) as e:
            logger.error("settings.ini 无法解析（%s，行 %s），本次读取已丢弃",
                         type(e).__name__, getattr(e, "lineno", "?"))
            return False
        for section in fresh.sections():
            if not target.has_section(section):
                target.add_section(section)
            for key, value in fresh.items(section, raw=True):
                target.set(section, key, value)
        return True

    def _apply_defaults(self) -> None:
        self._seed_defaults(self._config)

    @staticmethod
    def _seed_defaults(parser: configparser.ConfigParser) -> None:
        for section, items in DEFAULT_SETTINGS.items():
            if not parser.has_section(section):
                parser.add_section(section)
            for key, value in items.items():
                if not parser.has_option(section, key):
                    parser.set(section, key, value)

    def load(self) -> None:
        """重新从磁盘加载（丢弃内存里的未保存改动）。读不出来时保留当前内存配置。"""
        with self._lock:
            fresh = self._new_parser()
            if not self._read_disk_into(fresh) and self.file_path.exists():
                logger.error("settings.ini 读取失败，保留当前内存配置")
                return
            self._config = fresh
            self._apply_defaults()
            self._dirty.clear()

    def save(self) -> bool:
        """只回写**改动过的键**；没有改动 / 磁盘已经一致 → 不写。返回是否写了。"""
        with self._lock:
            if not self._dirty:
                return False

            # 跨进程锁覆盖"重读 → 合并 → 替换"整段：两个进程各读旧版再写回会互相覆盖。
            with file_lock(self.file_path):
                disk = self._disk_for_merge()
                if disk is None:
                    return False
                changed = self._merge_dirty(disk)
                if changed:
                    self._atomic_write(disk)
                    self._config = disk
                else:
                    # 没有脏键差异时也吸收磁盘上的外部更新，避免内存一直停在旧值。
                    self._config = disk
                self._dirty.clear()
                return changed

    def _disk_for_merge(self) -> configparser.ConfigParser | None:
        """读磁盘副本；坏文件先留档，留档失败返回 None（拒绝覆盖）。"""
        disk = self._new_parser()
        if not self.file_path.exists():
            return disk
        if self._read_disk_into(disk):
            return disk
        if self._quarantine_corrupt() is None:
            logger.error("settings.ini 留档失败，拒绝覆盖（脏键保留，可重试）")
            return None
        rebuilt = self._new_parser()
        self._seed_defaults(rebuilt)
        return rebuilt

    def _merge_dirty(self, disk: configparser.ConfigParser) -> bool:
        """把脏键合并进磁盘副本；磁盘已有的同值键跳过。"""
        changed = False
        for section, key in sorted(self._dirty):
            if not self._config.has_section(section):
                continue
            value = self._config.get(section, key, fallback="", raw=True)
            if disk.has_option(section, key) and disk.get(section, key) == value:
                continue
            if not disk.has_section(section):
                disk.add_section(section)
            disk.set(section, key, value)
            changed = True
        return changed

    def _atomic_write(self, config: configparser.ConfigParser) -> None:
        # 每次独立临时文件：并发进程不会互相截断/删除对方的 .tmp。
        with atomic_text_writer(self.file_path) as f:
            config.write(f)

    def _quarantine_corrupt(self) -> Path | None:
        """把坏掉的 settings.ini 留档（保留密钥现场），返回留档路径；失败返回 None。"""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        for attempt in range(100):
            suffix = f"-{attempt}" if attempt else ""
            keep = self.file_path.with_name(
                f"{self.file_path.stem}.corrupt-{stamp}{suffix}{self.file_path.suffix}")
            try:
                # 排他创建：同秒同微秒也不会覆盖上一份留档。
                fd = os.open(keep, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                continue
            except OSError:
                logger.error("settings.ini 损坏且留档失败（无法创建 %s）", keep,
                             exc_info=True)
                return None
            try:
                with os.fdopen(fd, "wb") as dst, open(self.file_path, "rb") as src:
                    shutil.copyfileobj(src, dst)
                    dst.flush()
                    os.fsync(dst.fileno())
                with contextlib.suppress(OSError):
                    shutil.copystat(self.file_path, keep)
            except OSError:
                with contextlib.suppress(OSError):
                    keep.unlink()
                logger.error("settings.ini 损坏且留档失败（复制中断）", exc_info=True)
                return None
            logger.error("settings.ini 损坏，已留档到 %s（将重建一份）", keep)
            return keep
        logger.error("settings.ini 损坏且留档名耗尽，拒绝覆盖")
        return None

    # ── getters / setters ───────────────────────────────────

    def get(self, section: str, key: str, fallback: str = "") -> str:
        with self._lock:
            return self._config.get(section, key, fallback=fallback)

    def get_bool(self, section: str, key: str, fallback: bool = False) -> bool:
        with self._lock:
            try:
                return self._config.getboolean(section, key, fallback=fallback)
            except ValueError:
                logger.warning("settings.ini 的 %s/%s 不是布尔值，使用回退值", section, key)
                return fallback

    def get_int(self, section: str, key: str, fallback: int = 0) -> int:
        with self._lock:
            try:
                return self._config.getint(section, key, fallback=fallback)
            except ValueError:
                logger.warning("settings.ini 的 %s/%s 不是整数，使用回退值", section, key)
                return fallback

    def get_float(self, section: str, key: str, fallback: float = 0.0) -> float:
        with self._lock:
            try:
                value = self._config.getfloat(section, key, fallback=fallback)
            except ValueError:
                logger.warning("settings.ini 的 %s/%s 不是数字，使用回退值", section, key)
                return fallback
            return value if math.isfinite(value) else fallback

    def set(self, section: str, key: str, value: str) -> None:
        """设置一个键；值没变就不登记脏键（避免无意义写盘）。"""
        text = str(value)
        with self._lock:
            if not self._config.has_section(section):
                self._config.add_section(section)
            current = (self._config.get(section, key, fallback=None)
                       if self._config.has_option(section, key) else None)
            if current == text:
                return
            self._config.set(section, key, text)
            self._dirty.add((section, key))

    @property
    def api_key(self) -> str:
        return self.get("AI", "api_key")

    @api_key.setter
    def api_key(self, value: str) -> None:
        self.set("AI", "api_key", value)

    @property
    def is_first_run(self) -> bool:
        return self.get_bool("General", "first_run", fallback=True)

    @is_first_run.setter
    def is_first_run(self, value: bool) -> None:
        self.set("General", "first_run", str(value).lower())

    @property
    def weather_lat(self) -> str:
        return self.get("Weather", "lat", "31.23")

    @weather_lat.setter
    def weather_lat(self, value: str) -> None:
        self.set("Weather", "lat", value)

    @property
    def weather_lon(self) -> str:
        return self.get("Weather", "lon", "121.47")

    @weather_lon.setter
    def weather_lon(self, value: str) -> None:
        self.set("Weather", "lon", value)

    @property
    def weather_api_key(self) -> str:
        return self.get("Weather", "api_key")

    @weather_api_key.setter
    def weather_api_key(self, value: str) -> None:
        self.set("Weather", "api_key", value)

    @property
    def weather_api_host(self) -> str:
        return self.get("Weather", "api_host")

    @weather_api_host.setter
    def weather_api_host(self, value: str) -> None:
        self.set("Weather", "api_host", value)

    @property
    def weather_auto_update(self) -> bool:
        return self.get_bool("Weather", "auto_update", fallback=True)

    @weather_auto_update.setter
    def weather_auto_update(self, value: bool) -> None:
        self.set("Weather", "auto_update", str(value).lower())


def migrate_legacy_scene_location(data_dir: Path, settings: SettingsManager) -> bool:
    """把旧「场景存档」里的位置迁到天气设置（场景功能已弃用）。

    旧数据在 `data/scenes_meta.json` 的当前场景 `location{lat,lon}`。
    若设置里还没有 `[Weather] lat/lon`，就写进去；返回是否发生了迁移（幂等）。
    """
    if settings.get("Weather", "lat") or settings.get("Weather", "lon"):
        return False
    meta = data_dir / "scenes_meta.json"
    if not meta.exists():
        return False
    try:
        import json

        data = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("scenes_meta.json 无法解析，跳过位置迁移")
        return False

    scenes = data.get("scenes", {})
    scene = scenes.get(data.get("current_scene", "")) or next(iter(scenes.values()), {})
    loc = (scene or {}).get("location") or {}
    lat, lon = loc.get("lat"), loc.get("lon")
    if lat is None or lon is None:
        return False

    settings.weather_lat, settings.weather_lon = str(lat), str(lon)
    settings.save()
    logger.info("已把旧场景位置迁移到天气设置：%s,%s", lat, lon)
    return True
