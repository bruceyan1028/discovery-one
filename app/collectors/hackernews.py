"""Hacker News stories from the official Firebase API.

This is the production collection chain ported onto the OSS collector
interface. The rules match AI-Signal ``src/hackernews.py``:

- the official Firebase API only (``hn.algolia.com`` is blocked on the
  cluster proxy, so Algolia is not used);
- ``topstories`` + ``showstories`` by default, 30 candidates per list;
- a minimum story score of 3 and a 48-hour lookback window;
- an AI keyword gate on the title or the story text;
- the discussion link and points/comments/author go into the summary, the
  item's own URL stays the target when it has one;
- the dedupe key is ``hn:<item id>``.

Only the listing is collected here. Page fetches for a linked article and the
body/view build stay in ``app.reader`` so dev keeps its own parsing.
"""

from __future__ import annotations

import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from ..config import Settings
from ..fetch import FetchError, safe_get
from . import CollectorError, RawItem, clean_items

FIREBASE_API_BASE = "https://hacker-news.firebaseio.com/v0"
ALLOWED_LISTS = ("topstories", "newstories", "beststories", "askstories", "showstories")
DEFAULT_LISTS = ("topstories", "showstories")
# Title hit passes; otherwise the story text must match. Short tokens are
# bounded so "said" / "available" do not count as AI.
AI_KEYWORD = (
    r"(\bai\b|artificial intelligence|\bllm\b|\bgpt\b|chatgpt|claude|gemini|"
    r"llama|mistral|deepseek|qwen|openai|anthropic|machine learning|deep learning|"
    r"neural|transformer|diffusion|\bagent\b|\brag\b|inference|hugging ?face)"
)
_UA = "DiscoveryOne/1.0 (hackernews-firebase)"
_TAG_RE = re.compile(r"<[^>]+>")


def _config(source: dict[str, Any]) -> dict[str, Any]:
    config = source.get("config") or {}
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except ValueError:
            config = {}
    return config if isinstance(config, dict) else {}


def _lists(source: dict[str, Any]) -> list[str]:
    raw = _config(source).get("lists") or list(DEFAULT_LISTS)
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",")]
    names: list[str] = []
    for item in raw:
        name = str(item or "").strip().lower()
        if name in ALLOWED_LISTS and name not in names:
            names.append(name)
    return names or list(DEFAULT_LISTS)


def _max_items_per_list(source: dict[str, Any]) -> int:
    try:
        value = int(_config(source).get("max_items_per_list") or 30)
    except (TypeError, ValueError):
        value = 30
    return max(1, min(100, value))


def _min_score(source: dict[str, Any]) -> int:
    try:
        return max(0, int(_config(source).get("min_score") or 3))
    except (TypeError, ValueError):
        return 3


def _lookback_hours(source: dict[str, Any]) -> int:
    try:
        return max(1, int(_config(source).get("lookback_hours") or 48))
    except (TypeError, ValueError):
        return 48


def _keyword(source: dict[str, Any]) -> re.Pattern[str]:
    raw = str(_config(source).get("ai_keyword") or "").strip()
    if raw:
        try:
            return re.compile(raw, re.IGNORECASE)
        except re.error:
            pass
    return re.compile(AI_KEYWORD, re.IGNORECASE)


def _plain(value: Any) -> str:
    text = html.unescape(_TAG_RE.sub(" ", str(value or "")))
    return re.sub(r"\s+", " ", text).strip()


def _paragraphs(text: Any) -> str:
    parts = re.split(r"(?i)</?p>|<br\s*/?>", str(text or ""))
    return "\n\n".join(line for part in parts if (line := _plain(part)))


def _get_json(url: str, settings: Settings) -> Any:
    try:
        result = safe_get(
            url,
            settings=settings,
            timeout=settings.fetch_timeout,
            user_agent=_UA,
            accept="application/json",
        )
    except FetchError as exc:
        raise CollectorError(f"hackernews fetch failed: {exc}") from exc
    if result.status >= 400:
        raise CollectorError(f"hackernews HTTP {result.status} for {url}")
    try:
        return json.loads(result.body)
    except ValueError as exc:
        raise CollectorError(f"hackernews returned non-JSON for {url}") from exc


