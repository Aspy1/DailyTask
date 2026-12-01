"""AIService 的上下文缓存与历史裁剪（从 `ai_service` 拆出，控制单文件/类行数）。

只依赖设置、天气适配器与实例上的缓存字典；不持有线程/QObject 生命周期。
"""

from __future__ import annotations

import hashlib
import logging
import math
import threading
import time

from src.models.coerce import as_int
from src.services import deepseek, openmeteo

logger = logging.getLogger(__name__)

# 上下文缓存 TTL（单调时钟；不随系统墙钟回拨/时区变化）
BALANCE_TTL_SECONDS = 300.0
WEATHER_TTL_SECONDS = 300.0
# 提示词缓存的最长复用时间：即使没有任何数据变化，也周期性重建以刷新天气/余额。
PROMPT_CACHE_TTL_SECONDS = 300.0

# 聊天历史预算：条数之外再加字符上限，避免几条超长消息撑爆上下文。
HISTORY_MAX_MESSAGES = 16
HISTORY_MAX_CHARS = 24_000


def is_deepseek_provider(settings) -> bool:
    return str(settings.get("AI", "provider", "deepseek") or "").strip().lower() == "deepseek"


def is_deepseek_endpoint(settings) -> bool:
    """端点为空/DeepSeek 官方域名才允许查余额（自定义兼容端点一律不查）。"""
    endpoint = str(settings.get("AI", "api_endpoint", "https://api.deepseek.com") or "").strip()
    if not endpoint:
        return True
    from urllib.parse import urlsplit

    try:
        host = (urlsplit(endpoint).hostname or "").lower()
    except ValueError:
        return False
    return host == "deepseek.com" or host.endswith(".deepseek.com")


