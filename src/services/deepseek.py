"""DeepSeek 余额查询适配（**唯一**实现）。

此前有两份：`api_service._fetch_deepseek_balance_sync`（返回 dict）与
`ai_service._fetch_deepseek_balance`（内联 HTTP，返回格式化字符串）。
现在统一到这里，两边都调用 `fetch_balance()`（CODE_STANDARDS Q-A3）。

契约：**永不抛异常**；失败返回 `{"error": <可读信息>, "error_kind": ...}`，
`error_kind ∈ {"config", "http", "network"}` 供调用方决定呈现方式
（例如 `ai_service` 对网络错误给空串、对 HTTP 错误给"查询失败"）。
"""

import logging
from datetime import datetime
from math import isfinite
from typing import Any

import requests

logger = logging.getLogger(__name__)

BALANCE_URL = "https://api.deepseek.com/user/balance"
PLACEHOLDER_KEY = "sk-..."


def fetch_balance(api_key: str, timeout: int = 5) -> dict[str, Any]:
    """查询 DeepSeek 余额；失败返回带 `error` 的 dict（不抛异常）。"""
    if not api_key or api_key.startswith(PLACEHOLDER_KEY):
        return {"error": "请先配置有效的 API Key", "error_kind": "config"}

    status = 0
    try:
        resp = requests.get(
            BALANCE_URL,
            headers={"Accept": "application/json", "Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )
        status = resp.status_code
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict) or not isinstance(data.get("balance_infos", []), list):
            raise ValueError("Invalid DeepSeek balance response")
        infos = data.get("balance_infos", [])
        total = sum(float(i.get("total_balance", 0)) for i in infos)
        if not isfinite(total):
            raise ValueError("Non-finite DeepSeek balance")
    except requests.HTTPError:
        logger.warning("DeepSeek 余额返回 HTTP %s", status)
        return {"error": f"HTTP {status}", "error_kind": "http"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as e:
        logger.debug("DeepSeek 余额查询失败", exc_info=True)
        return {"error": str(e), "error_kind": "network"}

    return {
        "total_balance": total,
        "currency": "CNY",
        "balance_infos": infos,
        "is_available": total > 0,
        "timestamp": datetime.now().isoformat(),
    }


def balance_text(api_key: str) -> str:
    """余额 → 提示词里用的短文本（**永不抛**）。

    呈现口径与原 `ai_service` 内联实现一致：未配置/网络异常 → 空串；
    HTTP 或配置错误 → "查询失败"；查到余额 → "¥12.34"。
    """
    if not api_key:
        return ""
    result = fetch_balance(api_key)
    if result.get("error_kind") == "network":
        return ""
    if "error" in result:
        return "查询失败"
    infos = result.get("balance_infos") or []
    if not infos:
        return "未知"
    try:
        balance = float(infos[0].get("total_balance") or 0)
    except (TypeError, ValueError):
        # 契约是“永不抛”：上游把余额当字符串/None 透传时，不能把异常抛进提示词拼装
        # （2026-11-25 复盘 2007：实测 ValueError: could not convert string to float）。
        return "未知"
    return f"¥{balance:.2f}"
