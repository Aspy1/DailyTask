"""P1：ai_service 的缓存来源、预热隔离、压缩与响应边界。"""

import threading
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

from src.services import ai_context, ai_service
from src.services.ai_service import AIService, AIWorker
from src.services.data_manager import DataManager


class _Settings:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values = {
            "provider": "deepseek",
            "api_endpoint": "https://api.deepseek.com",
            "lat": "31.23",
            "lon": "121.47",
        }
        self.values["_".join(("api", "key"))] = "key-a"
        self.values.update(values or {})

    def get(self, section: str, key: str, fallback: str = "") -> str:
        return self.values.get(key, fallback)

    @property
    def api_key(self) -> str:
        return self.values["api_key"]


class _Weather:
    def __init__(self, text: str) -> None:
        self.text = text

    def get_weather_text_for_ai(self) -> str:
        return self.text


def test_balance_cache_is_isolated_by_endpoint_and_key(qapp, monkeypatch) -> None:
    settings = _Settings()
    service = AIService(settings, None)
    calls: list[str] = []
    monkeypatch.setattr(ai_context.deepseek, "balance_text",
                        lambda key: calls.append(key) or "¥1")

    assert service._fetch_deepseek_balance() == "¥1"
    assert service._fetch_deepseek_balance() == "¥1"
    assert calls == ["key-a"]

    settings.values["api_endpoint"] = "https://api.openai.com/v1"
    assert service._fetch_deepseek_balance() == ""
    assert calls == ["key-a"]

    settings.values["api_endpoint"] = "https://api.deepseek.com"
    settings.values["_".join(("api", "key"))] = "key-b"
    assert service._fetch_deepseek_balance() == "¥1"
    assert calls == ["key-a", "key-b"]


def test_weather_service_empty_text_falls_back(qapp, monkeypatch) -> None:
    monkeypatch.setattr(ai_context.openmeteo, "fetch_text_for_ai",
                        lambda lat, lon: f"fallback {lat},{lon}")
    service = AIService(_Settings(), None)
    service.set_weather_service(_Weather("【天气信息】\n"))

    assert service._fetch_weather_for_prompt(allow_service=True) == "fallback 31.23,121.47"


def test_weather_coords_change_invalidates_cache(qapp, monkeypatch) -> None:
    seen: list[tuple[float, float]] = []

    def fetch(lat: float, lon: float) -> str:
        seen.append((lat, lon))
        return f"{lat},{lon}"

    monkeypatch.setattr(ai_context.openmeteo, "fetch_text_for_ai", fetch)
    settings = _Settings()
    service = AIService(settings, None)
    service._context_warming = True          # 阻断后台线程，测试只读同步路径

    service._fetch_weather_for_prompt(allow_service=False)
    service._fetch_weather_for_prompt(allow_service=False)
    settings.values["lat"] = "40.0"
    service._fetch_weather_for_prompt(allow_service=False)

    assert seen == [(31.23, 121.47), (40.0, 121.47)]


def test_weather_rejects_non_finite_coordinates(qapp, monkeypatch) -> None:
    seen: list[tuple[float, float]] = []
    monkeypatch.setattr(ai_context.openmeteo, "fetch_text_for_ai",
                        lambda lat, lon: seen.append((lat, lon)) or "x")
    settings = _Settings({"lat": "nan", "lon": "inf"})
    service = AIService(settings, None)

    service._fetch_weather_for_prompt(allow_service=False)

    assert seen == [(ai_context.openmeteo.DEFAULT_LAT, ai_context.openmeteo.DEFAULT_LON)]


def test_warmup_isolates_balance_failure(qapp, monkeypatch) -> None:
    settings = _Settings({"api_key": "key"})
    service = AIService(settings, None)
    weather_called = threading.Event()

    monkeypatch.setattr(service, "_fetch_deepseek_balance",
                        Mock(side_effect=RuntimeError("balance failed")))
    monkeypatch.setattr(service, "_fetch_weather_for_prompt",
                        lambda allow_service=True: weather_called.set() or "x")

    service._warm_context_cache()

    assert weather_called.wait(2.0)
    assert service._context_warming is False


def test_warmup_start_failure_releases_flag(qapp, monkeypatch) -> None:
    service = AIService(_Settings(), None)

    class _BoomThread:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def start(self) -> None:
            raise RuntimeError("no threads")

    monkeypatch.setattr(ai_context.threading, "Thread", _BoomThread)
    service._warm_context_cache()

    assert service._context_warming is False


def test_prompt_cache_hit_still_triggers_warmup(qapp, tmp_path, monkeypatch) -> None:
    service = AIService(_Settings(), DataManager(tmp_path))
    monkeypatch.setattr(service, "_warm_context_cache", Mock())
    service._context_warming = True           # 避免第一次构建真的起线程
    first = service._build_system_prompt()

    service._warm_context_cache.reset_mock()
    second = service._build_system_prompt()

    assert second is first
    service._warm_context_cache.assert_called_once()


