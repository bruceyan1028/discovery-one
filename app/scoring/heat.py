"""Lightweight event clustering and independent-participant heat.

The cluster is a title-similarity pass (no LLM), and heat follows AIHOT's
``heat-v1``: each independent participant contributes ``0.5 ** (hours / 24)``
since its latest evidence; the same media group or first-party owner counts
once, not once per feed.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from ..config import Settings
from ..db import Database
from ..relevance import FLOOR as RELEVANCE_FLOOR
from ..util import load_json, now_ms, sha256

WINDOW_HOURS = 48
HOT_MAX_AGE_HOURS = 36
SIMILARITY = 0.55


def _norm(title: str) -> str:
    text = (title or "").lower()
    text = re.sub(r"[^\w一-鿿]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokens(title: str) -> set[str]:
    text = _norm(title)
    if re.search(r"[一-鿿]", text):
        chars = text.replace(" ", "")
        return {chars[i : i + 2] for i in range(max(1, len(chars) - 1))}
    return {word for word in text.split(" ") if len(word) > 1}


def similarity(left: str, right: str) -> float:
    a, b = _tokens(left), _tokens(right)
    if not a or not b:
        return 0.0
    jaccard = len(a & b) / len(a | b)
    if jaccard < 0.35:
        return jaccard
    return max(jaccard, SequenceMatcher(None, _norm(left), _norm(right)).ratio())


_TOKEN = re.compile(r"[a-z0-9][a-z0-9._-]*")


def _digit_and_word_tokens(title: str) -> tuple[set[str], set[str]]:
    tokens = set(_TOKEN.findall(_norm(title)))
    digits = {t for t in tokens if any(ch.isdigit() for ch in t) and len(t) <= 24}
    words = {t for t in tokens if len(t) >= 4 and not any(ch.isdigit() for ch in t)}
    return digits, words


def same_event(left: str, right: str) -> bool:
    """Title pass plus a cross-language fallback: a shared model/number token
    (Qwen4, M4, 35b) together with a shared long word (MiniMax, NVIDIA) names
    the same thing even when one title is translated."""
    if similarity(left, right) >= SIMILARITY:
        return True
    left_digits, left_words = _digit_and_word_tokens(left)
    right_digits, right_words = _digit_and_word_tokens(right)
    return bool(left_digits & right_digits) and bool(left_words & right_words)


def participant_key(row: dict[str, Any]) -> str:
    config = load_json(row.get("src_config"), {})
    if not isinstance(config, dict):
        config = {}
    if config.get("group"):
        return f"group:{config['group']}"
    if config.get("owner"):
        return f"owner:{config['owner']}"
    return f"source:{row.get('source_id')}"


def _window_rows(db: Database, since: int, exclude: set[str] | None = None) -> list[dict[str, Any]]:
    exclude_sql = ""
    params: list[Any] = [since]
    if exclude:
        marks = ",".join("?" for _ in exclude)
        exclude_sql = f" AND s.source_id NOT IN ({marks})"
        params.extend(sorted(exclude))
    return db.query(
        "SELECT s.signal_id, s.title, s.published_at, s.source_id, s.relevance, "
        "src.name AS src_name, src.config AS src_config "
        "FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
        "WHERE s.published_at >= ?" + exclude_sql + " ORDER BY s.published_at ASC",
        tuple(params),
    )


def rebuild_clusters(
    db: Database,
    settings: Settings,
    *,
    now: int | None = None,
    window_hours: int = WINDOW_HOURS,
    exclude_sources: set[str] | None = None,
) -> list[dict[str, Any]]:
    now = now or now_ms()
    since = now - window_hours * 3600000
    clusters: list[dict[str, Any]] = []

    for row in _window_rows(db, since, exclude_sources):
        title = row.get("title") or ""
        best: dict[str, Any] | None = None
        best_score = 0.0
        for cluster in clusters:
            value = similarity(cluster["root_title"], title)
            if same_event(cluster["root_title"], title) and value > best_score:
                best, best_score = cluster, max(value, SIMILARITY)
        if best is None:
            best = {
                "cluster_id": sha256(f"cluster|{row['signal_id']}")[:32],
                "root_signal_id": row["signal_id"],
                "root_title": title,
                "first_seen": int(row["published_at"]),
                "last_seen": int(row["published_at"]),
                "members": [],
                "participants": {},
            }
            clusters.append(best)
        best["members"].append(row)
        best["last_seen"] = max(best["last_seen"], int(row["published_at"]))
        key = participant_key(row)
        best["participants"][key] = max(
            best["participants"].get(key, 0), int(row["published_at"])
        )

    for cluster in clusters:
        cluster["heat"] = sum(
            0.5 ** (((now - stamp) / 3600000) / 24)
            for stamp in cluster["participants"].values()
        )
        _persist(db, cluster, now)

    clusters.sort(key=lambda c: c["heat"], reverse=True)
    return clusters


def _persist(db: Database, cluster: dict[str, Any], now: int) -> None:
    db.upsert(
        "clusters",
        {"cluster_id": cluster["cluster_id"]},
        {
            "root_signal_id": cluster["root_signal_id"],
            "first_seen": cluster["first_seen"],
            "last_seen": cluster["last_seen"],
            "member_count": len(cluster["members"]),
            "participants": ",".join(sorted(cluster["participants"])),
            "heat": round(cluster["heat"], 4),
            "updated_at": now,
        },
    )
    db.execute("DELETE FROM cluster_members WHERE cluster_id=?", (cluster["cluster_id"],))
    for row in cluster["members"]:
        db.upsert(
            "cluster_members",
            {"cluster_id": cluster["cluster_id"], "signal_id": row["signal_id"]},
            {"joined_at": int(row["published_at"])},
        )


def record_snapshot(db: Database, clusters: list[dict[str, Any]], now: int | None = None) -> int:
    now = now or now_ms()
    written = 0
    for cluster in clusters:
        db.upsert(
            "heat_snapshots",
            {"snapshot_at": now, "cluster_id": cluster["cluster_id"]},
            {"heat": round(cluster["heat"], 4), "complete": 1},
        )
        written += 1
    return written


def _badge(db: Database, cluster: dict[str, Any], now: int) -> str:
    recent = [m for m in cluster["members"] if int(m["published_at"]) >= now - 6 * 3600000]
    if len(recent) >= 3 and len(cluster["participants"]) >= 2:
        return "surge"
    previous = db.query_one(
        "SELECT heat FROM heat_snapshots WHERE cluster_id=? AND snapshot_at <= ? "
        "ORDER BY snapshot_at DESC LIMIT 1",
        (cluster["cluster_id"], now - 6 * 3600000),
    )
    if previous and float(previous["heat"]) > 0 and cluster["heat"] >= float(previous["heat"]) * 1.15:
        return "rising"
    if now - cluster["first_seen"] <= 6 * 3600000:
        return "new"
    return ""


def hot_clusters(
    db: Database,
    settings: Settings,
    *,
    now: int | None = None,
    limit: int = 10,
    min_participants: int = 2,
    max_age_hours: int = HOT_MAX_AGE_HOURS,
    exclude_sources: set[str] | None = None,
) -> list[dict[str, Any]]:
    now = now or now_ms()
    clusters = rebuild_clusters(db, settings, now=now, exclude_sources=exclude_sources)
    # A 48-hour clustering window is useful for counting corroboration, but a
    # stale cluster should never lead the daily board just because several
    # outlets covered it late yesterday or the day before.
    freshest = now - max(1, max_age_hours) * 3600000
    clusters = [cluster for cluster in clusters if int(cluster["last_seen"]) >= freshest]
    eligible = [c for c in clusters if len(c["participants"]) >= min_participants]
    if not eligible:  # a young install has no cross-source events yet
        eligible = [c for c in clusters if c["participants"]]
    out = []
    for cluster in eligible:
        # the entry must point at a story the board will actually show, and it
        # should land on the newest relevant member: an old high-relevance post
        # must not become the headline for a cluster that has fresh coverage.
        members = cluster.get("members") or []
        relevant = [row for row in members if float(row.get("relevance") or 0) >= RELEVANCE_FLOOR]
        rep = max(relevant, key=lambda row: (int(row["published_at"]), float(row.get("relevance") or 0))) if relevant else None
        if not rep:
            continue
        out.append(
            {
                "id": rep["signal_id"],
                "heat": round(cluster["heat"], 2),
                "badge": _badge(db, cluster, now),
                "participants": len(cluster["participants"]),
                "cluster_id": cluster["cluster_id"],
            }
        )
        if len(out) >= limit:
            break
    return out
