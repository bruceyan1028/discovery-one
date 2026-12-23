"""Live quotes for the daily board's AI concept stocks.

Quotes come from Tencent Finance (``qt.gtimg.cn``, one ``~``-separated line per
symbol). Series come from two places: Tencent's minute/kline endpoints for
A-shares and Hong Kong, and Eastmoney for US listings — Tencent's US minute
endpoint returns a single point and its US kline returns only the first and
last bar, which is why the US sparklines used to collapse to a straight line.
Responses are cached briefly so a page reload does not hammer the upstream.
"""

from __future__ import annotations

import json
import logging
import socket
import ssl
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait
from functools import lru_cache
from http import client as http_client
from pathlib import Path
from threading import Lock
from typing import Any

log = logging.getLogger("stocks")

QUOTE_URL = "https://qt.gtimg.cn/q={codes}"
SERIES_URL = "https://web.ifzq.gtimg.cn/appstock/app/{kind}/query?code={code}"
KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,,30,qfq"
# US minute bars: Sina's JSONP feed returns one-minute bars for the last three
# sessions; keeping the last session gives about 390 points per day.
SINA_US_MIN_URL = (
    "https://stock.finance.sina.com.cn/usstock/api/jsonp.php/var%20_=/"
    "US_MinKService.getMinK?symbol={symbol}&type=1"
)
# Eastmoney as a second source: 105 = NASDAQ, 106 = NYSE, 107 = AMEX. The
# trends feed carries one point per trading minute; the kline feed is the fallback.
EM_TRENDS_URL = (
    "https://push2his.eastmoney.com/api/qt/stock/trends2/get?secid={secid}&ndays=1&iscr=0"
    "&fields1=f1,f2,f3,f4,f5,f6,f7,f8&fields2=f51,f52,f53,f54,f55,f56,f57,f58"
)
EM_KLINE_URL = (
    "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}&klt=101&fqt=1&lmt=40"
    "&end=20500101&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
)
REFERER = "https://finance.qq.com"
SINA_REFERER = "https://finance.sina.com.cn/"
CACHE_TTL = 60

# The browser uses the very same roster for static and cached quotes.
SYMBOLS: dict[str, list[dict[str, str]]] = json.loads(
    Path(__file__).with_name("stock_symbols.json").read_text(encoding="utf-8")
)
_market_locks = {market: Lock() for market in SYMBOLS}
_series_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="stock-series")

_cache: dict[str, tuple[float, dict[str, Any]]] = {}


@lru_cache(maxsize=1)
def _tls_context() -> ssl.SSLContext:
    # The threads verify different hosts with the same trusted CA bundle.
    return ssl.create_default_context()


def _get(url: str, timeout: float = 10.0, encoding: str = "gbk", referer: str = REFERER) -> str:
    """A keyless GET over IPv4.

    These hosts publish AAAA records ahead of A records, and on a network
    without working IPv6 urllib waits out the first address before falling
    back — ten seconds per call. Resolving A only keeps a board load quick.
    """
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    addresses = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    sock = None
    last_error: OSError | None = None
    for address in addresses:
        try:
            sock = socket.create_connection((address[4][0], port), timeout=timeout)
            break
        except OSError as exc:
            last_error = exc
    if sock is None:
        raise last_error or OSError(f"no IPv4 address for {host}")
    context = _tls_context()
    conn = http_client.HTTPSConnection(host, port, timeout=timeout, context=context)
    conn.sock = context.wrap_socket(sock, server_hostname=host)
    try:
        conn.request(
            "GET",
            path,
            headers={"Referer": referer, "User-Agent": "Mozilla/5.0 DiscoveryOneBot", "Accept": "*/*"},
        )
        response = conn.getresponse()
        data = response.read()
    finally:
        conn.close()
    return data.decode(encoding, errors="replace")


