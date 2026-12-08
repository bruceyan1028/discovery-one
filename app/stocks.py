"""Live quotes for the daily board's AI concept stocks, from Tencent Finance.

The endpoints are public and keyless: ``qt.gtimg.cn`` returns one line per symbol
(``~``-separated), and the minute/kline endpoints under ``web.ifzq.gtimg.cn``
give the series behind the sparkline. Responses are cached briefly so a page
reload does not hammer the upstream.
"""

from __future__ import annotations

import logging
import time
import urllib.request
from typing import Any

log = logging.getLogger("stocks")

QUOTE_URL = "https://qt.gtimg.cn/q={codes}"
SERIES_URL = "https://web.ifzq.gtimg.cn/appstock/app/{kind}/query?code={code}"
KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,,30,qfq"
REFERER = "https://finance.qq.com"
CACHE_TTL = 60

# display name, vendor symbol, logo (under web/public/logos) and pill tone
SYMBOLS: dict[str, list[dict[str, str]]] = {
    "us": [
        {"name": "英伟达", "code": "usNVDA", "logo": "logos/nvidia.svg", "tone": "#76b900"},
        {"name": "AMD", "code": "usAMD", "logo": "logos/amd.svg", "tone": "#ed1c24"},
        {"name": "微软", "code": "usMSFT", "logo": "logos/microsoft.svg", "tone": "#0078d4"},
        {"name": "谷歌", "code": "usGOOGL", "logo": "logos/google.svg", "tone": "#4285f4"},
        {"name": "Meta", "code": "usMETA", "logo": "logos/meta.svg", "tone": "#0866ff"},
        {"name": "特斯拉", "code": "usTSLA", "logo": "logos/tesla.svg", "tone": "#e82127"},
        {"name": "苹果", "code": "usAAPL", "logo": "logos/apple.svg", "tone": "#0f0f10"},
        {"name": "博通", "code": "usAVGO", "logo": "", "tone": "#cc0000"},
    ],
    "cn": [
        {"name": "寒武纪", "code": "sh688256", "logo": "logos/cambricon.png", "tone": "#c0392b"},
        {"name": "摩尔线程", "code": "sh688795", "logo": "logos/mthreads.png", "tone": "#e4572e"},
        {"name": "中芯国际", "code": "sh688981", "logo": "logos/smic.png", "tone": "#0f62fe"},
        {"name": "海光信息", "code": "sh688041", "logo": "logos/hygon.png", "tone": "#2e8b8b"},
        {"name": "中际旭创", "code": "sz300308", "logo": "logos/innolight.png", "tone": "#c23e1c"},
        {"name": "新易盛", "code": "sz300502", "logo": "logos/eoptolink.png", "tone": "#7a5bd0"},
        {"name": "科大讯飞", "code": "sz002230", "logo": "", "tone": "#2f6fd0"},
        {"name": "金山办公", "code": "sh688111", "logo": "", "tone": "#e04b3a"},
    ],
    "hk": [
        {"name": "腾讯控股", "code": "hk00700", "logo": "logos/tencent.svg", "tone": "#1f9d55"},
        {"name": "阿里巴巴", "code": "hk09988", "logo": "logos/alibaba.svg", "tone": "#ff6a00"},
        {"name": "百度集团", "code": "hk09888", "logo": "logos/baidu.svg", "tone": "#2932e1"},
        {"name": "小米集团", "code": "hk01810", "logo": "logos/xiaomi.svg", "tone": "#ff6900"},
        {"name": "快手", "code": "hk01024", "logo": "logos/kuaishou.svg", "tone": "#ff5000"},
        {"name": "地平线机器人", "code": "hk09660", "logo": "logos/horizon.png", "tone": "#6c5ce7"},
        {"name": "范式智能", "code": "hk06682", "logo": "", "tone": "#4a6cf7"},
        {"name": "优必选", "code": "hk09880", "logo": "", "tone": "#3d7a5a"},
    ],
}

_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _get(url: str, timeout: float = 10.0) -> str:
    request = urllib.request.Request(
        url, headers={"Referer": REFERER, "User-Agent": "Mozilla/5.0 DiscoveryOneBot"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("gbk", errors="replace")


def _num(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _quote_line(code: str) -> dict[str, Any] | None:
    try:
        text = _get(QUOTE_URL.format(codes=code))
    except Exception as exc:  # network, timeout, decode
        log.warning("quote fetch failed for %s: %s", code, exc)
        return None
    marker = f'v_{code}="'
    start = text.find(marker)
    if start < 0:
        return None
    raw = text[start + len(marker) :]
    raw = raw[: raw.find('"')] if '"' in raw else raw
    parts = raw.split("~")
    if len(parts) < 35:
        return None
    price = _num(parts[3])
    prev = _num(parts[4])
    if price is None or not price:
        return None
    pct = _num(parts[32])
    if pct is None and prev:
        pct = (price - prev) / prev * 100
    return {
        "price": round(price, 2),
        "prev": round(prev, 2) if prev else None,
        "open": _num(parts[5]),
        "high": _num(parts[33]),
        "low": _num(parts[34]),
        "pct": round(pct, 2) if pct is not None else 0.0,
        "time": parts[30],
    }


def _series(code: str) -> list[float]:
    """Intraday points, with the daily closes as a fallback outside trading hours."""
    try:
        text = _get(SERIES_URL.format(kind="minute", code=code))
        import json

        data = json.loads(text).get("data", {}).get(code, {}).get("data", {}).get("data") or []
        points = []
        for row in data:
            fields = str(row).split()
            if len(fields) >= 2 and _num(fields[1]):
                points.append(float(fields[1]))
        if len(points) >= 3:
            return points[-180:]
    except Exception:
        pass
    try:
        text = _get(KLINE_URL.format(code=code))
        import json

        data = json.loads(text).get("data", {}).get(code, {}).get("day") or []
        return [float(row[2]) for row in data if len(row) >= 3 and _num(row[2])][-30:]
    except Exception:
        return []


def market_quotes(market: str, *, with_series: bool = True) -> dict[str, Any]:
    symbols = SYMBOLS.get(market)
    if not symbols:
        raise ValueError(f"unknown market: {market}")
    key = f"{market}:{int(with_series)}"
    hit = _cache.get(key)
    now = time.time()
    if hit and now - hit[0] < CACHE_TTL:
        return hit[1]
    stocks: list[dict[str, Any]] = []
    for symbol in symbols:
        quote = _quote_line(symbol["code"])
        if not quote:
            continue
        item = {
            "name": symbol["name"],
            "code": symbol["code"],
            "logo": symbol["logo"] or None,
            "tone": symbol["tone"],
            **quote,
            "points": _series(symbol["code"]) if with_series else [],
        }
        stocks.append(item)
    payload = {
        "market": market,
        "source": "腾讯财经",
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "stocks": stocks,
    }
    if stocks:
        _cache[key] = (now, payload)
    return payload
