"""Daily and weekly briefs: Markdown for archives, HTML for the static site."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from . import site
from .config import Settings
from .db import Database
from .query import (
    list_briefs,
    list_channels,
    search_signals,
    signal_to_dict,
)
from .util import day_key, format_ms, now_ms, parse_day_ms, sha256, truncate

log = logging.getLogger("brief")

KIND_LABELS = {"daily": "日报", "weekly": "周报"}


def _window(kind: str, day: str | None, settings: Settings) -> tuple[int, int, str]:
    if kind == "weekly":
        end = now_ms()
        start = end - 7 * 86400000
        day_key_value = day or day_key(end, settings.tz)
        return start, end, day_key_value
    if day:
        start = parse_day_ms(day, settings.tz)
        end = start + 86400000
    else:
        end = now_ms()
        start = end - 86400000
        day = day_key(end, settings.tz)
    return start, end, day or day_key(end, settings.tz)


def _collect_sections(
    db: Database,
    settings: Settings,
    start: int,
    end: int,
    per_channel: int,
) -> tuple[list[dict[str, Any]], set[str]]:
    sections: list[dict[str, Any]] = []
    seen: set[str] = set()
    for channel in list_channels(db):
        if channel["status"] != "active":
            continue
        result = search_signals(
            db,
            settings=settings,
            channel=channel["channel_id"],
            since=start,
            until=end,
            limit=per_channel,
            compact=True,
        )
        signals = result["signals"]
        if not signals:
            continue
        sections.append(
            {
                "channel_id": channel["channel_id"],
                "name": channel["name"],
                "description": channel["description"],
                "signals": signals,
            }
        )
        seen.update(signal["signal_id"] for signal in signals)

    # A short "other" section keeps an ungoverned feed from disappearing.
    rows = db.query(
        "SELECT s.* FROM signals s WHERE s.published_at >= ? AND s.published_at <= ? "
        "AND NOT EXISTS (SELECT 1 FROM channel_entries ce WHERE ce.signal_id=s.signal_id) "
        "ORDER BY s.relevance DESC, s.published_at DESC LIMIT 5",
        (start, end),
    )
    if rows:
        sources = {row["source_id"]: row for row in db.query("SELECT source_id, name, tier FROM sources")}
        signals = [signal_to_dict(row, settings=settings, sources=sources, compact=True) for row in rows]
        sections.append(
            {
                "channel_id": "_other",
                "name": "其他信号",
                "description": "未进入任何频道的条目，供校准规则。",
                "signals": signals,
            }
        )
        seen.update(signal["signal_id"] for signal in signals)
    return sections, seen


def render_markdown(data: dict[str, Any]) -> str:
    lines = [f"# {data['title']}", "", f"> {data['subtitle']}", ""]
    if not data["sections"]:
        lines.append("_这个时间窗内没有匹配的信号。_")
    for section in data["sections"]:
        lines.append(f"## {section['name']}")
        lines.append("")
        for signal in section["signals"]:
            source = (signal.get("source") or {}).get("name") or ""
            head = f"- **[{(signal['title'])}]({signal.get('url') or ''})** — {source} · {signal.get('published_at', '')}"
            lines.append(head)
            summary = truncate(signal.get("summary", ""), 180)
            if summary:
                lines.append(f"  {summary}")
        lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(
        "由 Discovery Lite 生成。只包含标题、摘要与原文链接；示例数据为合成内容。"
    )
    return "\n".join(lines).strip() + "\n"


def render_html(data: dict[str, Any], settings: Settings) -> str:
    sections_html = []
    for section in data["sections"]:
        items = []
        for signal in section["signals"]:
            source = (signal.get("source") or {}).get("name") or ""
            items.append(
                f"""<li><a href="../signals/{site.e(signal["signal_id"])}.html"><strong>{site.e(signal["title"])}</strong></a>
<div class="meta">{site.e(source)} · {site.e(signal.get("published_at", ""))} {f' · <a href="{site.e(signal.get("url"))}" target="_blank" rel="noopener noreferrer nofollow">原文 ↗</a>' if signal.get("url") else ''}</div>
<p class="meta">{site.e(truncate(signal.get("summary", ""), 220))}</p></li>"""
            )
        sections_html.append(
            f"""<h2>{site.e(section["name"])} <small>{len(section["signals"])} 条</small></h2>
<p class="meta">{site.e(section["description"])}</p>
<ul>{''.join(items)}</ul>"""
        )
    body = f"""<div class="breadcrumb"><a href="../index.html">← 首页</a> / 日报</div>
