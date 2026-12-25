"""RSS / Atom collector using feedparser on already-fetched bytes."""

from __future__ import annotations

import calendar
import re
from typing import Any

import feedparser

from ..config import Settings
from ..fetch import FetchError, safe_get
from ..util import strip_html
from . import CollectorError, RawItem, clean_items, wechat


def _enclosure(entry: Any) -> str:
    """The episode's audio file, when the feed carries an enclosure."""
    candidates: list[tuple[str, str]] = []
    for link in entry.get("links") or []:
        href = str(link.get("href") or "").strip()
        if href and not str(link.get("type") or "").startswith(("application/pdf", "image/", "video/")):
            candidates.append((str(link.get("rel") or ""), href))
    for enc in entry.get("enclosures") or []:
        href = str(enc.get("href") or enc.get("url") or "").strip()
        if href and not str(enc.get("type") or "").startswith(("application/pdf", "image/", "video/")):
            candidates.append(("enclosure", href))
    for rel, href in candidates:
        lowered = href.lower().split("?")[0]
        if rel == "enclosure" or lowered.endswith((".mp3", ".m4a", ".aac", ".ogg", ".opus")):
            return href
    return ""


def _duration(value: Any) -> int:
    parts = str(value or "").strip().split(":")
    if len(parts) > 3 or any(not re.fullmatch(r"[0-9]{1,6}", n) for n in parts):
        return 0
    return sum(int(n) * 60**i for i, n in enumerate(reversed(parts)))


def parse_feed(body: bytes, *, content_type: str = "article", feed_url: str = "") -> list[RawItem]:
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
        extra: dict[str, Any] = {"audio": audio} if audio else {}
        if wechat.is_feed(feed_url):
            link = wechat.article_url(link or guid)
            if not link:
                continue
            summary = wechat.clean_feed_body(summary)
            content_type = "wechat"
        if content_type == "podcast":
            notes = re.sub(r"<(?:br\s*/?|/p|/div)>", "\n", summary, flags=re.I)
            extra["notes"] = "\n".join(strip_html(line) for line in notes.splitlines())[:15000]
            extra["duration"] = _duration(entry.get("itunes_duration"))
            track = entry.get("podcast_transcript")
            if isinstance(track, dict) and track.get("url"):
                extra["podcast_tracks"] = [{k: str(track.get(k) or "") for k in ("url", "type", "language")}]
        items.append(
            RawItem(
                title=title,
                url=link,
                summary=summary,
                published=published,
                content_type=content_type,
                guid=guid,
                extra=extra,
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
    items = parse_feed(result.body, content_type=config.get("content_type", "article"), feed_url=url)
    if wechat.is_feed(url) and not items:
        raise CollectorError("No valid WeChat articles in feed")
    if exclude_re:
        items = [item for item in items if not exclude_re.search(item.title)]
    return clean_items(items, int(config.get("max_items", 60)))
