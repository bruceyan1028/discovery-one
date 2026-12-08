"""Resolve the audio file behind a podcast episode page.

Most podcast sites expose the enclosure in the episode HTML (``<audio>``, an
Open Graph ``og:audio`` tag, or a plain ``.mp3`` link). The resolved URL is
cached in memory; a page that yields nothing falls back to the reader's
"original episode" link on the client.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any
from urllib.parse import urljoin, urlsplit

from .config import Settings
from .fetch import FetchError, safe_get

log = logging.getLogger("audio")

CACHE_TTL = 6 * 3600
_cache: dict[str, tuple[float, str | None]] = {}

_MEDIA_RE = re.compile(
    r"""(?:<audio[^>]+src=["']([^"']+)["'])"""
    r"""|(?:<meta[^>]+property=["']og:audio["'][^>]+content=["']([^"']+)["'])"""
    r"""|(?:<meta[^>]+content=["']([^"']+)["'][^>]+property=["']og:audio["'])"""
    r"""|(?:["'](https?://[^"'\s]+\.(?:mp3|m4a|aac|ogg)(?:\?[^"'\s]*)?)["'])""",
    re.I,
)


def _from_html(url: str, html: str) -> str | None:
    for match in _MEDIA_RE.finditer(html):
        candidate = next((g for g in match.groups() if g), "")
        if not candidate:
            continue
        absolute = urljoin(url, candidate)
        if urlsplit(absolute).scheme in ("http", "https"):
            return absolute
    return None


def resolve(url: str, settings: Settings) -> dict[str, Any]:
    hit = _cache.get(url)
    now = time.time()
    if hit and now - hit[0] < CACHE_TTL:
        return {"audio": hit[1], "cached": True}
    audio: str | None = None
    try:
        result = safe_get(url, settings=settings, accept="text/html,*/*")
        if result.status < 400:
            audio = _from_html(result.url or url, result.body.decode("utf-8", errors="replace"))
    except (FetchError, OSError, ValueError) as exc:
        log.info("audio resolve failed for %s: %s", url, exc)
    if audio:
        _cache[url] = (now, audio)
    return {"audio": audio, "cached": False}
