"""Small shared helpers."""

from __future__ import annotations

import hashlib
import html
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, TypeVar
from zoneinfo import ZoneInfo

_TAG_RE = re.compile(r"<[^>]*>")
_WS_RE = re.compile(r"\s+")
_UTM_RE = re.compile(r"([?&])(utm_[^=&]*|ref|fbclid|gclid)=[^&]*", re.I)

T = TypeVar("T")
R = TypeVar("R")


def map_concurrent(fn: Callable[[T], R], items: Iterable[T], workers: int) -> list[R]:
    """Apply ``fn`` over ``items`` with a small thread pool, preserving order.

    Callers use this for network-bound work (model calls); database writes
    stay in the calling thread.
    """
    values = list(items)
    if not values:
        return []
    limit = max(1, min(int(workers or 1), len(values)))
    if limit == 1:
        return [fn(value) for value in values]
    with ThreadPoolExecutor(max_workers=limit) as pool:
        return list(pool.map(fn, values))


def now_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def normalize_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    raw = raw.split("#", 1)[0]
    raw = _UTM_RE.sub(r"\1", raw)
    raw = re.sub(r"[?&]+$", "", raw)
    raw = re.sub(r"/+$", "", raw)
    return raw.lower()


def strip_html(text: Any) -> str:
    value = _TAG_RE.sub(" ", str(text or ""))
    return _WS_RE.sub(" ", html.unescape(value)).strip()


def normalize_text(text: Any) -> str:
    value = unicodedata.normalize("NFKC", strip_html(text)).lower()
    return _WS_RE.sub(" ", value).strip()


def truncate(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def truncate_bytes(text: str, limit: int) -> str:
    """Truncate to a UTF-8 byte budget (MySQL TEXT is 65535 bytes)."""
    raw = (text or "").encode("utf-8")
    if len(raw) <= limit:
        return text or ""
    return raw[:limit].decode("utf-8", errors="ignore")


def as_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_json(raw: Any, default: Any) -> Any:
    if raw is None or raw == "":
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def day_key(ms: int, tz_name: str = "Asia/Shanghai") -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone(ZoneInfo(tz_name)).strftime("%Y-%m-%d")


def parse_day_ms(day: str, tz_name: str = "Asia/Shanghai") -> int:
    dt = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=ZoneInfo(tz_name))
    return int(dt.timestamp() * 1000)


def format_ms(ms: int, tz_name: str = "Asia/Shanghai") -> str:
    if not ms:
        return ""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone(ZoneInfo(tz_name)).strftime(
        "%Y-%m-%d %H:%M"
    )


def word_in(text: str, term: str) -> bool:
    """Substring match for CJK, word-boundary match for Latin terms."""
    if not term:
        return False
    term = term.lower()
    if any("一" <= ch <= "鿿" for ch in term):
        return term in text
    pattern = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
    return re.search(pattern, text, re.I) is not None