def _num(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _quote_line(text: str, code: str) -> dict[str, Any] | None:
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


def _get_json(url: str, timeout: float = 10.0) -> dict[str, Any]:
    return json.loads(_get(url, timeout=timeout, encoding="utf-8"))


def _series_tencent(code: str) -> list[float]:
    """Intraday points, with the daily closes as a fallback outside trading hours."""
    try:
        text = _get(SERIES_URL.format(kind="minute", code=code))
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
        node = json.loads(text).get("data", {}).get(code, {})
        data = node.get("qfqday") or node.get("day") or []
        return [float(row[2]) for row in data if len(row) >= 3 and _num(row[2])][-30:]
    except Exception:
        return []


def _series_sina(symbol: str) -> list[float]:
    """The last US session's one-minute closes from Sina's JSONP feed."""
    try:
        text = _get(
            SINA_US_MIN_URL.format(symbol=symbol.lower()),
            encoding="utf-8",
            referer=SINA_REFERER,
        )
        start = text.find("([")
        end = text.rfind("])")
        if start < 0 or end < 0:
            return []
        rows = json.loads(text[start + 1 : end + 1])
        last_day = str(rows[-1].get("d") or "")[:10] if rows else ""
        points = [
            float(row["c"])
            for row in rows
            if str(row.get("d") or "").startswith(last_day) and _num(row.get("c"))
        ]
        return points if len(points) >= 3 else []
    except Exception as exc:  # noqa: BLE001 - the eastmoney source below still applies
        log.warning("sina series failed for %s: %s", symbol, exc.__class__.__name__)
        return []


def _series_eastmoney(secid: str) -> list[float]:
    """US intraday points from Eastmoney; ``secid`` is ``105.NVDA``-style."""
    try:
        data = _get_json(EM_TRENDS_URL.format(secid=secid)).get("data") or {}
        points = []
        for row in data.get("trends") or []:
            fields = str(row).split(",")
            if len(fields) >= 3 and _num(fields[2]):
                points.append(float(fields[2]))
        if len(points) >= 3:
            return points[-390:]
    except Exception as exc:  # noqa: BLE001 - the kline fallback below still applies
        log.warning("eastmoney trends failed for %s: %s", secid, exc.__class__.__name__)
    try:
        data = _get_json(EM_KLINE_URL.format(secid=secid)).get("data") or {}
        return [float(row.split(",")[2]) for row in data.get("klines") or [] if len(row.split(",")) >= 3]
    except Exception as exc:  # noqa: BLE001 - an empty series falls back to the last price
        log.warning("eastmoney kline failed for %s: %s", secid, exc.__class__.__name__)
        return []


def _series(symbol: dict[str, str]) -> list[float]:
    if symbol["code"].startswith("us"):
        points = _series_sina(symbol["code"][2:])
        if points:
            return points
        secid = symbol.get("secid") or f"105.{symbol['code'][2:]}"
        return _series_eastmoney(secid)
    return _series_tencent(symbol["code"])


def market_quotes(market: str, *, with_series: bool = True) -> dict[str, Any]:
    symbols = SYMBOLS.get(market)
    if not symbols:
        raise ValueError(f"unknown market: {market}")
    with _market_locks[market]:
        return _quotes(market, symbols, with_series)


def _quotes(market: str, symbols: list[dict[str, str]], with_series: bool) -> dict[str, Any]:
    key = f"{market}:{int(with_series)}"
    hit = _cache.get(key)
    now = time.time()
    if hit and now - hit[0] < CACHE_TTL:
        return hit[1]
    try:
        text = _get(QUOTE_URL.format(codes=",".join(s["code"] for s in symbols)))
    except (OSError, http_client.HTTPException) as exc:
        log.warning("quote fetch failed for %s: %s", market, type(exc).__name__)
        text = ""
    stocks: list[dict[str, Any]] = []
    pending = []
    for symbol in symbols:
        quote = _quote_line(text, symbol["code"])
        if not quote:
            continue
        item = {
            "name": symbol["name"],
            "code": symbol["code"],
            "logo": symbol["logo"] or None,
            "tone": symbol["tone"],
            **quote,
            "points": [],
        }
        stocks.append(item)
        if with_series:
            pending.append((item, _series_pool.submit(_series, symbol)))
    if pending:
        # A slow secondary chart provider must not block the whole quote board.
        done, remaining = wait([job for _, job in pending], timeout=6)
        for job in remaining:
            job.cancel()
        for item, job in pending:
            if job in done and not job.exception():
                item["points"] = job.result()
    if not stocks and hit:
        return {**hit[1], "snapshot": True}
    updated_at = next((row["time"] for row in stocks if row["time"]), "")
    if hit:
        # Quotes and trend lines come from separate providers. A timeout on
        # either one must not clear data or advance its original timestamp.
        old = {row["code"]: row for row in hit[1]["stocks"]}
        current = {row["code"]: row for row in stocks}
        for symbol in symbols:
            code = symbol["code"]
            previous = old.get(code)
            if not previous:
                continue
            stamp = previous.get("time") or hit[1]["updated_at"] or "时间未知"
            row = current.get(code)
            if not row:
                current[code] = {**previous, "quote_snapshot_at": previous.get("quote_snapshot_at") or stamp}
            elif len(row["points"]) < 3 <= len(previous["points"]):
                row["points"] = previous["points"]
                row["trend_snapshot_at"] = previous.get("trend_snapshot_at") or stamp
        stocks = [current[s["code"]] for s in symbols if s["code"] in current]
    payload = {
        "market": market,
        "source": "腾讯财经 · 新浪财经" if market == "us" else "腾讯财经",
        "updated_at": updated_at,
        "stocks": stocks,
    }
    if stocks:
        _cache[key] = (time.time(), payload)
    return payload
