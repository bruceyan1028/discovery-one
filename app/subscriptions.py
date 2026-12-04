"""Subscription and source switches behind the workbench's 订阅 panel.

Sources use ``sources.enabled`` (the collector only reads enabled=1) and
channels use ``channels.status`` (``active`` means subscribed). Turning a
channel off keeps its stored memberships, so subscribing again is instant.
"""

from __future__ import annotations

from typing import Any

from .db import Database
from .safelight_snapshot import _platform
from .query import list_sources
from .util import load_json, now_ms

SUBSCRIBED = "active"
PAUSED = "paused"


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


def state(db: Database) -> dict[str, Any]:
    channels = {
        row["channel_id"]: row["status"] == SUBSCRIBED
        for row in db.query("SELECT channel_id, status FROM channels")
    }
    sources = {row["source_id"]: bool(row["enabled"]) for row in db.query("SELECT source_id, enabled FROM sources")}
    return {"channels": channels, "sources": sources}
