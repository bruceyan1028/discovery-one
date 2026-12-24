"""Check and split a public archive before a Pages deployment."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
import urllib.request
from datetime import date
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


def current(view: dict[str, Any]) -> bool:
    rev = view.get("readerRev")
    return isinstance(rev, int) and rev >= 5


def has_body(view: dict[str, Any]) -> bool:
    # A cover, generated commentary or a summary must never displace
    # a saved article. Follow the same section IDs as the live reader.
    blocks = view.get("blocks")
    note = str(view.get("note") or "")
    if view.get("kind") != "essay" or not isinstance(view.get("toc"), list):
        return False
    if any(not isinstance(t, dict) or not all(isinstance(t.get(k), str) for k in ("id", "num", "label"))
           for t in view["toc"]):
        return False
    if not isinstance(blocks, list) or not all(isinstance(b, dict) for b in blocks):
        return False
    if any(word in note for word in ("摘要", "未获取", "受限", "仅有中文", "无法获取")):
        return False
    analysis = False
    for b in blocks:
        kind = b.get("t")
        if kind == "h":
            if b.get("id") == "analysis":
                analysis = True
            elif str(b.get("id")).startswith("body-"):
                analysis = False
            continue
        if analysis:
            continue
        text = b.get("text")
        if kind in ("p", "quote", "code", "eq") and isinstance(text, str) and text.strip():
            return True
        if kind == "list" and isinstance(b.get("items"), list) and b["items"]:
            return True
        if kind == "table" and any(isinstance(b.get(k), list) and b[k] for k in ("head", "rows")):
            return True
        if kind == "video" and (b.get("videoId") or b.get("src")):
            return True
    return False


def _reader_key(card: dict[str, Any]) -> str:
    if card.get("cat") not in ("article", "wechat") or not str(card.get("url")).startswith(("https://", "http://")):
        return ""
    identity = [card.get(k) for k in ("id", "cat", "url", "title", "published_at")]
    if not all(isinstance(s, str) and s.strip() for s in identity):
        return ""
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _saved_readers(cache: Path) -> dict[str, Any]:
    try:
        previous = json.loads(cache.read_bytes())
    except (FileNotFoundError, ValueError):
        return {}
    return previous if isinstance(previous, dict) else {}


def reuse_archive(snapshot: dict[str, Any], cache: Path) -> int:
    """Reuse verified archival bodies. Always refresh recent and featured stories."""
    previous = _saved_readers(cache)
    top = {q["id"] for k in ("hot", "top") for q in snapshot["daily"].get(k, [])}
    day = date.fromisoformat(snapshot["snapshot_date"]).toordinal()
    count = 0
    for card in snapshot["articles"]:
        if card["id"] in top or float(card.get("age") or 0) <= 72:
            continue
        key = _reader_key(card)
        # Stagger revalidation over the week so a busy morning does not
        # require parsing the entire 30-day archive in the live service.
        if not key or int(key[:8], 16) % 7 == day % 7:
            continue
        view = previous.get(key)
        if not isinstance(view, dict) or view.get("readerSource") not in ("source", "stored"):
            continue
        if view.get("note") or not current(view) or not has_body(view):
            continue
        inline = card.get("view") or {}
        if inline and (current(inline) or inline.get("note")):
            continue
        # Refresh readers with a duplicate resized image from an older extractor.
        images = {b.get("src") for b in view["blocks"] if b.get("t") == "img" and isinstance(b.get("src"), str)}
        if any(
            "/wp-content/uploads/" in src
            and (full := re.sub(r"-\d{2,5}x\d{2,5}(?=\.\w+(?:$|\?))", "", src)) != src and full in images
            for src in images
        ):
            continue
        card["view"] = view
        count += 1
    return count


def preserve_readers(snapshot: dict[str, Any], views: Path, cache: Path) -> int:
    """Avoid replacing a published reader with a failed fetch or a summary.

    Store only the current public set, outside the artifact. A reused record
    ID, a changed headline or a changed publication date starts a new entry.
    """
    from app.reader.retention import lost_layout

    validate(snapshot)
    previous = _saved_readers(cache)
    restored = 0
    retained = {}
    for card in snapshot["articles"]:
        if not (key := _reader_key(card)):
            continue
        path = views / f"{card['id']}.json"
        fresh = json.loads(path.read_bytes()) if path.exists() else {}
        if fresh and fresh.get("id") != card["id"]:
            raise ValueError("mismatched reader ID")
        view = fresh.get("view") or {}
        old = previous.get(key)
        if (
            isinstance(old, dict) and current(old) and has_body(old)
            and (not has_body(view) or lost_layout(old, view))
            and not any(word in str(view.get("note") or "") for word in ("受限", "付费", "登录"))
        ):
            view = old
            path.write_text(json.dumps({"id": card["id"], "view": view}, ensure_ascii=False), encoding="utf-8")
            restored += 1
        if current(view) and has_body(view):
            retained[key] = view
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=cache.parent, delete=False) as tmp:
        json.dump(retained, tmp, ensure_ascii=False, separators=(",", ":"))
    Path(tmp.name).replace(cache)
    return restored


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
