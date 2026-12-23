"""Build the Discovery One workbench snapshot.

One JSON document per pipeline run, written to ``site/data/discovery-one.json`` and
optionally inlined into the single-file frontend build. Read-only panels (daily,
articles, channels, sources) consume it; long-tail reads and writes stay on the
HTTP API.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .config import Settings
from .covers import view_cover, youtube_cover
from .db import Database
from .papers import FLOOR as PAPER_FLOOR
from .query import format_ms, list_channels, list_sources
from .reader.platforms import clean_summary
from .relevance import FLOOR as RELEVANCE_FLOOR
from .util import load_json

SCHEMA = "discovery-one.snapshot"
VERSION = 1

CATS: list[tuple[str, str]] = [
    ("article", "网页"),
    ("wechat", "公众号"),
    ("paper", "论文"),
    ("video", "视频"),
    ("podcast", "播客"),
    ("x", "X"),
    ("hn", "Hacker News"),
    ("xhs", "小红书"),
]

_CONTENT_CAT = {
    "article": "article",
    "paper": "paper",
    "podcast": "podcast",
    "video": "video",
    "thread": "x",
    "post": "x",
    "tweet": "x",
    "note": "xhs",
    "hn": "hn",
    "wechat": "wechat",
    "policy": "article",
    "product": "article",
}

_SOURCE_CAT = {
    "x_api": "x",
    "youtube_api": "video",
    "rss": "article",
    "jina": "article",
    "jsonapi": "article",
    "html_list": "article",
    "sitemap": "article",
    "browser": "article",
}

_VIEW = {
    "article": "essay",
    "wechat": "essay",
    "paper": "paper",
    "video": "video",
    "podcast": "podcast",
    "x": "thread",
    "hn": "essay",
    "xhs": "note",
}

_TONES = [
    "#9ab8e0",
    "#a3b8c9",
    "#c79ad6",
    "#8fd0c0",
    "#d49a94",
    "#e8a49c",
    "#c9a3d8",
    "#f0b27a",
    "#a3b5b0",
    "#b5a3d8",
]

MCP_TOOL_LABELS = {
    "search_signals": "按频道 / 地区 / 主题 / 时间检索信号",
    "get_signal": "读取一条信号的摘要、实体与频道归属",
    "list_channels": "列出频道及信号数量",
    "get_channel": "读取一个频道的最新信号",
    "stats": "按频道 / 地区 / 类型 / 主题 / 实体聚合计数",
    "list_sources": "列出信源、类型、层级与抓取状态",
    "get_brief": "读取最新日报或周报",
    "list_briefs": "列出最近的日报与周报",
    "list_entities": "列出词表实体与信号数量",
    "get_tracked_entity": "读取一个实体的最新信号",
}


def mcp_tools() -> list[dict[str, str]]:
    """The tools the MCP endpoint really serves (single source of truth)."""
    from .mcp_server import tool_definitions

    return [
        {"name": tool["name"], "desc": MCP_TOOL_LABELS.get(tool["name"], tool["description"])}
        for tool in tool_definitions()
    ]

SKILL_SCOPES = ["daily:read", "sources:read", "push:send"]


def skill_manifest() -> dict[str, Any]:
    """The Agent Skill manifest, shared by the snapshot and GET /api/skill/manifest."""
    from . import __version__

    return {
        "name": "discovery-one",
        "version": f"skill-{__version__}",
        "description": "读取今日日报与信号，搜索信源与频道，并把摘要推送到已配置的渠道。",
        "endpoint": "/api/skill/manifest",
        "auth": {"read": "none", "write": "bearer ADMIN_TOKEN"},
        "scopes": SKILL_SCOPES,
        "tools": mcp_tools(),
        "http": [
            {"method": "GET", "path": "/api/daily", "scope": "daily:read"},
            {"method": "GET", "path": "/api/signals", "scope": "daily:read"},
            {"method": "GET", "path": "/api/signals/{id}", "scope": "daily:read"},
            {"method": "GET", "path": "/api/sources", "scope": "sources:read"},
            {"method": "GET", "path": "/api/channels", "scope": "sources:read"},
            {"method": "POST", "path": "/api/delivery/push", "scope": "push:send"},
        ],
    }


def _tone(key: str) -> str:
    return _TONES[sum(key.encode("utf-8")) % len(_TONES)]


def _mark(name: str) -> str:
    text = (name or "?").strip()
    return text[:1].upper() if text else "?"


def _logo(source: dict[str, Any]) -> str | None:
    """The source avatar path kept beside the source (web/public/logos/sources/…)."""
    config = source.get("config") or {}
    value = str(config.get("logo") or "").strip()
    return value or None


_FEED_SEGMENTS = {"feed", "feeds", "rss", "atom", "rss.xml", "feed.xml", "atom.xml", "index.xml"}


def _website(source: dict[str, Any]) -> str:
    """The page a reader should land on, never a feed endpoint.

    ``config.website`` (set by onboarding or OPML) wins; otherwise feed-looking
    URLs are reduced to the site itself, and already human URLs (channel or
    profile pages) are kept as they are.
    """
    from urllib.parse import urlsplit, urlunsplit

    config = source.get("config") or {}
    explicit = str(config.get("website") or "").strip()
    if explicit:
        return explicit
    url = str(source.get("url") or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    host = parts.netloc.lower()
    raw_segments = [seg for seg in parts.path.split("/") if seg]
    segments = [seg.lower() for seg in raw_segments]
    feedish = any(seg in _FEED_SEGMENTS or seg.endswith(".xml") for seg in segments)
    if host.startswith("rss.") and host.endswith("arxiv.org"):
        # rss.arxiv.org/rss/cs.AI -> arxiv.org/list/cs.AI
        tail = [seg for seg, low in zip(raw_segments, segments, strict=True) if low != "rss"]
        return f"https://arxiv.org/list/{'/'.join(tail)}" if tail else "https://arxiv.org/"
    if not feedish:
        return url
    root = urlunsplit((parts.scheme or "https", parts.netloc, "/", "", ""))
    return root


def _platform(source: dict[str, Any]) -> str:
    config = source.get("config") or {}
    explicit = str(config.get("platform") or "").strip()
    if explicit in _VIEW:
        return explicit
    url = str(source.get("url") or "").lower()
    if "mp.weixin.qq.com" in url:
        return "wechat"
    if "news.ycombinator.com" in url:
        return "hn"
    if "xiaohongshu.com" in url:
        return "xhs"
    return _SOURCE_CAT.get(str(source.get("type") or ""), "article")


def _cat_for(source: dict[str, Any], content_type: str) -> str:
    platform = _platform(source)
    if platform != "article":
        return platform
    return _CONTENT_CAT.get((content_type or "").strip().lower(), "article")


def _fresh(last_fetched: int, now: int) -> str:
    if not last_fetched:
        return "—"
    minutes = max(0, int((now - last_fetched) / 60000))
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 48:
        return f"{hours}h"
    return f"{hours // 24}d"


def _article(
    row: dict[str, Any],
    source: dict[str, Any],
    cat: str,
    settings: Settings,
    now: int,
    dedicated: list[str] | None = None,
) -> dict[str, Any]:
    published = int(row.get("published_at") or 0)
    analysis = load_json(row.get("analysis"), {})
    if not isinstance(analysis, dict):
        analysis = {}
    name = str(source.get("name") or row.get("source_id") or "")
    points = analysis.get("ai_points") or analysis.get("points") or []
    age_hours = max(0.0, (now - published) / 3600000)
    view = load_json(row.get("view_meta"), None)
    # keep the snapshot lean: bodies ride along only for the last week
    if view and age_hours > 7 * 24:
        view = None
    if isinstance(view, dict):
        # the cached view may predate a translation pass: overlay the current
        # Chinese title and the live title/venue so the reader never shows blanks
        if str(analysis.get("title_zh") or "").strip():
            view["titleZh"] = str(analysis["title_zh"])
        view["title"] = row.get("title") or view.get("title") or ""
    return {
        "id": row["signal_id"],
        "cat": cat,
        "source": name,
        "mark": _mark(name),
        "tone": _tone(name),
        "logo": _logo(source),
        # the card's cover: first real image in the reader payload, else a video's own still
        "image": view_cover(view) or (youtube_cover(str(row.get("url") or "")) if cat == "video" else None),
        "age": round(age_hours, 1),
        "title": row.get("title") or "",
        "title_zh": str(analysis.get("title_zh") or ""),
        "summary": clean_summary(row.get("summary") or ""),
        "unread": True,
        "url": row.get("url") or "",
        "published_at": format_ms(published, settings.tz),
        "content_type": row.get("content_type") or "article",
        "view_type": _VIEW.get(cat, "essay"),
        # channel-only sources: the platform and daily feeds must skip these,
        # their channel view keeps them
        "dedicated": list(dedicated or []),
        "score": row.get("score"),
        "ai_points": [str(p) for p in points][:3] if isinstance(points, list) else [],
        "view": view,
    }


def _channels(
    db: Database, now: int, since: int, sources: dict[str, dict[str, Any]], dedicated: dict[str, list[str]]
) -> list[dict[str, Any]]:
    # Every entry in a recompute has the same matched_at. Use the story's
    # publication time and select each channel before applying platform limits.
    entries = db.query(
        "SELECT ce.channel_id, s.signal_id, s.source_id, s.content_type, s.relevance, s.published_at "
        "FROM channel_entries ce JOIN signals s ON s.signal_id=ce.signal_id "
        "WHERE s.published_at >= ? ORDER BY s.published_at DESC, s.signal_id ASC", (since,),
    )
    by_channel: dict[str, list[str]] = {}
    weekly: dict[str, int] = {}
    week = now - 7 * 86400000
    for row in entries:
        cid = row["channel_id"]
        bucket = by_channel.setdefault(cid, [])
        if len(bucket) >= 200:
            continue
        owners = dedicated.get(row["source_id"])
        if owners:
            if cid not in owners:
                continue
        else:
            cat = _cat_for(sources.get(row["source_id"], {}), row.get("content_type") or "article")
            floor = PAPER_FLOOR if cat == "paper" else RELEVANCE_FLOOR
            if float(row.get("relevance") or 0) < floor:
                continue
        bucket.append(row["signal_id"])
        if row["published_at"] >= week:
            weekly[cid] = weekly.get(cid, 0) + 1
    out = []
    for channel in list_channels(db):
        cid = channel["channel_id"]
        out.append(
            {
                "id": cid,
                "label": channel["name"],
                "tone": _tone(cid),
                "blurb": channel["description"],
                "weekly": weekly.get(cid, 0),
                "subs": 0,
                "on": channel["status"] == "active",
                "items": by_channel.get(cid, []),
            }
        )
    return out


def _source_groups(db: Database, settings: Settings, now: int) -> dict[str, Any]:
    week = now - 7 * 86400000
    rows = db.query(
        "SELECT source_id, COUNT(*) AS n FROM signals WHERE published_at >= ? GROUP BY source_id",
        (week,),
    )
    counts = {row["source_id"]: int(row["n"]) for row in rows}
    groups: dict[str, list[dict[str, Any]]] = {cat: [] for cat, _ in CATS}
    for source in list_sources(db):
        cat = _platform(source)
        if cat not in groups:
            cat = "article"
        last_ms = _parse_ms(source.get("last_fetched_at"))
        cadence = str((source.get("config") or {}).get("cadence") or "")
        groups[cat].append(
            {
                "id": source["source_id"],
                "name": source["name"],
                "handle": source["url"],
                "note": source["notes"],
                "cadence": cadence,
                "fresh": _fresh(last_ms, now),
                "count": counts.get(source["source_id"], 0),
                "on": bool(source["enabled"]),
                "logo": _logo(source),
                "website": _website(source),
            }
        )
    for items in groups.values():
        items.sort(key=lambda item: (not item["on"], item["name"].lower()))
    return {
        "groups": [{"cat": cat, "label": label, "items": groups[cat]} for cat, label in CATS],
    }


def _parse_ms(value: Any) -> int:
    if not value:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    try:
        return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return 0


def _daily(
    db: Database, settings: Settings, articles: list[dict[str, Any]], now: int
) -> dict[str, Any]:
    today = datetime.now(ZoneInfo(settings.tz)).strftime("%Y-%m-%d")
    row = db.query_one(
        "SELECT day, payload FROM briefs WHERE kind='daily' AND payload IS NOT NULL "
        "ORDER BY day DESC LIMIT 1"
    )
    payload = load_json(row.get("payload"), {}) if row else {}
    if not isinstance(payload, dict):
        payload = {}
    # hot and top point at signal ids; a signal filtered out by the relevance
    # gate is not on the board, and rendering it would fall back to the first
    # article (the "duplicate hot rows" bug). Only keep entries we can resolve,
    # and never promote a channel-only (dedicated) source into the daily feed.
    ids = {article["id"] for article in articles if not article.get("dedicated") and not article.get("channelOnly")}
    hot = [item for item in payload.get("hot") or [] if item.get("id") in ids]
    # the brief stores name/mark/tone pills; attach each source's avatar at read time
    top = [item for item in payload.get("top") or [] if item.get("id") in ids]
    logos = {str(s["name"]): _logo(s) for s in list_sources(db)}
    for item in top:
        for src in item.get("sources") or []:
            if isinstance(src, dict) and not src.get("logo"):
                src["logo"] = logos.get(str(src.get("name") or ""))
    return {
        "date": payload.get("date") or today,
        "demo": bool(payload.get("demo", False)),
        "hot": hot,
        "keywords": payload.get("keywords") or [],
        "top": top,
        "stocks": payload.get("stocks") or [],
        "today_count": sum(1 for a in articles if a["age"] <= 24 and not a.get("dedicated") and not a.get("channelOnly")),
    }


_DELIVERY_NAMES = {
    "feishu": "飞书",
    "dingtalk": "钉钉",
    "wecom": "企业微信",
    "email": "邮件",
    "webhook": "Webhook",
}


def _delivery(db: Database, settings: Settings) -> dict[str, Any]:
    """Delivery panel state from the database (secrets are masked by panel_view)."""
    from .delivery import panel

    channels = []
    for item in panel.panel_view(db):
        last = item.get("last") or {}
        channels.append(
            {
                "id": item["id"],
                "name": _DELIVERY_NAMES.get(item["id"], item["id"]),
                "enabled": bool(item["enabled"]),
                "config": item["config"],
                "last": {
                    "kind": last.get("kind"),
                    "status": last.get("status"),
                    "detail": last.get("detail"),
                    "created_at": last.get("created_at"),
                }
                if last
                else None,
            }
        )
    return {"channels": channels}


def build_snapshot(
    db: Database,
    settings: Settings,
    *,
    per_cat: int = 200,
    days: int = 30,
) -> dict[str, Any]:
    now = int(time.time() * 1000)
    since = now - days * 86400000
    manifest = skill_manifest()
    rows = db.query(
        "SELECT s.* FROM signals s "
        "WHERE s.published_at >= ? ORDER BY s.published_at / 60000 DESC, "
        "COALESCE(s.score, 0) DESC, s.signal_id ASC LIMIT ?",
        (since, per_cat * len(CATS) * 3),
    )
    sources = {s["source_id"]: s for s in list_sources(db)}
    from .channels import dedicated_source_map

    dedicated = dedicated_source_map(db)
    channels = _channels(db, now, since, sources, dedicated)
    articles: list[dict[str, Any]] = []
    seen: dict[str, int] = {cat: 0 for cat, _ in CATS}
    for row in rows:
        source = sources.get(row["source_id"], {})
        cat = _cat_for(source, row.get("content_type") or "article")
        # Dedicated sources never consume a platform slot. They are included
        # below only when their channel accepted them, including exclusion rules.
        floor = PAPER_FLOOR if cat == "paper" else RELEVANCE_FLOOR
        if dedicated.get(row["source_id"]) or float(row.get("relevance") or 0) < floor:
            continue
        if seen.get(cat, 0) >= per_cat:
            continue
        seen[cat] = seen.get(cat, 0) + 1
        articles.append(_article(row, source, cat, settings, now))

    # Don't lose a low-volume channel behind a busy platform's page limit.
    # Fetch only the missing bodies, using bounded batches on both databases.
    archived = {rid for channel in channels for rid in channel["items"]}
    missing = sorted(archived.difference(a["id"] for a in articles))
    for pos in range(0, len(missing), 200):
        batch = missing[pos:pos + 200]
        marks = ",".join("?" for _ in batch)
        for row in db.query(f"SELECT * FROM signals WHERE signal_id IN ({marks})", batch):
            source = sources.get(row["source_id"], {})
            cat = _cat_for(source, row.get("content_type") or "article")
            card = _article(row, source, cat, settings, now, dedicated.get(row["source_id"]))
            articles.append({**card, "channelOnly": True})

    # note images are baked next to the app so a static mirror can serve them
    from .reader.media import cache_note_media

    cache_note_media(articles, settings)

    return {
        "schema": SCHEMA,
        "version": VERSION,
        "generated_at": datetime.now(ZoneInfo(settings.tz)).isoformat(timespec="seconds"),
        "snapshot_date": datetime.now(ZoneInfo(settings.tz)).strftime("%Y-%m-%d"),
        "counts": {
            "signals": len(articles),
            "sources": len(sources),
            "channels": len(db.query("SELECT channel_id FROM channels")),
        },
        "articles": articles,
        "channels": channels,
        "sources": _source_groups(db, settings, now),
        "daily": _daily(db, settings, articles, now),
        "delivery": _delivery(db, settings),
        "mcp": {"endpoint": "/mcp", "tools": mcp_tools()},
        "skill": {
            "name": manifest["name"],
            "version": manifest["version"],
            "endpoint": manifest["endpoint"],
            "scopes": manifest["scopes"],
            "manifest": "/api/skill/manifest",
        },
    }


def _write_json(path: Path, snapshot: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # "</" is escaped so the document stays safe when inlined into a <script> tag
    payload = json.dumps(snapshot, ensure_ascii=False, indent=2).replace("</", "<\\/")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(payload + "\n", encoding="utf-8")
    tmp.replace(path)


def write_snapshot(db: Database, settings: Settings, *, days: int = 30) -> dict[str, Any]:
    """Write the workbench snapshot next to the app and under site/data.

    The API serves ``site_dir`` as a static root, so ``/app/index.html`` reads
    ``../data/discovery-one.json``; a standalone build (GitHub Pages) reads
    ``./data/discovery-one.json`` from ``site_dir/app``. Writing both keeps a
    single pipeline run usable in either deployment.
    """
    snapshot = build_snapshot(db, settings, days=days)
    canonical = settings.site_dir / "data" / "discovery-one.json"
    _write_json(canonical, snapshot)
    path = canonical
    app_dir = settings.site_dir / "app"
    if (app_dir / "index.html").is_file():
        path = app_dir / "data" / "discovery-one.json"
        _write_json(path, snapshot)
    return {
        "path": str(path),
        "canonical": str(canonical),
        "snapshot_date": snapshot["snapshot_date"],
        "articles": len(snapshot["articles"]),
    }


