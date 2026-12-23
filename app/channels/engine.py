"""Channel engine: dedicated sources ∪ shared-pool rules, with exclusions.

Semantics (mirrors docs/channels.md):

- exclusion rules win over everything;
- a rule with ``requireInclude`` is a gate for the listed sources (or for the
  channel's dedicated sources when no source list is given): an entry must
  match at least one of those conditions to enter the channel;
- include rules are OR-ed, conditions inside one rule are AND-ed;
- a channel-level ``regions`` list gates rule-matched entries: if the channel
  declares regions and the signal has no overlapping region, it is not added
  through rules. Dedicated-source entries bypass this channel-level gate.

Every membership records ``matched_via`` with rule id and hit details.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..db import Database
from ..util import load_json, now_ms, word_in

log = logging.getLogger("channels")

MATCHER_VERSION = 2


def _parse_rule(raw_conditions: Any) -> tuple[Any, list[Any], list[str]]:
    spec = load_json(raw_conditions, {})
    if isinstance(spec, dict) and ("requireInclude" in spec or "sourceIds" in spec) and "conditions" in spec:
        return spec.get("conditions"), list(spec.get("requireInclude") or []), list(spec.get("sourceIds") or [])
    return spec, [], []


def load_channels(db: Database, *, active_only: bool = True) -> list[dict[str, Any]]:
    where = "WHERE status='active'" if active_only else ""
    rows = db.query(
        f"SELECT * FROM channels {where} ORDER BY COALESCE(sort_order, 1000), channel_id"
    )
    if not rows:
        return []
    mounts = db.query("SELECT channel_id, source_id, note FROM channel_sources")
    rule_rows = db.query(
        "SELECT * FROM channel_rules WHERE enabled=1 ORDER BY priority, rule_id"
    )
    mounts_by: dict[str, list[dict[str, Any]]] = {}
    for mount in mounts:
        mounts_by.setdefault(mount["channel_id"], []).append(dict(mount))
    rules_by: dict[str, list[dict[str, Any]]] = {}
    for row in rule_rows:
        conditions, require_include, source_ids = _parse_rule(row["conditions"])
        rules_by.setdefault(row["channel_id"], []).append(
            {
                "rule_id": row["rule_id"],
                "name": row["name"] or "",
                "mode": (row["mode"] or "include").lower(),
                "priority": int(row["priority"]),
                "conditions": conditions,
                "require_include": require_include,
                "source_ids": source_ids,
            }
        )
    channels: list[dict[str, Any]] = []
    for row in rows:
        channel_id = row["channel_id"]
        channel_mounts = mounts_by.get(channel_id, [])
        channels.append(
            {
                "channel_id": channel_id,
                "name": row["name"],
                "description": row["description"] or "",
                "status": row["status"],
                "regions": [r for r in (row["regions"] or "").split(",") if r],
                "mounts": channel_mounts,
                "dedicated_sources": {m["source_id"] for m in channel_mounts},
                "rules": rules_by.get(channel_id, []),
            }
        )
    return channels


def dedicated_source_map(db: Database) -> dict[str, list[str]]:
    """source_id → channel ids, for sources mounted as dedicated on a channel.

    A dedicated source exists for one business line only: its items belong in
    that channel and must not reach the public daily or platform feeds. Paused
    channels still own their mounts, so re-subscribing keeps working.
    """
    rows = db.query(
        "SELECT cs.source_id, cs.channel_id FROM channel_sources cs"
    )
    out: dict[str, list[str]] = {}
    for row in rows:
        bucket = out.setdefault(row["source_id"], [])
        if row["channel_id"] not in bucket:
            bucket.append(row["channel_id"])
    return out


def signal_context(signal: dict[str, Any]) -> dict[str, Any]:
    title = signal.get("title") or ""
    summary = signal.get("summary") or ""
    topics = [item.get("id") for item in load_json(signal.get("topics"), []) if isinstance(item, dict)]
    entities = [item.get("id") for item in load_json(signal.get("entities"), []) if isinstance(item, dict)]
    entity_names = [item.get("name", "") for item in load_json(signal.get("entities"), []) if isinstance(item, dict)]
    regions = [r for r in (signal.get("regions") or "").split(",") if r]
    return {
        "source_id": signal.get("source_id") or "",
        "tier": signal.get("source_tier") or "",
        "content_type": signal.get("content_type") or "",
        "text": f"{title}\n{summary}".lower(),
        "title": title.lower(),
        "topic_ids": {str(t) for t in topics if t},
        "entity_ids": {str(e) for e in entities if e},
        "entity_names": [str(n) for n in entity_names if n],
        "regions": set(regions),
    }


def _terms(condition: dict[str, Any]) -> list[str]:
    values = condition.get("any") or condition.get("all") or []
    return [str(v).lower() for v in values]


def match_condition(condition: Any, ctx: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    if not isinstance(condition, dict):
        return False, {"type": "invalid"}
    kind = str(condition.get("type") or "").lower()
    terms = _terms(condition)
    if not kind or not terms:
        return False, {"type": kind, "hits": []}
    if kind == "keyword":
        hits = [term for term in terms if word_in(ctx["text"], term)]
    elif kind == "keywordall":
        hits = [term for term in terms if word_in(ctx["text"], term)]
    elif kind == "keywordtitle":
        hits = [term for term in terms if word_in(ctx["title"], term)]
    elif kind == "topic":
        hits = [term for term in terms if term in ctx["topic_ids"]]
    elif kind == "entity":
        hits = []
        for term in terms:
            if term in ctx["entity_ids"]:
                hits.append(term)
                continue
            if term in ctx["entity_names"] or word_in(ctx["text"], term):
                hits.append(term)
    elif kind == "region":
        hits = [term for term in terms if term in ctx["regions"]]
    elif kind == "sourcetier":
        hits = [term for term in terms if term == ctx["tier"].lower()]
    elif kind == "sourceid":
        hits = [term for term in terms if term == ctx["source_id"].lower()]
    else:
        return False, {"type": kind, "hits": []}
    matched = len(hits) == len(terms) if kind == "keywordall" else bool(hits)
    return matched, {"type": kind, "hits": hits[:8]}


def conditions_match(conditions: Any, ctx: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
    if not conditions:
        return False, []
    if isinstance(conditions, dict):
        matched, details = match_condition(conditions, ctx)
        return matched, [details] if matched else []
    if isinstance(conditions, list):
        details: list[dict[str, Any]] = []
        for condition in conditions:
            matched, detail = match_condition(condition, ctx)
            if not matched:
                return False, []
            details.append(detail)
        return bool(details), details
    return False, []


def match_signal(
    channel: dict[str, Any],
    signal: dict[str, Any],
    *,
    dedicated_channels: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return matched_via entries (possibly empty) for one signal/channel pair.

    ``dedicated_channels`` is the set of channels a dedicated (channel-only)
    source is mounted to. A dedicated source serves its own business lines
    only, so its items must not leak into other channels through shared rules.
    """
    ctx = signal_context(signal)
    dedicated = ctx["source_id"] in channel["dedicated_sources"]
    if dedicated_channels and channel["channel_id"] not in dedicated_channels:
        return []

    for rule in channel["rules"]:
        if rule["mode"] != "exclude":
            continue
        gate = rule["require_include"]
        if gate:
            targets = set(rule["source_ids"]) or channel["dedicated_sources"]
            if ctx["source_id"] in targets:
                passed = any(match_condition(condition, ctx)[0] for condition in gate)
                if not passed:
                    return []
        if rule["conditions"]:
            matched, _ = conditions_match(rule["conditions"], ctx)
            if matched:
                return []

    if channel["regions"] and not dedicated:
        if not (ctx["regions"] & set(channel["regions"])):
            return []

    via: list[dict[str, Any]] = []
    if dedicated:
        via.append({"kind": "dedicated", "sourceId": ctx["source_id"]})
    for rule in channel["rules"]:
        if rule["mode"] == "exclude" or not rule["conditions"]:
            continue
        matched, details = conditions_match(rule["conditions"], ctx)
        if matched:
            via.append(
                {
                    "kind": "rule",
                    "ruleId": rule["rule_id"],
                    "ruleName": rule["name"],
                    "details": details,
                }
            )
    return via