def _story_ids(base: str, names: list[str], limit: int, settings: Settings) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    errors: list[str] = []
    for name in names:
        try:
            payload = _get_json(f"{base}/{name}.json", settings)
        except CollectorError as exc:
            # One list can fail without dropping the other.
            errors.append(f"{name}: {exc}")
            continue
        if not isinstance(payload, list):
            errors.append(f"{name}: not a list")
            continue
        for raw in payload[:limit]:
            try:
                item_id = int(raw)
            except (TypeError, ValueError):
                continue
            if item_id not in seen:
                seen.add(item_id)
                ids.append(item_id)
    if not ids and errors:
        raise CollectorError("；".join(errors))
    return ids


def _fetch_story(base: str, item_id: int, settings: Settings) -> dict[str, Any] | None:
    try:
        payload = _get_json(f"{base}/item/{item_id}.json", settings)
    except CollectorError:
        # A single missing item is not a source outage.
        return None
    return payload if isinstance(payload, dict) else None


def _published_raw(unix_time: int) -> str:
    return datetime.fromtimestamp(int(unix_time), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stories_to_items(
    source: dict[str, Any],
    stories: list[dict[str, Any]],
    *,
    now_ms: int | None = None,
) -> list[RawItem]:
    """Map Firebase story objects to :class:`RawItem` with the production rules."""
    keyword = _keyword(source)
    min_score = _min_score(source)
    lookback_ms = _lookback_hours(source) * 3600 * 1000
    now = now_ms if now_ms is not None else int(datetime.now(timezone.utc).timestamp() * 1000)
    content_type = str(_config(source).get("content_type") or "article")
    items: list[RawItem] = []
    for story in stories:
        if not story or story.get("deleted") or story.get("dead"):
            continue
        if str(story.get("type") or "") != "story":
            continue
        try:
            item_id = int(story.get("id") or 0)
            unix_time = int(story.get("time") or 0)
            score = int(story.get("score") or 0)
        except (TypeError, ValueError):
            continue
        if item_id <= 0 or unix_time <= 0 or score < min_score:
            continue
        if now - unix_time * 1000 >= lookback_ms:
            continue
        title = _plain(story.get("title"))
        if not title:
            continue
        text = _paragraphs(story.get("text"))[:15000]
        if not keyword.search(title) and not keyword.search(text):
            continue
        discussion = f"https://news.ycombinator.com/item?id={item_id}"
        page_url = str(story.get("url") or "").strip() or discussion
        body = "\n\n".join(
            part
            for part in (
                text,
                (
                    f"Hacker News discussion: {discussion}. "
                    f"Points: {score}. Comments: {int(story.get('descendants') or 0)}. "
                    f"Author: {_plain(story.get('by'))}."
                ),
            )
            if part
        )
        items.append(
            RawItem(
                title=title,
                url=page_url,
                summary=body,
                published=_published_raw(unix_time),
                content_type=content_type,
                guid=f"hn:{item_id}",
                extra={
                    "platform": "hn",
                    "hn_id": item_id,
                    "submission": text,
                    "score": score,
                    "comments": int(story.get("descendants") or 0),
                    "author": _plain(story.get("by")),
                    "discussion": discussion,
                },
            )
        )
    return items


def collect_hackernews(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    base = FIREBASE_API_BASE
    ids = _story_ids(base, _lists(source), _max_items_per_list(source), settings)
    if not ids:
        return []
    workers = max(1, min(4, len(ids)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        stories = list(pool.map(lambda item_id: _fetch_story(base, item_id, settings), ids))
    items = stories_to_items(source, [story for story in stories if story])
    items = clean_items(items, int(_config(source).get("max_items") or 60))
    by_id = {story.get("id"): story for story in stories if story}
    jobs = []
    for item in items:
        kids = by_id.get(item.extra["hn_id"], {}).get("kids")
        if isinstance(kids, list):
            jobs.extend((item, kid) for kid in kids[:3] if isinstance(kid, int) and kid > 0)
    if jobs:
        deadline = time.monotonic() + 20

        def reply(job):
            item, kid = job
            if time.monotonic() >= deadline:
                return None
            child = _fetch_story(base, kid, settings)
            if (not child or child.get("id") != kid or child.get("parent") != item.extra["hn_id"]
                    or child.get("type") != "comment" or child.get("deleted") or child.get("dead")):
                return None
            text = _paragraphs(child.get("text"))
            if text and child.get("by"):
                return {"who": _plain(child["by"]), "text": text[:600] + ("…" if len(text) > 600 else ""), "ago": ""}
            return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            for (item, _), pick in zip(jobs[:90], pool.map(reply, jobs[:90]), strict=True):
                if pick:
                    item.extra.setdefault("picks", []).append(pick)
    return items
