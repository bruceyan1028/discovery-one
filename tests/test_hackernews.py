from __future__ import annotations

import json
from datetime import datetime

from app.collectors import hackernews
from app.fetch import FetchResult
from app.pipeline.collect import collect_all

SOURCE = {
    "source_id": "hackernews-firebase",
    "type": "hackernews",
    "url": "https://hacker-news.firebaseio.com/v0",
    "config": {
        "platform": "hn",
        "lists": ["topstories", "showstories"],
        "max_items_per_list": 30,
        "min_score": 3,
        "lookback_hours": 48,
    },
}


def _ms(value: str) -> int:
    return int(datetime.fromisoformat(value).timestamp() * 1000)


def _story(**overrides):
    story = {
        "id": 1,
        "type": "story",
        "title": "Show HN: an open source LLM router",
        "url": "https://example.com/router",
        "time": 1796774400,  # 2026-12-09T00:00:00Z
        "score": 120,
        "descendants": 42,
        "by": "alice",
        "text": "",
    }
    story.update(overrides)
    return story


def test_stories_to_items_applies_production_rules():
    now = 1796774400 * 1000  # 2026-12-09T00:00:00Z
    stories = [
        _story(id=1),
        # title has no keyword and the text does: kept
        _story(id=2, title="Weekly update", text="We shipped a new inference stack", url=""),
        # no keyword anywhere: dropped
        _story(id=3, title="Cooking pasta properly", text=""),
        # below min score: dropped
        _story(id=4, title="AI model release", score=2),
        # older than the 48h lookback: dropped
        _story(id=5, title="AI model release", time=1796774400 - 72 * 3600),
        # non-story / deleted: dropped
        _story(id=6, type="job", title="AI job"),
        _story(id=7, deleted=True, title="AI deleted"),
    ]
    items = hackernews.stories_to_items(SOURCE, stories, now_ms=now)
    assert [item.extra["hn_id"] for item in items] == [1, 2]

    first = items[0]
    assert first.guid == "hn:1"
    assert first.url == "https://example.com/router"
    assert first.content_type == "article"
    assert first.published == "2026-12-09T00:00:00Z"
    assert "Hacker News discussion: https://news.ycombinator.com/item?id=1" in first.summary
    assert "Points: 120. Comments: 42. Author: alice." in first.summary

    # a story without its own URL falls back to the discussion page
    assert items[1].url == "https://news.ycombinator.com/item?id=2"


def test_stories_to_items_uses_custom_keyword():
    source = dict(SOURCE)
    source["config"] = {**SOURCE["config"], "ai_keyword": r"\brobot\b"}
    now = 1796774400 * 1000
    items = hackernews.stories_to_items(
        source,
        [_story(id=1, title="A robot arm for labs"), _story(id=2, title="A note about agents")],
        now_ms=now,
    )
    assert [item.guid for item in items] == ["hn:1"]


def test_collect_hackernews_fetches_lists_and_stories(monkeypatch, settings):
    # the collector's lookback is measured against the real clock, so the fixture must be too
    now = int(datetime.now().timestamp())
    payloads = {
        "https://hacker-news.firebaseio.com/v0/topstories.json": [1, 2],
        "https://hacker-news.firebaseio.com/v0/showstories.json": [2, 3],
        "https://hacker-news.firebaseio.com/v0/item/1.json": _story(
            id=1, time=now - 3600, title="An LLM inference benchmark", url="https://example.com/bench"
        ),
        "https://hacker-news.firebaseio.com/v0/item/2.json": _story(
            id=2, time=now - 3600, title="Show HN: agent toolkit", url="https://example.com/toolkit"
        ),
        "https://hacker-news.firebaseio.com/v0/item/3.json": None,
    }
    calls: list[str] = []

    def fake_get(url, **kwargs):
        calls.append(url)
        return FetchResult(
            url=url,
            status=200,
            headers={"content-type": "application/json"},
            body=json.dumps(payloads[url]).encode(),
        )

    monkeypatch.setattr(hackernews, "safe_get", fake_get)
    items = hackernews.collect_hackernews(SOURCE, settings)
    assert [item.extra["hn_id"] for item in items] == [1, 2]
    # both lists were requested and item 2 is fetched once despite appearing twice
    assert calls.count("https://hacker-news.firebaseio.com/v0/item/2.json") == 1


def _insert_source(db, source_id: str, *, last_fetched_at: int, last_status: str, config: dict):
    db.insert(
        "sources",
        {
            "source_id": source_id,
            "name": source_id,
            "type": "rss",
            "url": "https://example.com/feed",
            "tier": "media",
            "enabled": 1,
            "license": "",
            "notes": "",
            "config": json.dumps(config),
            "last_fetched_at": last_fetched_at,
            "last_status": last_status,
            "last_error": "",
            "created_at": 0,
            "updated_at": 0,
        },
    )


def test_collect_all_honours_source_cadence(db, settings, monkeypatch):
    import app.pipeline.collect as collect_module
    from app.util import now_ms

    fetched: list[str] = []
    monkeypatch.setattr(
        collect_module,
        "collect",
        lambda source, settings: fetched.append(source["source_id"]) or [],
    )
    _insert_source(
        db,
        "daily-source",
        last_fetched_at=now_ms() - 60_000,
        last_status="ok",
        config={"cadence_minutes": 1440},
    )
    _insert_source(
        db,
        "always-source",
        last_fetched_at=0,
        last_status="",
        config={},
    )

    result = collect_all(db, settings)
    assert result["skipped_cadence"] == ["daily-source"]
    assert fetched == ["always-source"]

    # --force ignores the cadence for an explicit refetch
    result = collect_all(db, settings, force=True)
    assert result["skipped_cadence"] == []
    assert fetched == ["always-source", "always-source", "daily-source"]
