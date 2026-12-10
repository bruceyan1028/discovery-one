"""RSS / Atom collector using feedparser on already-fetched bytes."""

from __future__ import annotations

import calendar
import re
from typing import Any

import feedparser

from ..config import Settings
from ..fetch import FetchError, safe_get
from . import CollectorError, RawItem, clean_items


def _enclosure(entry: Any) -> str:
    """The episode's audio file, when the feed carries an enclosure."""
    candidates: list[tuple[str, str]] = []
    for link in entry.get("links") or []:
        href = str(link.get("href") or "").strip()
        if href:
            candidates.append((str(link.get("rel") or ""), href))
    for enc in entry.get("enclosures") or []:
        href = str(enc.get("href") or enc.get("url") or "").strip()
        if href:
            candidates.append(("enclosure", href))
    for rel, href in candidates:
        lowered = href.lower().split("?")[0]
        if rel == "enclosure" or lowered.endswith((".mp3", ".m4a", ".aac", ".ogg", ".opus")):
            return href
    return ""


def parse_feed(body: bytes, *, content_type: str = "article") -> list[RawItem]:
    parsed = feedparser.parse(body)
    if parsed.bozo and not parsed.entries:
        raise CollectorError(f"not a valid feed: {getattr(parsed, 'bozo_exception', 'unknown')}")
    items: list[RawItem] = []
    for entry in parsed.entries:
        link = str(entry.get("link") or "").strip()
        title = str(entry.get("title") or "").strip()
        if not title:
            continue
        summary = str(entry.get("summary") or entry.get("description") or "").strip()
        published: Any = entry.get("published") or entry.get("updated")
        if entry.get("published_parsed") or entry.get("updated_parsed"):
            parsed_time = entry.get("published_parsed") or entry.get("updated_parsed")
            try:
                published = calendar.timegm(parsed_time) * 1000
            except (TypeError, ValueError, OverflowError):
                pass
        guid = str(entry.get("id") or "").strip()
        audio = _enclosure(entry)
        items.append(
            RawItem(
                title=title,
                url=link,
                summary=summary,
                published=published,
                content_type=content_type,
                guid=guid,
                extra={"audio": audio} if audio else {},
            )
        )
    return items


def collect_rss(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    url = source.get("url") or ""
    config = source.get("config") or {}
    title_exclude = str(config.get("title_exclude_regex") or "")
    try:
        exclude_re = re.compile(title_exclude, re.I) if title_exclude else None
    except re.error:
        exclude_re = None
    # Some feeds (notably podcasts) exceed the global byte or time budget,
    # so a source may override either limit through its own config.
    max_bytes = int(config.get("max_bytes") or 0) or None
    timeout = float(config.get("timeout") or 0) or None
    try:
        result = safe_get(
            url,
            settings=settings,
            accept="application/rss+xml, application/atom+xml, application/xml, text/xml",
            max_bytes=max_bytes,
            timeout=timeout,
        )
    except FetchError as exc:
        raise CollectorError(f"{exc.code}: {exc}") from exc
    if result.status >= 400:
        raise CollectorError(f"HTTP {result.status} for {url}")
    items = parse_feed(result.body, content_type=config.get("content_type", "article"))
    if exclude_re:
        items = [item for item in items if not exclude_re.search(item.title)]
    return clean_items(items, int(config.get("max_items", 60)))
