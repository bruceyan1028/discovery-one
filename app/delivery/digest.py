"""Shared daily digest payload for Webhook and email delivery."""

from __future__ import annotations

import html
from typing import Any

from ..config import Settings
from ..db import Database
from ..query import list_channels, search_signals
from ..util import day_key, format_ms, now_ms, truncate


def build_digest(db: Database, settings: Settings, *, limit: int = 12, hours: int = 24) -> dict[str, Any]:
    since = now_ms() - hours * 3600000
    channels = [channel for channel in list_channels(db) if channel["status"] == "active"]
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for channel in channels:
        result = search_signals(
            db,
            settings=settings,
            channel=channel["channel_id"],
            since=since,
            limit=limit,
            compact=True,
        )
        for signal in result["signals"]:
            if signal["signal_id"] in seen:
                continue
            seen.add(signal["signal_id"])
            source = signal.get("source") or {}
            items.append(
                {
                    "signal_id": signal["signal_id"],
                    "title": signal.get("title") or "",
                    "url": signal.get("url") or "",
                    "source": source.get("name") or source.get("id") or "",
                    "source_id": source.get("id") or "",
                    "published": signal.get("published_at") or "",
                    "summary": truncate(signal.get("summary") or "", 220),
                    "content_type": signal.get("content_type") or "article",
                    "channel": channel["name"],
                    "channel_id": channel["channel_id"],
                }
            )
            if len(items) >= limit:
                break
        if len(items) >= limit:
            break

    day = day_key(now_ms(), settings.tz)
    return {
        "title": f"Discovery Lite 日报 · {day}",
        "day": day,
        "generated_at": format_ms(now_ms(), settings.tz),
        "count": len(items),
        "items": items,
    }


def render_markdown(digest: dict[str, Any]) -> str:
    lines = [f"# {digest['title']}", ""]
    if not digest["items"]:
        lines.append("这个时间窗内没有匹配的信号。")
    for item in digest["items"]:
        title = item["title"]
        if item.get("url"):
            title = f"[{title}]({item['url']})"
        meta = " · ".join(part for part in (item.get("source"), item.get("published")) if part)
        lines.append(f"- {title}")
        if meta:
            lines.append(f"  {meta}")
        if item.get("summary"):
            lines.append(f"  {item['summary']}")
    lines.extend(["", "只含标题、短摘要与原文链接。"])
    return "\n".join(lines)


def render_html(digest: dict[str, Any]) -> str:
    rows = []
    for item in digest["items"]:
        title = html.escape(item["title"])
        if item.get("url"):
            title = f'<a href="{html.escape(item["url"], quote=True)}">{title}</a>'
        meta = " · ".join(
            html.escape(part) for part in (item.get("source"), item.get("published")) if part
        )
        summary = html.escape(item.get("summary") or "")
        rows.append(
            f'<li style="margin:0 0 16px">{title}'
            f'<div style="color:#666;font-size:12px">{meta}</div>'
            f'<p style="margin:4px 0 0;color:#444">{summary}</p></li>'
        )
    body = "".join(rows) or "<li>这个时间窗内没有匹配的信号。</li>"
    return (
        "<!doctype html><html><body style=\"font-family:system-ui,-apple-system,sans-serif;"
        "max-width:720px;margin:24px auto;line-height:1.6;color:#111\">"
        f"<h1 style=\"font-size:22px\">{html.escape(digest['title'])}</h1>"
        f"<ul style=\"padding-left:20px\">{body}</ul>"
        "<p style=\"color:#777;font-size:12px\">只含标题、短摘要与原文链接。</p>"
        "</body></html>"
    )
