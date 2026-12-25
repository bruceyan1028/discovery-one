"""Collection pipeline: fetch, normalize, dedupe, persist."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from dateutil import parser as date_parser

from ..collectors import CollectorError, RawItem, collect
from ..collectors.wechat import article_url
from ..config import Settings
from ..db import Database
from ..util import (
    load_json,
    map_concurrent,
    normalize_text,
    normalize_url,
    now_ms,
    sha256,
    strip_html,
    truncate,
)

log = logging.getLogger("pipeline.collect")

# Sources whose data arrives through a separate delivery channel instead of a
# page fetch. 小红书 rows are registered here for the UI, then filled by
# ``app.pipeline.uda_xhs`` from UDA batches.
DEFERRED_TYPES = {"uda_xhs", "mirror"}

MAX_TITLE = 500
MAX_SUMMARY = 3000
MAX_URL = 1000


def parse_published(value: Any, fallback_ms: int) -> int:
    if value is None or value == "":
        return fallback_ms
    if isinstance(value, (int, float)):
        number = float(value)
        ms = int(number if number > 1e11 else number * 1000)
        return ms if 0 < ms <= fallback_ms + 2 * 86400000 else fallback_ms
    try:
        dt = date_parser.parse(str(value))
        if dt.tzinfo is None:
            from datetime import timezone

            dt = dt.replace(tzinfo=timezone.utc)
        ms = int(dt.timestamp() * 1000)
        if ms <= 0 or ms > fallback_ms + 2 * 86400000:
            return fallback_ms
        return ms
    except (ValueError, OverflowError, TypeError):
        return fallback_ms


def build_keys(source_id: str, item: RawItem) -> tuple[str, str]:
    if item.guid.startswith(("hn:", "xhs:")) and item.extra.get("platform") in ("hn", "xhs"):
        native = sha256(f"{source_id}|{item.guid}")
        return native, native
    normalized_url = article_url(item.url) or normalize_url(item.url)
    if normalized_url:
        url_key = sha256(normalized_url)
    else:
        url_key = sha256(f"no-url|{source_id}|{item.guid or normalize_text(item.title)}")
    basis = item.guid or normalized_url or normalize_text(item.title)
    dedup_key = sha256(f"{source_id}|{basis}")
    return url_key, dedup_key


def store_item(
    db: Database,
    source: dict[str, Any],
    item: RawItem,
    settings: Settings,
    fetched_at: int | None = None,
) -> str:
    """Persist one item. Returns ``new`` or ``duplicate``."""
    fetched_at = fetched_at or now_ms()
    title = truncate(strip_html(item.title), MAX_TITLE)
    if not title:
        return "skipped"
    summary = truncate(strip_html(item.summary), MAX_SUMMARY)
    url = truncate((item.url or "").strip(), MAX_URL)
    source_id = str(source["source_id"])
    source_config = source.get("config") or {}
    date_policy = str(source_config.get("date_policy") or "fetch_time").lower()
    # A card without a real date must not inherit the fetch time: that is how
    # old posts become today's news. Ranking/list sources that are inherently
    # current can opt into `fetch_time`.
    fallback_ms = fetched_at if date_policy == "fetch_time" else fetched_at - 30 * 86400000
    url_key, dedup_key = build_keys(source_id, item)

    existing = db.query_one(
        "SELECT signal_id, published_at FROM signals WHERE url_key=? OR dedup_key=?",
        (url_key, dedup_key),
    )
    if existing:
        # Older collectors sometimes stored the fetch time when a card had no
        # parsed date. When the source now supplies a real date, repair the
        # existing row instead of leaving a month-old story looking fresh.
        if item.published not in (None, ""):
            published_at = parse_published(item.published, fallback_ms)
            current = int(existing.get("published_at") or 0)
            if published_at < current:
                db.update("signals", {"signal_id": existing["signal_id"]}, {"published_at": published_at})
        return "duplicate"

    published_at = parse_published(item.published, fallback_ms)
    from ..taxonomy.engine import detect_lang

    extra = item.extra
    if extra and (item.content_type in ("social", "podcast") or extra.get("platform") in ("hn", "xhs")):
        extra = {"pending": True, **extra}
    row = {
        "signal_id": uuid.uuid4().hex,
        "source_id": source_id,
        "url": url,
        "url_key": url_key,
        "dedup_key": dedup_key,
        "title": title,
        "summary": summary,
        "content_type": (item.content_type or source.get("config", {}).get("content_type") or "article")[:40],
        "lang": detect_lang(f"{title}\n{summary}"),
        "regions": "",
        "published_at": published_at,
        "fetched_at": fetched_at,
        "topics": "[]",
        "entities": "[]",
        "evidence": "[]",
        "relevance": 0.0,
        # collector extras (podcast enclosure, X media) ride in analysis until
        # the analyzer merges them with the taxonomy result
        "analysis": json.dumps(extra, ensure_ascii=False, separators=(",", ":")) if extra else "{}",
    }
    try:
        db.insert("signals", row)
    except Exception as exc:  # unique constraint race or duplicate source row
        text = str(exc).lower()
        if "unique" in text or "duplicate" in text:
            return "duplicate"
        raise
    return "new"


def _prepare_source(source: dict[str, Any]) -> dict[str, Any]:
    source = dict(source)
    source["config"] = load_json(source.get("config"), {})
    return source


def cadence_minutes(source: dict[str, Any]) -> int:
    """Per-source collection interval in minutes; 0 means every run.

    Production cadence rules travel with the source: HN and XHS are daily
    (1440), realtime feeds leave it unset. The value lives next to the feed
    config so the worker can throttle without a second scheduler.
    """
    config = load_json(source.get("config"), {})
    if not isinstance(config, dict):
        return 0
    for key in ("cadence_minutes", "cadence"):
        raw = config.get(key)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return 0


def _within_cadence(source: dict[str, Any], at_ms: int) -> bool:
    minutes = cadence_minutes(source)
    if not minutes:
        return False
    last = int(source.get("last_fetched_at") or 0)
    if not last or str(source.get("last_status") or "") != "ok":
        return False
    return last + minutes * 60000 > at_ms


def _fetch_source(source: dict[str, Any], settings: Settings) -> dict[str, Any]:
    """Network-only half of a collection round; safe to run concurrently."""
    source = _prepare_source(source)
    started = now_ms()
    try:
        items: list[RawItem] | None = collect(source, settings)
    except (CollectorError, ValueError) as exc:
        return {"source": source, "started": started, "items": None, "error": str(exc)}
    except Exception as exc:
        log.exception("unexpected collector failure for %s", source["source_id"])
        return {
            "source": source,
            "started": started,
            "items": None,
            "error": f"{type(exc).__name__}: {exc}",
        }
    if source.get("type") == "x_api":
        from ..social import filter_items

        items = filter_items(items, source, settings)
    return {"source": source, "started": started, "items": items, "error": None}


def _store_source(db: Database, settings: Settings, fetched: dict[str, Any]) -> dict[str, Any]:
    """Database half of a collection round; runs on the calling thread."""
    source = fetched["source"]
    started = fetched["started"]
    error = fetched["error"]
    if error is not None:
        db.update(
            "sources",
            {"source_id": source["source_id"]},
            {"last_fetched_at": started, "last_status": "error", "last_error": str(error)[:1000], "updated_at": started},
        )
        return {"source_id": source["source_id"], "status": "error", "error": error, "new": 0, "duplicate": 0}

    items = fetched["items"] or []
    new = duplicate = skipped = 0
    for item in items:
        outcome = store_item(db, source, item, settings, started)
        if outcome == "new":
            new += 1
        elif outcome == "duplicate":
            duplicate += 1
        else:
            skipped += 1
    db.update(
        "sources",
        {"source_id": source["source_id"]},
        {"last_fetched_at": started, "last_status": "ok", "last_error": "", "updated_at": started},
    )
    return {
        "source_id": source["source_id"],
        "status": "ok",
        "fetched": len(items),
        "new": new,
        "duplicate": duplicate,
        "skipped": skipped,
    }



def collect_source(db: Database, source: dict[str, Any], settings: Settings) -> dict[str, Any]:
    return _store_source(db, settings, _fetch_source(source, settings))


def collect_all(
    db: Database,
    settings: Settings,
    *,
    source_ids: list[str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    rows = db.query("SELECT * FROM sources WHERE enabled=1 ORDER BY source_id")
    if source_ids:
        wanted = set(source_ids)
        rows = [row for row in rows if row["source_id"] in wanted]
    deferred = [row["source_id"] for row in rows if row.get("type") in DEFERRED_TYPES]
    rows = [row for row in rows if row.get("type") not in DEFERRED_TYPES]
    skipped_cadence: list[str] = []
    if not force:
        at_ms = now_ms()
        kept = []
        for row in rows:
            if _within_cadence(row, at_ms):
                skipped_cadence.append(row["source_id"])
            else:
                kept.append(row)
        rows = kept
    # the network half runs concurrently; every database write stays here
    fetched = map_concurrent(
        lambda row: _fetch_source(row, settings),
        rows,
        settings.collect_concurrency,
    )
    stats: dict[str, Any] = {
        "sources": len(rows),
        "skipped_cadence": skipped_cadence,
        "deferred_sources": deferred,
        "new": 0,
        "duplicate": 0,
        "errors": [],
        "results": [],
    }
    for entry in fetched:
        source_id = entry["source"]["source_id"]
        result = _store_source(db, settings, entry)
        stats["results"].append(result)
        stats["new"] += result.get("new", 0)
        stats["duplicate"] += result.get("duplicate", 0)
        if result["status"] == "error":
            stats["errors"].append({"source_id": source_id, "error": result.get("error", "")})
            log.warning("source %s failed: %s", source_id, result.get("error"))
        else:
            log.info(
                "source %s: %s items, %s new, %s duplicate",
                source_id,
                result.get("fetched"),
                result.get("new"),
                result.get("duplicate"),
            )
    return stats
