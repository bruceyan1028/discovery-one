"""Read-only mirror of the production collection store into the OSS database.

In dev the production collector and its jobs (RSS / Scrape / Social /
HackerNews / UDA 小红书) keep writing the production-schema MySQL database.
This module copies the collected metadata — title, link, summary, published
time and source — into the OSS pipeline so the workbench can show the same
items. Body and view building deliberately stay in ``app.reader``: the mirror
never copies the production ``body`` column.

The bridge only reads. It is idempotent: the production signal id is the guid,
so a repeated run hits the normal dedupe path.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any
from urllib.parse import quote

from ..collectors import RawItem
from ..config import Settings
from ..db import Database
from ..util import now_ms
from .collect import store_item

log = logging.getLogger("pipeline.mirror")

_ARXIV_ID = re.compile(r"arXiv:\s*([0-9]{4}\.[0-9]{4,5})(?:v\d+)?", re.IGNORECASE)
_PLATFORM_BY_METHOD = {
    "HackerNews": "hn",
    "Xhs": "xhs",
    "Social": "x",
}
_PLATFORM_BY_FORMAT = {
    "论文": "paper",
    "视频": "video",
    "播客": "podcast",
    "推文": "x",
    "笔记": "xhs",
}
_CONTENT_TYPE = {"paper", "video", "podcast", "product"}


def _json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def platform_of(signal: dict[str, Any], source: dict[str, Any]) -> str:
    source_id = str(signal.get("source_id") or "")
    if source_id.startswith("discovery-one-xhs-"):
        return "xhs"
    method = str(source.get("fetch_method") or "")
    if method in _PLATFORM_BY_METHOD:
        return _PLATFORM_BY_METHOD[method]
    fmt = str(signal.get("signal_format") or "").strip()
    return _PLATFORM_BY_FORMAT.get(fmt, "article")


def content_type_of(signal: dict[str, Any], platform: str) -> str:
    raw = str(signal.get("content_type") or "").strip()
    if raw in _CONTENT_TYPE:
        return raw
    if platform in {"paper", "video", "podcast", "product"}:
        return platform
    return "article"


def clean_url(raw: Any, title: Any, summary: Any) -> str:
    """Drop non-links (some sources store the title in ``url``) and repair arXiv."""
    url = str(raw or "").strip()
    if url.startswith(("http://", "https://")) and url != str(title or "").strip():
        return url
    match = _ARXIV_ID.search(str(summary or "")) or _ARXIV_ID.search(str(title or ""))
    if match:
        return f"https://arxiv.org/abs/{match.group(1)}"
    return ""


def _upstream_url(settings: Settings) -> str:
    if settings.mirror_db_url:
        return settings.mirror_db_url
    if not settings.mirror_from_mysql:
        return ""
    host = os.environ.get("MYSQL_HOST", "").strip()
    user = os.environ.get("MYSQL_USER", "").strip()
    database = os.environ.get("MYSQL_DATABASE", "").strip()
    if not (host and user and database):
        return ""
    port = os.environ.get("MYSQL_PORT", "").strip() or "3306"
    password = os.environ.get("MYSQL_PASSWORD", "")
    return f"mysql://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}/{database}"


def _tier(priority: Any) -> str:
    value = str(priority or "").upper()
    return {"P0": "official", "P1": "media"}.get(value, "community")


def ensure_source(db: Database, row: dict[str, Any], platform: str, content_type: str) -> dict[str, Any]:
    """Register the production source in the OSS table (type ``mirror``)."""
    source_id = str(row.get("source_id") or "").strip()
    if not source_id:
        raise ValueError("mirror source is missing source_id")
    name = str(row.get("name") or source_id).strip()
    endpoint = str(row.get("endpoint") or "").strip()
    if endpoint.startswith("{") or endpoint.startswith("["):
        endpoint = str(_json(endpoint).get("link") or endpoint)
    config = {
        "platform": platform,
        "content_type": content_type,
        "mirror": True,
        "cadence": "每日",
        "cadence_minutes": 1440,
    }
    now = now_ms()
    existing = db.query_one(
        "SELECT source_id, type, config FROM sources WHERE source_id=?", (source_id,)
    )
    if existing:
        existing_type = str(existing.get("type") or "mirror")
        existing_config = _json(existing.get("config"))
        if existing_type != "mirror":
            # A source the OSS collectors already own keeps its own feed config;
            # the mirror only fills items (and never body text).
            return {
                "source_id": source_id,
                "name": name,
                "type": existing_type,
                "url": endpoint,
                "tier": _tier(row.get("priority")),
                "config": existing_config,
            }
        values = {
            "name": name,
            "config": json.dumps(config, ensure_ascii=False),
            "updated_at": now,
        }
        if endpoint:
            values["url"] = endpoint
        db.update("sources", {"source_id": source_id}, values)
        return {
            "source_id": source_id,
            "name": name,
            "type": "mirror",
            "url": endpoint,
            "tier": _tier(row.get("priority")),
            "config": config,
        }
    db.insert(
        "sources",
        {
            "source_id": source_id,
            "name": name,
            "type": "mirror",
            "url": endpoint or "https://example.invalid/mirror",
            "tier": _tier(row.get("priority")),
            "enabled": 1,
            "license": "terms-review-required",
            "notes": "生产采集链路镜像；标题与摘要来自生产库，正文由本机 reader 解析。",
            "config": json.dumps(config, ensure_ascii=False),
            "last_fetched_at": 0,
            "last_status": "",
            "last_error": "",
            "created_at": now,
            "updated_at": now,
        },
    )
    return {
        "source_id": source_id,
        "name": name,
        "type": "mirror",
        "url": endpoint,
        "tier": _tier(row.get("priority")),
        "config": config,
    }


def mirror_prod_signals(db: Database, settings: Settings) -> dict[str, Any]:
    """Copy recent production-schema signals into the OSS database."""
    upstream_url = _upstream_url(settings)
    if not upstream_url:
        return {"enabled": False, "reason": "MIRROR_DB_URL/MIRROR_FROM_MYSQL 未配置"}
    days = max(1, int(settings.mirror_lookback_days))
    limit = max(1, int(settings.mirror_max_items))
    cutoff = now_ms() - days * 86400000
    upstream = Database(upstream_url)
    signals = upstream.query(
        "SELECT signal_id, source_id, title, url, published_at, summary, content_type, "
        "signal_format FROM signals WHERE published_at >= ? "
        "ORDER BY published_at DESC LIMIT ?",
        (cutoff, limit),
    )
    source_rows = upstream.query(
        "SELECT source_id, name, endpoint, fetch_method, priority, dimension FROM sources"
    )
    sources = {str(row.get("source_id") or ""): row for row in source_rows}
    stats: dict[str, Any] = {
        "enabled": True,
        "upstream": len(signals),
        "new": 0,
        "duplicate": 0,
        "skipped": 0,
        "sources": [],
    }
    cache: dict[str, dict[str, Any]] = {}
    for signal in signals:
        source_id = str(signal.get("source_id") or "")
        title = str(signal.get("title") or "").strip()
        if not source_id or not title:
            stats["skipped"] += 1
            continue
        row = sources.get(source_id) or {"source_id": source_id, "name": source_id}
        platform = platform_of(signal, row)
        content_type = content_type_of(signal, platform)
        if source_id not in cache:
            cache[source_id] = ensure_source(db, row, platform, content_type)
            stats["sources"].append(source_id)
        source = cache[source_id]
        item = RawItem(
            title=title,
            url=clean_url(signal.get("url"), title, signal.get("summary")),
            summary=str(signal.get("summary") or ""),
            published=signal.get("published_at"),
            content_type=content_type,
            guid=f"mirror:{signal.get('signal_id')}",
            extra={"platform": platform, "mirror": True},
        )
        outcome = store_item(db, source, item, settings)
        if outcome == "new":
            stats["new"] += 1
        elif outcome == "duplicate":
            stats["duplicate"] += 1
        else:
            stats["skipped"] += 1
    log.info(
        "mirrored %s production signals: %s new, %s duplicate",
        stats["upstream"],
        stats["new"],
        stats["duplicate"],
    )
    return stats
