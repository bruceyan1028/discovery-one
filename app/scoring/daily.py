"""The daily payload: hot events, the day's words and the scored top list."""

from __future__ import annotations

from typing import Any

from ..config import Settings
from ..db import Database
from ..model_settings import effective as effective_model
from ..safelight_snapshot import _cat_for, _logo, _mark, _tone
from ..util import day_key, load_json
from . import heat, rubric


def build_daily_payload(
    db: Database,
    settings: Settings,
    start: int,
    end: int,
    *,
    date: str | None = None,
) -> dict[str, Any]:
    return {
        "date": date or day_key(start, settings.tz),
        "demo": bool(settings.demo_mode and not effective_model(settings)["enabled"]),
        "hot": heat.hot_clusters(db, settings),
        "keywords": _keywords(db, start, end),
        "top": _top(db, settings, start, end),
        "stocks": [],
    }


def _top(
    db: Database,
    settings: Settings,
    start: int,
    end: int,
    limit: int = 10,
) -> list[dict[str, Any]]:
    rows = db.query(
        "SELECT s.*, src.name AS src_name, src.type AS src_type, src.tier AS src_tier, "
        "src.config AS src_config FROM signals s LEFT JOIN sources src "
        "ON src.source_id = s.source_id "
        "WHERE s.published_at >= ? AND s.published_at < ? AND s.score IS NOT NULL "
        "ORDER BY s.score DESC, s.published_at DESC LIMIT 60",
        (start, end),
    )
    out: list[dict[str, Any]] = []
    for row in rows:
        source = {
            "source_id": row["source_id"],
            "name": row.get("src_name") or "",
            "type": row.get("src_type") or "",
            "config": load_json(row.get("src_config"), {}),
        }
        cat = _cat_for(source, row.get("content_type") or "article")
        if not rubric.passes(row["score"], row.get("src_tier") or "", cat):
            continue
        scored = db.query_one(
            "SELECT content_type FROM signal_scores WHERE signal_id=? "
            "ORDER BY created_at DESC LIMIT 1",
            (row["signal_id"],),
        )
        content_type = (scored or {}).get("content_type") or ""
        out.append(
            {
                "id": row["signal_id"],
                "score": int(float(row["score"])),
                "why": rubric.why_for(content_type, row["score"]),
                "sources": _sources_of(
                    db, row["signal_id"], source, row.get("src_name") or ""
                ),
            }
        )
        if len(out) >= limit:
            break
    return out


def _sources_of(
    db: Database,
    signal_id: str,
    source: dict[str, Any],
    own_name: str,
) -> list[dict[str, Any]]:
    member = db.query_one(
        "SELECT cluster_id FROM cluster_members WHERE signal_id=?", (signal_id,)
    )
    entries: list[tuple[str, dict[str, Any]]] = []
    if member:
        rows = db.query(
            "SELECT DISTINCT s.source_id, src.name AS src_name, src.config AS src_config "
            "FROM cluster_members cm "
            "JOIN signals s ON s.signal_id = cm.signal_id "
            "LEFT JOIN sources src ON src.source_id = s.source_id "
            "WHERE cm.cluster_id = ?",
            (member["cluster_id"],),
        )
        for row in rows:
            cfg = load_json(row["src_config"], {})
            entries.append(
                (row["src_name"] or row["source_id"], {"config": cfg if isinstance(cfg, dict) else {}})
            )
    if not entries:
        entries = [(own_name or str(source.get("source_id") or ""), source)]
    return [
        {"name": name, "mark": _mark(name), "tone": _tone(name), "logo": _logo(src)}
        for name, src in entries[:5]
    ]


def _keywords(
    db: Database,
    start: int,
    end: int,
    limit: int = 18,
) -> list[dict[str, Any]]:
    rows = db.query(
        "SELECT topics, entities, published_at FROM signals "
        "WHERE published_at >= ? AND published_at < ?",
        (start - 86400000, end),
    )
    counts: dict[str, list[int]] = {}
    for row in rows:
        today = int(row["published_at"]) >= start
        for key in ("topics", "entities"):
            for item in load_json(row.get(key), []):
                if isinstance(item, dict):
                    term = str(item.get("label") or item.get("name") or item.get("id") or "").strip()
                else:
                    term = str(item or "").strip()
                if not term:
                    continue
                bucket = counts.setdefault(term, [0, 0])
                bucket[0 if today else 1] += 1
    if not counts:
        return []
    scale = max(sum(value) for value in counts.values()) or 1
    out = [
        {
            "term": term,
            "heat": round(100 * value[0] / scale) if value[0] else 0,
            "delta": round(100 * (value[0] - value[1]) / scale),
        }
        for term, value in counts.items()
    ]
    out.sort(key=lambda item: (item["heat"], item["delta"]), reverse=True)
    return out[:limit]