def recompute_channels(db: Database, *, limit: int | None = None) -> dict[str, Any]:
    # paused channels keep their memberships too: re-subscribing is instant,
    # and the snapshot already hides them through ``on=False``
    channels = load_channels(db, active_only=False)
    sql = "SELECT signal_id, source_id, title, summary, content_type, topics, entities, regions FROM signals"
    params: tuple[Any, ...] = ()
    if limit is not None:
        sql += " ORDER BY published_at DESC, signal_id ASC LIMIT ?"
        params = (max(0, limit),)
    signals = db.query(sql, params)
    tiers = {row["source_id"]: row["tier"] for row in db.query("SELECT source_id, tier FROM sources")}
    for signal in signals:
        signal["source_tier"] = tiers.get(signal["source_id"], "")

    dedicated = dedicated_source_map(db)
    matched_at = now_ms()
    rows: list[tuple[Any, ...]] = []
    per_channel: dict[str, int] = {}
    for channel in channels:
        count = 0
        for signal in signals:
            via = match_signal(
                channel,
                signal,
                dedicated_channels=set(dedicated.get(signal["source_id"]) or []),
            )
            if not via:
                continue
            rows.append(
                (
                    channel["channel_id"],
                    signal["signal_id"],
                    json.dumps(via, ensure_ascii=False, separators=(",", ":")),
                    matched_at,
                )
            )
            count += 1
        per_channel[channel["channel_id"]] = count

    # A snapshot reader must see either the previous complete archive or the
    # new one. A limited pass owns only the signal IDs it actually evaluated.
    with db.connect() as conn:
        cursor = conn.cursor()
        mark = "?" if db.backend == "sqlite" else "%s"
        try:
            cursor.execute("BEGIN")
            if limit is None:
                cursor.execute("DELETE FROM channel_entries")
            elif signals:
                cursor.executemany(f"DELETE FROM channel_entries WHERE signal_id={mark}",
                                   [(s["signal_id"],) for s in signals])
            if rows:
                placeholders = ", ".join([mark] * 4)
                cursor.executemany(
                    "INSERT INTO channel_entries (channel_id, signal_id, matched_via, matched_at) "
                    f"VALUES ({placeholders})", rows,
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    log.info("channel recompute: %s channels, %s memberships", len(channels), len(rows))
    return {
        "channels": len(channels),
        "signals": len(signals),
        "memberships": len(rows),
        "per_channel": per_channel,
        "matcher_version": MATCHER_VERSION,
    }
