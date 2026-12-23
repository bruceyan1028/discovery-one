"""Check and split a public archive before a Pages deployment."""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

PLATFORMS = ("article", "wechat", "hn", "paper", "podcast", "video", "x", "xhs")


def validate(snapshot: dict[str, Any]) -> None:
    articles = snapshot.get("articles") or []
    channels = snapshot.get("channels") or []
    counts = snapshot.get("counts") or {}
    ids = {a.get("id") for a in articles}
    if snapshot.get("partial") or not ids or len(articles) != len(ids) or counts.get("signals") != len(ids):
        raise ValueError("empty, truncated or duplicate article feed")
    if any(not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key) for key in ids):
        raise ValueError("invalid story ID")
    if any(a.get("cat") not in PLATFORMS for a in articles):
        raise ValueError("unknown platform")
    if len({c.get("id") for c in channels}) != len(channels) or counts.get("channels") != len(channels):
        raise ValueError("incomplete channel index")
    if not any(c.get("items") for c in channels):
        raise ValueError("empty channel archive")
    for channel in channels:
        items = channel.get("items")
        if not isinstance(items, list) or len(items) != len(set(items)) or not ids.issuperset(items):
            raise ValueError("duplicate or unresolved channel references")
    for section in ("hot", "top"):
        if any(item.get("id") not in ids for item in snapshot["daily"].get(section, [])):
            raise ValueError("unresolved daily story reference")


def split_feeds(snapshot: dict[str, Any], destination: Path) -> int:
    """Include each channel's first stories even on a cold, partial CDN load."""
    validate(snapshot)
    groups: dict[str, list[dict[str, Any]]] = {platform: [] for platform in PLATFORMS}
    for card in snapshot["articles"]:
        groups[card["cat"]].append(card)
    core = {row["id"] for key in ("hot", "top") for row in snapshot["daily"].get(key, [])}
    for channel in snapshot["channels"]:
        core.update(channel["items"][:3])
    destination.mkdir(parents=True, exist_ok=True)
    for name, rows in groups.items():
        public = (row["id"] for row in rows if not row.get("dedicated") and not row.get("channelOnly"))
        core.update(list(public)[:3])
        (destination / (name + ".json")).write_text(
            json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8",
        )
    snapshot["feedCounts"] = {key: len(rows) for key, rows in groups.items()}
    snapshot["articles"] = [card for card in snapshot["articles"] if card["id"] in core]
    snapshot["partial"] = True
    return len(groups)


def preserves_archive(candidate: dict[str, Any], published: dict[str, Any]) -> bool:
    """An independent cold collection must not replace a rolling mirror with less coverage."""
    coverage = {c["id"]: len(c["items"]) for c in candidate.get("channels", [])}
    return (
        candidate["counts"]["signals"] >= published["counts"]["signals"]
        and all(coverage.get(c["id"], -1) >= len(c["items"]) for c in published["channels"])
        and candidate["daily"]["date"] >= published["daily"]["date"]
    )


def can_deploy(path: Path, published_url: str) -> bool:
    # A failed check leaves the existing site available. A manual standalone
    # deployment is still possible, including on initial setup.
    try:
        candidate = json.loads(path.read_text(encoding="utf-8"))
        validate(candidate)
        request = urllib.request.Request(published_url, headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(request, timeout=30) as response:
            published = json.load(response)
        return preserves_archive(candidate, published)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(f"Archive check failed ({type(exc).__name__}). Keeping published site.", file=sys.stderr)
        return False


if __name__ == "__main__":
    print("true" if can_deploy(Path(sys.argv[1]), sys.argv[2]) else "false")
