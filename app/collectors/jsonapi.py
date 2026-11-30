"""JSON API collector for public, unauthenticated JSON endpoints."""

from __future__ import annotations

import json
from typing import Any

from ..config import Settings
from ..fetch import FetchError, safe_get
from . import CollectorError, RawItem, clean_items


def dig(value: Any, path: str) -> Any:
    """Walk a dotted path such as ``data.items``; supports list indices."""
    current = value
    for part in [p for p in (path or "").split(".") if p]:
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            current = current[index] if index < len(current) else None
        else:
            return None
    return current


def coerce_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict):
        for key in ("text", "title", "name", "value"):
            if key in value:
                return coerce_text(value[key])
    return ""


def parse_json_items(payload: Any, config: dict[str, Any]) -> list[RawItem]:
    items_path = config.get("items_path", "")
    raw_items = dig(payload, items_path) if items_path else payload
    if isinstance(raw_items, dict):
        for key in ("items", "results", "data", "hits", "entries"):
            if isinstance(raw_items.get(key), list):
                raw_items = raw_items[key]
                break
    if not isinstance(raw_items, list):
        raise CollectorError(f"items_path {items_path!r} did not resolve to a list")

    title_field = config.get("title_field", "title")
    url_field = config.get("url_field", "url")
    summary_field = config.get("summary_field", "summary")
    published_field = config.get("published_field", "published_at")
    guid_field = config.get("guid_field", "id")
    url_template = config.get("url_template", "")
    base_url = config.get("base_url", "")
    content_type = config.get("content_type", "article")

    items: list[RawItem] = []
    for row in raw_items:
        if not isinstance(row, dict):
            continue
        title = coerce_text(dig(row, title_field))
        url = coerce_text(dig(row, url_field))
        if not url and url_template:
            url = url_template.format(**{k: coerce_text(v) for k, v in row.items()})
        if url and base_url and url.startswith("/"):
            url = base_url.rstrip("/") + url
        if not title:
            continue
        items.append(
            RawItem(
                title=title,
                url=url,
                summary=coerce_text(dig(row, summary_field)),
                published=dig(row, published_field),
                content_type=content_type,
                guid=coerce_text(dig(row, guid_field)),
            )
        )
    return items


def collect_jsonapi(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    url = source.get("url") or ""
    config = source.get("config") or {}
    try:
        result = safe_get(url, settings=settings, accept="application/json")
    except FetchError as exc:
        raise CollectorError(f"{exc.code}: {exc}") from exc
    if result.status >= 400:
        raise CollectorError(f"HTTP {result.status} for {url}")
    try:
        payload = json.loads(result.body.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise CollectorError(f"invalid JSON: {exc}") from exc
    return clean_items(parse_json_items(payload, config), int(config.get("max_items", 60)))
