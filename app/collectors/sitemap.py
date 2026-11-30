"""Sitemap collector.

Sitemap entries carry no titles, so the title is derived from the URL slug.
This collector is only useful for sites whose URLs are descriptive.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import unquote, urlparse

from ..config import Settings
from ..fetch import FetchError, safe_get
from . import CollectorError, RawItem, clean_items

MAX_CHILD_SITEMAPS = 5


def _parse_xml(body: bytes) -> ET.Element:
    if b"<!DOCTYPE" in body[:4096] or b"<!ENTITY" in body[:4096]:
        raise CollectorError("sitemap with DTD/entities is rejected")
    try:
        return ET.fromstring(body)
    except ET.ParseError as exc:
        raise CollectorError(f"invalid XML: {exc}") from exc


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_sitemap(body: bytes) -> tuple[str, list[dict[str, Any]]]:
    root = _parse_xml(body)
    kind = _local(root.tag)
    rows: list[dict[str, Any]] = []
    for node in root:
        entry: dict[str, Any] = {}
        for child in node:
            name = _local(child.tag)
            if name in {"loc", "lastmod", "title"}:
                entry[name] = (child.text or "").strip()
        if entry.get("loc"):
            rows.append(entry)
    return kind, rows


def _title_from_url(url: str) -> str:
    path = urlparse(url).path.rstrip("/")
    slug = unquote(path.rsplit("/", 1)[-1] if path else "")
    slug = re.sub(r"[-_]+", " ", slug)
    return slug.strip()[:300]


def collect_sitemap(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    url = source.get("url") or ""
    config = source.get("config") or {}
    pattern = config.get("url_pattern")
    regex = re.compile(pattern) if pattern else None
    limit = int(config.get("max_items", 60))
    content_type = config.get("content_type", "page")

    pending = [url]
    seen: set[str] = set()
    items: list[RawItem] = []
    while pending and len(items) < limit:
        current = pending.pop(0)
        if current in seen:
            continue
        seen.add(current)
        try:
            result = safe_get(current, settings=settings, accept="application/xml, text/xml")
        except FetchError as exc:
            raise CollectorError(f"{exc.code}: {exc}") from exc
        if result.status >= 400:
            raise CollectorError(f"HTTP {result.status} for {current}")
        kind, rows = parse_sitemap(result.body)
        if kind == "sitemapindex":
            for row in rows[:MAX_CHILD_SITEMAPS]:
                if row["loc"] not in seen:
                    pending.append(row["loc"])
            continue
        for row in rows:
            loc = row["loc"]
            if regex and not regex.search(loc):
                continue
            items.append(
                RawItem(
                    title=row.get("title") or _title_from_url(loc),
                    url=loc,
                    published=row.get("lastmod"),
                    content_type=content_type,
                )
            )
            if len(items) >= limit:
                break
    return clean_items(items, limit)