<div class="kicker">{site.e(data["kind_label"])}</div>
<h1 class="detail-title">{site.e(data["title"])}</h1>
<p class="detail-summary">{site.e(data["subtitle"])}</p>
<div class="prose">{''.join(sections_html) or '<div class="empty">这个时间窗内没有匹配的信号。</div>'}</div>
<p class="meta" style="margin-top:28px">由 Discovery Lite 生成 · 只含标题、摘要与原文链接</p>"""
    return site.page(data["title"], body, settings, prefix="../", active="brief", description=data["subtitle"])


def _write_brief_index(db: Database, settings: Settings) -> None:
    rows = list_briefs(db, limit=40)
    items = "".join(
        f"""<li><a href="{site.e(Path(row["html_path"]).name)}"><strong>{site.e(row["title"])}</strong></a>
<div class="meta">{site.e(row["kind"])} · {site.e(row["day"])}</div></li>"""
        for row in rows
    ) or '<div class="empty">还没有日报。运行 make brief。</div>'
    body = f"""<div class="kicker">Archive</div>
<h1 class="detail-title">日报与周报</h1>
<p class="lede">每份日报只保留标题、摘要与原文链接，便于归档与检索。</p>
<div class="section-head"><h2>归档</h2><span class="hint">{len(rows)} 份</span></div>
<div class="list"><ul class="prose" style="padding:16px 20px">{items}</ul></div>"""
    target = settings.site_dir / "briefs"
    target.mkdir(parents=True, exist_ok=True)
    (target / "index.html").write_text(
        site.page("日报与周报", body, settings, prefix="../", active="brief"), encoding="utf-8"
    )


def build_brief(
    db: Database,
    settings: Settings,
    *,
    kind: str = "daily",
    day: str | None = None,
    per_channel: int = 8,
) -> dict[str, Any]:
    kind = kind if kind in KIND_LABELS else "daily"
    settings.ensure_dirs()
    start, end, day_value = _window(kind, day, settings)
    sections, seen = _collect_sections(db, settings, start, end, per_channel)
    kind_label = KIND_LABELS[kind]
    title = f"Discovery Lite {kind_label} · {day_value}"
    subtitle = (
        f"时间窗 {format_ms(start, settings.tz)} → {format_ms(end, settings.tz)} · "
        f"{len(sections)} 个板块 · {len(seen)} 条信号"
    )
    data = {
        "kind": kind,
        "kind_label": kind_label,
        "day": day_value,
        "title": title,
        "subtitle": subtitle,
        "window_start": start,
        "window_end": end,
        "sections": sections,
        "signal_count": len(seen),
        "generated_at": now_ms(),
    }
    markdown = render_markdown(data)
    html = render_html(data, settings)
    payload = None
    if kind == "daily":
        from .scoring.daily import build_daily_payload

        payload = build_daily_payload(db, settings, start, end, date=day_value)

    briefs_dir = settings.site_dir / "briefs"
    briefs_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{kind}-{day_value}"
    (briefs_dir / f"{stem}.md").write_text(markdown, encoding="utf-8")
    html_name = f"{stem}.html"
    (briefs_dir / html_name).write_text(html, encoding="utf-8")

    brief_id = sha256(f"{kind}|{day_value}")[:32]
    db.upsert(
        "briefs",
        {"brief_id": brief_id},
        {
            "kind": kind,
            "day": day_value,
            "title": title,
            "markdown": markdown,
            "html_path": f"briefs/{html_name}",
            "created_at": data["generated_at"],
            "payload": json.dumps(payload, ensure_ascii=False) if payload is not None else None,
        },
    )
    _write_brief_index(db, settings)
    log.info("brief %s %s: %s sections, %s signals", kind, day_value, len(sections), len(seen))
    return {
        "brief_id": brief_id,
        "kind": kind,
        "day": day_value,
        "html_path": str(briefs_dir / html_name),
        "markdown_path": str(briefs_dir / f"{stem}.md"),
        "sections": len(sections),
        "signals": len(seen),
    }


def build_daily(db: Database, settings: Settings, *, day: str | None = None, per_channel: int = 8) -> dict[str, Any]:
    return build_brief(db, settings, kind="daily", day=day, per_channel=per_channel)


def build_weekly(db: Database, settings: Settings, *, day: str | None = None, per_channel: int = 12) -> dict[str, Any]:
    return build_brief(db, settings, kind="weekly", day=day, per_channel=per_channel)


def latest_brief_signal(db: Database, settings: Settings, kind: str = "daily") -> dict[str, Any] | None:
    row = db.query_one(
        "SELECT markdown, html_path, title, day FROM briefs WHERE kind=? ORDER BY created_at DESC LIMIT 1",
        (kind,),
    )
    return dict(row) if row else None