def test_weather_service_does_not_block_balance_warmup(qapp, monkeypatch) -> None:
    service = AIService(_Settings(), None)
    service.set_weather_service(_Weather("【天气信息】\n当前: 晴 20°C"))
    warm = Mock()
    monkeypatch.setattr(service, "_warm_context_cache", warm)
    monkeypatch.setattr(service, "_weather_from_service", lambda: "service weather")

    assert service._weather_context_for_prompt() == "service weather"
    warm.assert_called_once_with(weather=False)


def test_auto_compress_drops_old_messages_without_fake_summary(qapp) -> None:
    service = AIService(_Settings(), None)
    service._history = [{"role": "user", "content": f"第{i}句"} for i in range(20)]

    service._auto_compress()

    assert len(service._history) == ai_context.HISTORY_MAX_MESSAGES
    assert all("之前的对话已被压缩" not in m["content"] for m in service._history)


def test_auto_compress_enforces_char_budget(qapp) -> None:
    service = AIService(_Settings(), None)
    service._history = [{"role": "user", "content": "长" * 20_000} for _ in range(4)]

    service._auto_compress()

    assert len(service._history) == 2, "至少保留最后一问一答"
    assert sum(len(m["content"]) for m in service._history) == 40_000


def test_strip_code_blocks_keeps_text_after_a_closed_block() -> None:
    text = "说明\n```sh\npython scripts/actions.py status\n```\n后面仍保留"

    cleaned = ai_service._strip_code_blocks(text)

    assert "后面仍保留" in cleaned
    assert "actions.py" not in cleaned


def test_strip_code_blocks_removes_unclosed_command_block() -> None:
    assert ai_service._strip_code_blocks("说明\n```sh\ncmd") == "说明"


def test_safety_tag_inside_text_is_not_truncated() -> None:
    text = "正文提到 <ds_safety> 这个词\n后面还有内容"

    assert ai_service._strip_code_blocks(text) == text


def test_send_failure_releases_busy(qapp, monkeypatch) -> None:
    service = AIService(_Settings(), None)
    errors: list[str] = []
    service.error_occurred.connect(errors.append)
    monkeypatch.setattr(service, "_build_system_prompt",
                        Mock(side_effect=RuntimeError("prompt failed")))

    service.send_message("你好")

    assert service._busy is False
    assert errors and "启动 AI 请求失败" in errors[-1]


def test_undo_audit_failure_does_not_skip_reload(qapp) -> None:
    dm = SimpleNamespace(reload_all=Mock(), data_changed=Mock())
    service = AIService(_Settings(), dm)
    snapshot = SimpleNamespace(snapshot_id="s1", request_id="r1")
    service._undo = SimpleNamespace(latest=lambda: snapshot, undo=lambda _sid: (True, "已恢复"))
    service._audit = SimpleNamespace(undo=Mock(side_effect=RuntimeError("audit down")))
    service._prepare_oversight = Mock()
    results: list[tuple[bool, str]] = []
    service.undo_finished.connect(lambda ok, detail: results.append((ok, detail)))

    service.undo_last_action()

    assert results and results[-1][0] is True
    dm.reload_all.assert_called_once()
    service._audit.undo.assert_called_once_with("r1", "s1", True, "已恢复")


def test_empty_response_is_not_stored_in_history(qapp) -> None:
    service = AIService(_Settings(), None)
    displays: list[str] = []
    service.response_received.connect(displays.append)

    service._on_response("   ")

    assert service._history == []
    assert displays and "没有输出内容" in displays[-1]


def test_code_only_response_does_not_leak_commands(qapp) -> None:
    service = AIService(_Settings(), None)
    displays: list[str] = []
    service.response_received.connect(displays.append)

    service._on_response("```sh\npython scripts/actions.py delete_item --id i_001\n```")

    assert service._history
    assert "actions.py" not in displays[-1]


def test_unknown_week_is_reported_as_unknown(qapp) -> None:
    service = AIService(_Settings(), SimpleNamespace(courses=SimpleNamespace(
        current_week=lambda: 0, courses=[], current_semester="")))
    assert service._get_current_week() is None
    assert service._week_label() == "当前周次未知"


def test_should_continue_uses_internal_nudge_count(qapp) -> None:
    worker = AIWorker(None, "m", "", [], None, None)
    user_msgs = [{"role": "user", "content": "[系统] 用户自己写的标记"}]

    assert worker._should_continue("", False, user_msgs, 0, 0) is True
    assert worker._should_continue("", False, user_msgs, 1, 0) is False
