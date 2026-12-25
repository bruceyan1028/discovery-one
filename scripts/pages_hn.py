"""Populate an empty Pages HN feed from public Firebase submissions only."""

import hashlib
import html
import json
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

from app.collectors import CollectorError, RawItem
from app.collectors.hackernews import collect_hackernews
from app.config import Settings
from app.reader.article_media import safe_url
from app.reader.community import hacker_news
from app.reader.hn_translation import translate
from scripts.pages_privacy import check
from scripts.reading_edition import PRIVATE, save


def public(value: dict) -> bool:
    try:
        check(value)
    except ValueError:
        return False
    text = json.dumps(value, ensure_ascii=False)
    for _ in range(4):
        if PRIVATE.search(text):
            return False
        decoded = unquote(html.unescape(text))
        if decoded == text:
            break
        text = decoded
    return True


def story(item: RawItem, deadline: float) -> tuple[dict, dict] | None:
    url = safe_url(item.url)
    if not url:
        return None
    post = {"url": url, "title": item.title, "cn": ""}
    view = hacker_news(post, item.extra["submission"], {"hn": item.extra})
    view.update(kind="hn", ai={"points": []}, toc=[], when=item.published[:10])
    if not view["discussionUrl"] or not public(view):
        return None
    if time.monotonic() < deadline:
        pairs = translate(view)["translations"]
        if pairs and public(pairs):
            view.update(translations=pairs, titleZh=pairs.get(item.title, ""))
    elapsed = datetime.now(timezone.utc) - datetime.fromisoformat(item.published)
    card = {
        "id": hashlib.sha256(item.guid.encode()).hexdigest()[:32],
        "cat": "hn", "source": "Hacker News", "source_id": "hackernews-firebase",
        "title": item.title, "title_zh": view["titleZh"], "mark": "Y", "tone": "#ff6600",
        "url": url, "age": max(0, int(elapsed.total_seconds() / 3600)), "published_at": item.published,
        "summary": " · ".join(filter(None, (view["points"], view["comments"], urlsplit(url).hostname))),
        "unread": True, "content_type": "article", "view_type": "hn",
        "logo": "logos/sources/hackernews-ai.png",
    }
    return (card, view) if public(card) else None


def supplement(target: Path) -> int:
    data = target / "data"
    index = data / "discovery-one.json"
    feed = data / "articles/hn.json"
    snap = json.loads(index.read_bytes())
    existing = json.loads(feed.read_bytes())
    if (not snap.get("partial") or snap["feedCounts"]["hn"] != len(existing)
            or sum(snap["feedCounts"].values()) != snap["counts"]["signals"]):
        raise ValueError("inconsistent Pages feed")
    if existing:
        return 0

    seeds = Path(__file__).resolve().parents[1] / "seeds/sources.full.json"
    source = next(x for x in json.loads(seeds.read_bytes()) if x["source_id"] == "hackernews-firebase")
    settings = replace(Settings.from_env(), fetch_timeout=6)
    try:
        items = collect_hackernews(source, settings)
    except CollectorError:
        print("Public HN feed unavailable. Keeping the original edition.")
        return 0
    deadline = time.monotonic() + 90
    cards = []
    translated = 0
    for item in items:
        entry = story(item, deadline)
        if not entry:
            continue
        card, view = entry
        path = data / "live-views" / (card["id"] + ".json")
        if path.exists():
            continue
        save(path, {"id": card["id"], "view": view})
        translated += len(view.get("translations", {}))
        cards.append(card)
    if cards:
        cards.sort(key=lambda card: card["published_at"], reverse=True)
        snap["articles"].extend(cards[:3])
        snap["feedCounts"]["hn"] = len(cards)
        snap["counts"]["signals"] += len(cards)
        snap["counts"]["sources"] += 1
        save(feed, cards)
        save(index, snap)
    print(f"Public HN stories: {len(cards)}, translated passages: {translated}")
    return len(cards)


if __name__ == "__main__":
    supplement(Path(sys.argv[1]))
