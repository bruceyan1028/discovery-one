"""Demo seeding.

Seeds are data, not fixtures: demo sources are real public feeds, demo signals
are synthetic. Seeding is idempotent. ``refresh_signals`` re-dates the synthetic
signals so a demo site always has a fresh 24h window.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from ..config import ROOT, Settings
from ..db import Database
from ..relevance import rule_score
from ..taxonomy.engine import detect_lang, load_taxonomy, tag_text
from ..util import now_ms

log = logging.getLogger("pipeline.seed")

SEEDS = ROOT / "seeds"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _insert_ignore(db: Database, table: str, values: dict[str, Any]) -> bool:
    """Insert a seed row, tolerating a concurrent seeder that won the race."""
    try:
        db.insert(table, values)
        return True
    except Exception as exc:
        text = str(exc).lower()
        if "unique" in text or "duplicate" in text:
            return False
        raise


def seed_sources(db: Database, *, force: bool = False, path: Path | None = None) -> int:
    rows = _read(path or SEEDS / "sources.demo.json")
    count = 0
    for row in rows:
        existing = db.query_one("SELECT source_id, enabled FROM sources WHERE source_id=?", (row["source_id"],))
        values = {
            "name": row["name"],
            "type": row["type"],
            "url": row["url"],
            "tier": row.get("tier", "community"),
            "license": row.get("license", ""),
            "notes": row.get("notes", ""),
            "config": json.dumps(row.get("config") or {}, ensure_ascii=False),
            "updated_at": now_ms(),
        }
        if existing:
            if force:
                values["enabled"] = 1 if row.get("enabled", True) else 0
            db.update("sources", {"source_id": row["source_id"]}, values)
        else:
            now = now_ms()
            _insert_ignore(
                db,
                "sources",
                {
                    "source_id": row["source_id"],
                    **values,
                    "enabled": 1 if row.get("enabled", True) else 0,
                    "last_fetched_at": 0,
                    "last_status": "",
                    "last_error": "",
                    "created_at": now,
                },
            )
            count += 1
    log.info("seeded sources: %s new", count)
    return count


def seed_channels(db: Database, *, path: Path | None = None) -> int:
    rows = _read(path or SEEDS / "channels.demo.json")
    now = now_ms()
    for row in rows:
        channel_id = row["channel_id"]
        values = {
            "name": row["name"],
            "description": row.get("description", ""),
            "status": row.get("status", "active"),
            "regions": ",".join(row.get("regions") or []),
            "sort_order": int(row.get("sort_order", 100)),
            "updated_at": now,
        }
        if db.query_one("SELECT channel_id FROM channels WHERE channel_id=?", (channel_id,)):
            db.update("channels", {"channel_id": channel_id}, values)
        else:
            _insert_ignore(
                db,
                "channels",
                {"channel_id": channel_id, **values, "created_at": now},
            )
        db.execute("DELETE FROM channel_sources WHERE channel_id=?", (channel_id,))
        for mount in row.get("dedicated_sources") or []:
            _insert_ignore(
                db,
                "channel_sources",
                {"channel_id": channel_id, "source_id": mount["source_id"], "note": mount.get("note", "")},
            )
        db.execute("DELETE FROM channel_rules WHERE channel_id=?", (channel_id,))
        for priority, rule in enumerate(row.get("rules") or [], start=1):
            conditions = rule.get("conditions")
            spec: Any = conditions
            extras: dict[str, Any] = {}
            if rule.get("requireInclude"):
                extras["requireInclude"] = rule["requireInclude"]
            if rule.get("sourceIds"):
                extras["sourceIds"] = rule["sourceIds"]
            if extras:
                spec = {**extras, "conditions": conditions}
            _insert_ignore(
                db,
                "channel_rules",
                {
                    "rule_id": rule["rule_id"],
                    "channel_id": channel_id,
                    "name": rule.get("name", ""),
                    "mode": rule.get("mode", "include"),
                    "priority": int(rule.get("priority", priority)),
                    "conditions": json.dumps(spec, ensure_ascii=False),
                    "enabled": 1,
                },
            )
    log.info("seeded channels: %s", len(rows))
    return len(rows)


def seed_demo_signals(db: Database, *, refresh: bool = False, path: Path | None = None) -> int:
    rows = _read(path or SEEDS / "data.demo.json")
    if refresh:
        db.execute("DELETE FROM channel_entries WHERE signal_id LIKE 'demo-%'")
        db.execute("DELETE FROM signals WHERE signal_id LIKE 'demo-%'")
    now = now_ms()
    taxonomy = load_taxonomy()
    inserted = 0
    for row in rows:
        if db.query_one("SELECT signal_id FROM signals WHERE signal_id=?", (row["signal_id"],)):
            continue
        published_at = now + int(float(row.get("published_offset_hours", 0)) * 3600000)
        text = f"{row['title']}\n{row.get('summary', '')}"
        base = tag_text(row["title"], row.get("summary", ""), taxonomy)
        # the lexicon pass also admits demo items into the relevance gate
        relevance = max(0.6, float(base["relevance"]), rule_score(row["title"], row.get("summary", ""), base["topics"], base["entities"]))
        analysis = {"version": 1, "method": "demo", "regions": base["regions"], "llm": None, "summary_zh": ""}
        if _insert_ignore(
            db,
            "signals",
            {
                "signal_id": row["signal_id"],
                "source_id": row["source_id"],
                "url": row["url"],
                "url_key": f"demo-{row['signal_id']}",
                "dedup_key": f"demo-{row['signal_id']}",
                "title": row["title"][:500],
                "summary": row.get("summary", "")[:3000],
                "content_type": row.get("content_type", "article"),
                "lang": row.get("lang") or detect_lang(text),
                "regions": ("," + ",".join(base["regions"]) + ",") if base["regions"] else "",
                "published_at": published_at,
                "fetched_at": now,
                "topics": json.dumps(base["topics"], ensure_ascii=False),
                "entities": json.dumps(base["entities"], ensure_ascii=False),
                "evidence": json.dumps(base["evidence"], ensure_ascii=False),
                "relevance": relevance,
                "analysis": json.dumps(analysis, ensure_ascii=False),
            },
        ):
            inserted += 1
    log.info("seeded demo signals: %s new", inserted)
    return inserted


def seed_demo(db: Database, settings: Settings, *, refresh_signals: bool = False, force_sources: bool = False) -> dict[str, Any]:
    settings.ensure_dirs()
    result = {
        "sources": seed_sources(db, force=force_sources, path=settings.sources_file),
        "channels": seed_channels(db, path=settings.channels_file),
        "signals": seed_demo_signals(db, refresh=refresh_signals, path=settings.data_file),
    }
    return result


def seed_if_empty(db: Database, settings: Settings) -> bool:
    sources = db.query_one("SELECT COUNT(*) AS n FROM sources")
    channels = db.query_one("SELECT COUNT(*) AS n FROM channels")
    if sources and channels and int(sources["n"]) > 0 and int(channels["n"]) > 0:
        return False
    seed_demo(db, settings)
    return True
