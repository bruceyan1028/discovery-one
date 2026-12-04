"""Subscription and source switches behind the workbench's 订阅 panel.

Sources use ``sources.enabled`` (the collector only reads enabled=1) and
channels use ``channels.status`` (``active`` means subscribed). Turning a
channel off keeps its stored memberships, so subscribing again is instant.
"""

from __future__ import annotations

import json
from typing import Any

from .db import Database
from .query import list_sources
from .safelight_snapshot import CATS, _platform
from .util import load_json, now_ms

SUBSCRIBED = "active"
PAUSED = "paused"

# the platform groups a source can be sorted into (matches the snapshot's CATS)
PLATFORMS = tuple(cat for cat, _ in CATS)


class SubscriptionError(ValueError):
    pass


def set_source(db: Database, source_id: str, enabled: bool) -> dict[str, Any]:
    row = db.query_one("SELECT source_id FROM sources WHERE source_id=?", (source_id,))
    if not row:
        raise SubscriptionError(f"unknown source: {source_id}")
    db.update(
        "sources",
        {"source_id": source_id},
        {"enabled": 1 if enabled else 0, "updated_at": now_ms()},
    )
    return {"source_id": source_id, "enabled": bool(enabled)}


def set_sources(
    db: Database,
    enabled: bool,
    *,
    source_ids: list[str] | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    """Switch a list of sources, or a whole platform group, in one call."""
    if not source_ids and not platform:
        raise SubscriptionError("give source_ids or a platform")
    targets: list[str] = []
    if source_ids:
        targets.extend(source_ids)
    if platform:
        for source in list_sources(db):
            if _platform(source) == platform and source["source_id"] not in targets:
                targets.append(source["source_id"])
    known = {row["source_id"] for row in db.query("SELECT source_id FROM sources")}
    changed = [sid for sid in targets if sid in known]
    now = now_ms()
    for sid in changed:
        db.update(
            "sources",
            {"source_id": sid},
            {"enabled": 1 if enabled else 0, "updated_at": now},
        )
    return {"enabled": bool(enabled), "changed": len(changed), "skipped": len(targets) - len(changed)}


def set_channel(db: Database, channel_id: str, subscribed: bool) -> dict[str, Any]:
    row = db.query_one("SELECT channel_id FROM channels WHERE channel_id=?", (channel_id,))
    if not row:
        raise SubscriptionError(f"unknown channel: {channel_id}")
    db.update(
        "channels",
        {"channel_id": channel_id},
        {"status": SUBSCRIBED if subscribed else PAUSED, "updated_at": now_ms()},
    )
    return {"channel_id": channel_id, "subscribed": bool(subscribed)}


def set_platform(db: Database, source_id: str, platform: str | None) -> dict[str, Any]:
    """Pin a source to a platform group, or clear the pin (``None``) back to the heuristic.

    The pin lives in ``sources.config.platform``; the snapshot's ``_platform``
    already prefers it over the URL/type guess, so one write re-groups the
    source everywhere.
    """
    row = db.query_one("SELECT source_id, type, url, config FROM sources WHERE source_id=?", (source_id,))
    if not row:
        raise SubscriptionError(f"unknown source: {source_id}")
    chosen = (platform or "").strip()
    if chosen and chosen not in PLATFORMS:
        raise SubscriptionError(f"unknown platform: {chosen}; expected one of {', '.join(PLATFORMS)}")
    config = load_json(row["config"], {}) or {}
    if not isinstance(config, dict):
        config = {}
    if chosen:
        config["platform"] = chosen
    else:
        config.pop("platform", None)
    db.update(
        "sources",
        {"source_id": source_id},
        {"config": json.dumps(config, ensure_ascii=False), "updated_at": now_ms()},
    )
    effective = _platform({"type": row["type"], "url": row["url"], "config": config})
    return {"source_id": source_id, "platform": chosen or None, "effective": effective}


def state(db: Database) -> dict[str, Any]:
    channels = {
        row["channel_id"]: row["status"] == SUBSCRIBED
        for row in db.query("SELECT channel_id, status FROM channels")
    }
    sources = {row["source_id"]: bool(row["enabled"]) for row in db.query("SELECT source_id, enabled FROM sources")}
    return {"channels": channels, "sources": sources}
