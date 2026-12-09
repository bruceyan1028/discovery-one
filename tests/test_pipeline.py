from __future__ import annotations

import pytest

from app.collectors import RawItem
from app.pipeline.collect import build_keys, collect_source, parse_published, store_item
from app.util import now_ms


def test_parse_published_formats():
    fallback = now_ms()
    assert parse_published("2025-11-24T08:00:00Z", fallback) < fallback
    assert parse_published(1_700_000_100, fallback) == 1_700_000_100_000  # seconds
    assert parse_published(1_700_000_100_000, fallback) == 1_700_000_100_000  # ms
    assert parse_published("not a date", fallback) == fallback
    assert parse_published(fallback + 10 * 86400000, fallback) == fallback  # future clamp


def test_dedup_keys_prefer_guid_then_url():
    source_id = "src"
    with_url = RawItem(title="Same title", url="https://example.com/a?utm_source=x", guid="")
    without_url = RawItem(title="Same title", url="", guid="abc")
    assert build_keys(source_id, with_url)[0] != build_keys(source_id, without_url)[0]
    assert build_keys(source_id, with_url)[0] == build_keys(
        source_id, RawItem(title="Same title", url="https://example.com/a", guid="")
    )[0]


def test_store_item_is_idempotent(settings, db):
    source = {"source_id": "src-a", "config": {}}
    item = RawItem(title="A signal", url="https://example.com/a", summary="hello", content_type="article")
    assert store_item(db, source, item, settings, now_ms()) == "new"
    assert store_item(db, source, item, settings, now_ms()) == "duplicate"
    row = db.query_one("SELECT COUNT(*) AS n FROM signals")
    assert row["n"] == 1


def test_duplicate_repairs_a_fetch_time_stamped_as_publish_time(settings, db):
    source = {"source_id": "src-a", "config": {}}
    fetched = now_ms()
    first = RawItem(title="Introducing Claude Haiku 5.5", url="https://example.com/old", content_type="article")
    assert store_item(db, source, first, settings, fetched) == "new"

    dated = RawItem(
        title=first.title,
        url=first.url,
        published="Oct 7, 2026",
        content_type="article",
    )
    assert store_item(db, source, dated, settings, fetched) == "duplicate"
    row = db.query_one("SELECT published_at FROM signals WHERE source_id='src-a'")
    assert row["published_at"] < fetched


def test_strict_sources_do_not_use_fetch_time_for_undated_items(settings, db):
    strict = {"source_id": "strict", "config": {"date_policy": "strict"}}
    current = {"source_id": "current", "config": {"date_policy": "fetch_time"}}
    fetched = now_ms()
    item = RawItem(title="Undated", url="https://example.com/undated")

    assert store_item(db, strict, item, settings, fetched) == "new"
    assert store_item(db, current, RawItem(title="Undated", url="https://example.com/current"), settings, fetched) == "new"

    rows = {
        row["source_id"]: int(row["published_at"])
        for row in db.query("SELECT source_id, published_at FROM signals WHERE title='Undated'")
    }
    assert rows["strict"] == fetched - 30 * 86400000
    assert rows["current"] == fetched


def test_collect_source_records_status(settings, db, monkeypatch):
    import app.pipeline.collect as collect_module

    db.insert(
        "sources",
        {
            "source_id": "src-a",
            "name": "A",
            "type": "rss",
            "url": "https://example.com/feed",
            "tier": "media",
            "enabled": 1,
            "license": "",
            "notes": "",
            "config": "{}",
            "last_fetched_at": 0,
            "last_status": "",
            "last_error": "",
            "created_at": 0,
            "updated_at": 0,
        },
    )
    monkeypatch.setattr(
        collect_module,
        "collect",
        lambda source, settings: [RawItem(title="One", url="https://example.com/1")],
    )
    result = collect_source(db, db.query_one("SELECT * FROM sources"), settings)
    assert result["status"] == "ok"
    assert result["new"] == 1
    row = db.query_one("SELECT last_status FROM sources WHERE source_id='src-a'")
    assert row["last_status"] == "ok"


def test_collect_source_records_error(settings, db, monkeypatch):
    import app.pipeline.collect as collect_module

    db.insert(
        "sources",
        {
            "source_id": "src-b",
            "name": "B",
            "type": "rss",
            "url": "https://example.com/feed",
            "tier": "media",
            "enabled": 1,
            "license": "",
            "notes": "",
            "config": "{}",
            "last_fetched_at": 0,
            "last_status": "",
            "last_error": "",
            "created_at": 0,
            "updated_at": 0,
        },
    )

    def boom(source, settings):
        raise ValueError("bad feed")

    monkeypatch.setattr(collect_module, "collect", boom)
    result = collect_source(db, db.query_one("SELECT * FROM sources"), settings)
    assert result["status"] == "error"
    row = db.query_one("SELECT last_status, last_error FROM sources WHERE source_id='src-b'")
    assert row["last_status"] == "error"
    assert "bad feed" in row["last_error"]


def test_seeded_demo_has_expected_shape(seeded_db):
    signals = seeded_db.query_one("SELECT COUNT(*) AS n FROM signals")
    channels = seeded_db.query_one("SELECT COUNT(*) AS n FROM channels")
    entries = seeded_db.query_one("SELECT COUNT(*) AS n FROM channel_entries")
    assert signals["n"] == 22
    assert channels["n"] == 8
    assert entries["n"] > 0
    legal = seeded_db.query_one(
        "SELECT COUNT(*) AS n FROM channel_entries WHERE channel_id='legal'"
    )
    assert legal["n"] >= 6
    row = seeded_db.query_one("SELECT topics, entities, regions FROM signals WHERE signal_id='demo-003'")
    assert "regulation" in row["topics"]
    assert "eu" in row["entities"]
    assert ",eu," in row["regions"]


def test_collector_respects_robots(settings, monkeypatch):
    import app.collectors as collectors

    monkeypatch.setattr(collectors, "is_allowed_url", lambda url, settings: False)
    with pytest.raises(collectors.CollectorError) as exc:
        collectors.collect({"type": "rss", "url": "https://example.com/feed", "config": {}}, settings)
    assert "robots_disallow" in str(exc.value)


def _insert_source(db, source_id: str) -> None:
    now = now_ms()
    db.insert(
        "sources",
        {
            "source_id": source_id,
            "name": source_id,
            "type": "rss",
            "url": f"https://example.com/{source_id}",
            "tier": "media",
            "enabled": 1,
            "license": "",
            "notes": "",
            "config": "{}",
            "last_fetched_at": 0,
            "last_status": "",
            "last_error": "",
            "created_at": now,
            "updated_at": now,
        },
    )


def test_collect_all_fetches_sources_concurrently(db, settings, monkeypatch):
    import threading
    import time

    from app.pipeline import collect as collect_mod

    for i in range(4):
        _insert_source(db, f"src-{i}")

    active = 0
    peak = 0
    lock = threading.Lock()

    def fake_collect(source, settings):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.1)
        with lock:
            active -= 1
        return [
            RawItem(
                title=f"Item from {source['source_id']}",
                url=f"https://example.com/{source['source_id']}/1",
                guid=source["source_id"],
            )
        ]

    monkeypatch.setattr(collect_mod, "collect", fake_collect)
    stats = collect_mod.collect_all(db, settings)
    assert stats["new"] == 4
    assert peak > 1, "sources should be fetched concurrently"