class AIContextMixin:
    """余额/天气缓存、周次与假期文案、聊天历史裁剪。"""

    def _balance_source(self) -> str:
        """余额缓存的来源标识：供应商 + 端点 + 凭据指纹（不保存密钥本身）。"""
        provider = str(self._settings.get("AI", "provider", "deepseek") or "").strip().lower()
        endpoint = str(self._settings.get("AI", "api_endpoint", "") or "").strip().lower()
        digest = hashlib.sha256((self._settings.api_key or "").encode("utf-8")).hexdigest()[:12]
        return f"{provider}|{endpoint}|{digest}"

    def _fetch_deepseek_balance(self) -> str:
        """DeepSeek 余额文本（5 分钟缓存）。非 DeepSeek 端点直接返回空串。

        缓存按来源隔离：换 provider / 端点 / 密钥后不会沿用旧余额。
        """
        now = time.monotonic()
        source = self._balance_source()
        cached = self._ds_balance_cache
        if (cached.get("source") == source
                and 0 <= now - cached.get("fetched_at", -1e9) < BALANCE_TTL_SECONDS):
            return cached.get("value", "")
        if is_deepseek_provider(self._settings) and is_deepseek_endpoint(self._settings):
            val = deepseek.balance_text(self._settings.api_key)
        else:
            val = ""
        self._ds_balance_cache = {"value": val, "fetched_at": now, "source": source}
        return val

    def _weather_source(self) -> str:
        """天气缓存的来源标识：坐标 + 服务代次（set_weather_service 会递增）。"""
        lat = self._settings.get("Weather", "lat", "31.23")
        lon = self._settings.get("Weather", "lon", "121.47")
        return f"{lat},{lon}|{self._weather_generation}"

    def _fetch_weather_for_prompt(self, allow_service: bool = True) -> str:
        """获取天气信息用于系统提示词。

        `allow_service=False` 时只走 Open-Meteo（后台预热线程用：不触碰
        主线程属主的 WeatherService）。
        """
        now = time.monotonic()
        source = self._weather_source()
        cached = self._weather_cache
        if (cached.get("source") == source
                and 0 <= now - cached.get("fetched_at", -1e9) < WEATHER_TTL_SECONDS):
            return cached.get("value", "  天气信息暂不可用")

        # 优先使用 WeatherService；空文本/仅有标题视为"没拿到"，继续回退。
        val = self._weather_from_service() if allow_service else None
        if not (isinstance(val, str) and val.strip()):
            val = self._weather_from_open_meteo()
        self._weather_cache = {"value": val, "fetched_at": now, "source": source}
        return val

    def _weather_from_service(self) -> str | None:
        """经 WeatherService 获取天气文本；未配置、失败或没有数据返回 None。"""
        if not self._weather_service:
            return None
        try:
            text = self._weather_service.get_weather_text_for_ai()
        except Exception as e:  # noqa: BLE001 — 边界：天气失败不能拖垮提示词
            logger.warning("WeatherService获取天气失败: %s", e)
            return None
        if not isinstance(text, str) or not text.strip():
            return None
        if text.startswith("【天气信息】"):
            body = text.split("【天气信息】", 1)[1]
            if not any(line.strip() for line in body.splitlines()):
                return None
        return text

    def _weather_from_open_meteo(self) -> str:
        """回退方案：经共享的 Open-Meteo 适配器取天气文本。"""
        try:
            lat = float(self._settings.get("Weather", "lat", "31.23"))
            lon = float(self._settings.get("Weather", "lon", "121.47"))
        except (ValueError, TypeError):
            lat, lon = openmeteo.DEFAULT_LAT, openmeteo.DEFAULT_LON
        if not (math.isfinite(lat) and math.isfinite(lon)):
            lat, lon = openmeteo.DEFAULT_LAT, openmeteo.DEFAULT_LON
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            lat, lon = openmeteo.DEFAULT_LAT, openmeteo.DEFAULT_LON
        return openmeteo.fetch_text_for_ai(lat, lon)

    def _warm_context_cache(self, *, weather: bool = True) -> None:
        """后台线程预热余额 / 天气；两项各自隔离，线程起不来要释放标记。"""
        if self._context_warming:
            return
        if not weather and not self.is_configured:
            return
        self._context_warming = True

        def work() -> None:
            try:
                self._try_balance()
                if weather:
                    self._try_weather()
            finally:
                self._context_warming = False

        try:
            threading.Thread(target=work, name="ai-context-warmup", daemon=True).start()
        except Exception:
            self._context_warming = False
            logger.warning("上下文预热线程启动失败", exc_info=True)

    def _try_balance(self) -> None:
        """余额预热；失败只记日志，不阻挡天气项。"""
        if not self.is_configured:
            return
        try:
            self._fetch_deepseek_balance()
        except Exception:
            logger.debug("余额预热失败", exc_info=True)
            return

    def _try_weather(self) -> None:
        """天气预热；失败只记日志，不抛出守护线程。"""
        try:
            self._fetch_weather_for_prompt(allow_service=False)
        except Exception:
            logger.debug("天气预热失败", exc_info=True)
            return

    def _weather_context_for_prompt(self) -> str:
        """天气文本：优先 WeatherService（本地缓存），否则用预热结果。"""
        text = self._weather_from_service()
        if text:
            # 天气已有来源，但余额预热不能因此被跳过。
            self._warm_context_cache(weather=False)
            return text
        self._warm_context_cache()
        cached = self._weather_cache.get("value", "")
        return cached if isinstance(cached, str) and cached.strip() else "  天气信息暂不可用"

    def _get_current_week(self) -> int | None:
        """当前教学周（唯一口径）；未知时返回 None。"""
        return self._dm.courses.current_week() or None

    def _get_week_parity(self, week: int | None = None) -> str:
        value = self._get_current_week() if week is None else week
        if not value:
            return "周次未知"
        return "单周" if value % 2 == 1 else "双周"

    def _week_label(self) -> str:
        """一次读取周次，避免跨周边界读到不同结果。"""
        week = self._get_current_week()
        return f"当前第{week}周 ({self._get_week_parity(week)})" if week else "当前周次未知"

    def _build_parity_hint(self) -> str:
        lines = []
        day_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        for course in self._dm.courses.courses:
            parity = course.get("week_parity", "all")
            if parity == "all":
                continue
            day = as_int(course.get("day_of_week"))
            day_str = day_names[day - 1] if day is not None and 1 <= day <= 7 else "?"
            lines.append(f"  {course.get('name','')}: {day_str} {parity}周")
        return "\n".join(lines) if lines else "  (无)"

    def _build_holiday_info(self) -> str:
        holidays = self._dm.courses.holidays
        excluded = holidays.get("excluded", [])
        makeup = holidays.get("makeup", {})
        if not excluded and not makeup:
            return "  （无）"
        lines = []
        if excluded:
            lines.append(f"  假期: {', '.join(sorted(str(item) for item in excluded))}")
        if makeup:
            names = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"]
            for day in sorted(makeup.keys(), key=str):
                dow = as_int(makeup[day])
                label = names[dow] if dow is not None and 1 <= dow <= 7 else "?"
                lines.append(f"  调休: {day} 按{label}课表")
        return "\n".join(lines)

    def _auto_compress(self) -> None:
        """按条数 + 字符预算裁剪历史（不伪造摘要，事实由执行日志保留）。"""
        if not self._history:
            return

        def size(msgs: list[dict]) -> int:
            return sum(len(str(m.get("content") or "")) for m in msgs)

        kept = self._history[-HISTORY_MAX_MESSAGES:]
        while len(kept) > 2 and size(kept) > HISTORY_MAX_CHARS:
            kept = kept[1:]
        if kept != self._history:
            logger.info("Context compressed to %d messages (%d chars)",
                        len(kept), size(kept))
            self._history = kept

    def clear_history(self) -> None:
        self._history = []
        self._exec_log = []
