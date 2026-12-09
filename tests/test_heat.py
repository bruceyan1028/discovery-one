from __future__ import annotations

import time

from app.db import init_database
from app.scoring import heat
from tests.conftest import make_settings


def _source(db, source_id: str, name: str, config: str = "{}") -> None:
    now = int(time.time() * 1000)
    db.insert(
        "sources",
        {
            "source_id": source_id,
            "name": name,
            "type": "rss",
            "url": f"https://example.com/{source_id}",
            "tier": "media",
            "enabled": 1,
            "license": "",
            "notes": "",
            "config": config,
            "last_fetched_at": now,
            "last_status": "ok",
            "last_error": "",
            "created_at": now,
            "updated_at": now,
        },
    )


def _signal(db, signal_id: str, source_id: str, title: str, published: int) -> None:
    db.insert(
        "signals",
        {
            "signal_id": signal_id,
            "source_id": source_id,
            "url": f"https://example.com/{signal_id}",
            "url_key": f"url-{signal_id}",
            "dedup_key": f"dedup-{signal_id}",
            "title": title,
            "summary": "",
            "content_type": "article",
            "lang": "en",
            "regions": "",
            "published_at": published,
            "fetched_at": published,
            "topics": "[]",
            "entities": "[]",
            "evidence": "[]",
            "relevance": 0.5,
            "analysis": "{}",
        },
    )


def test_similarity_merges_the_same_event():
    assert heat.similarity("OpenAI releases an agent framework", "OpenAI releases agent framework!") >= 0.7
    assert heat.similarity("OpenAI releases an agent framework", "NVIDIA earnings beat estimates") < 0.5


def test_grouped_sources_count_once(tmp_path):
    settings = make_settings(tmp_path)
    db = init_database(settings)
    _source(db, "a", "Acme News", '{"group": "acme"}')
    _source(db, "b", "Acme Blog", '{"group": "acme"}')
    _source(db, "c", "Other Wire")
    now = int(time.time() * 1000)
    title = "OpenAI releases an agent framework for enterprise workflows"
    _signal(db, "s1", "a", title, now - 3600000)
    _signal(db, "s2", "b", title, now - 2 * 3600000)
    _signal(db, "s3", "c", title, now - 3 * 3600000)

    clusters = heat.rebuild_clusters(db, settings, now=now)
    assert len(clusters) == 1
    cluster = clusters[0]
    assert len(cluster["members"]) == 3
    assert set(cluster["participants"]) == {"group:acme", "source:c"}
    expected = 0.5 ** (1 / 24) + 0.5 ** (3 / 24)
    assert abs(cluster["heat"] - expected) < 0.01

    hot = heat.hot_clusters(db, settings, now=now)
    assert len(hot) == 1
    assert hot[0]["participants"] == 2
    assert hot[0]["heat"] > 1.8

    stored = db.query_one("SELECT member_count FROM clusters WHERE cluster_id=?", (cluster["cluster_id"],))
    assert stored["member_count"] == 3


def test_hot_falls_back_to_single_participant_clusters(tmp_path):
    settings = make_settings(tmp_path)
    db = init_database(settings)
    _source(db, "a", "Acme News")
    now = int(time.time() * 1000)
    _signal(db, "s1", "a", "A lone story with a unique title", now - 3600000)

    hot = heat.hot_clusters(db, settings, now=now)
    assert len(hot) == 1
    assert hot[0]["participants"] == 1


def test_hot_drops_old_clusters(tmp_path):
    settings = make_settings(tmp_path)
    db = init_database(settings)
    _source(db, "a", "Acme News")
    _source(db, "b", "Another Wire")
    now = int(time.time() * 1000)
    title = "An old story that keeps circulating"
    _signal(db, "s1", "a", title, now - 40 * 3600000)
    _signal(db, "s2", "b", title, now - 39 * 3600000)

    assert heat.hot_clusters(db, settings, now=now) == []


def test_hot_uses_the_newest_relevant_member(tmp_path):
    settings = make_settings(tmp_path)
    db = init_database(settings)
    _source(db, "a", "Acme News")
    _source(db, "b", "Another Wire")
    now = int(time.time() * 1000)
    title = "OpenAI releases a model for enterprise agents"
    _signal(db, "old", "a", title, now - 20 * 3600000)
    _signal(db, "fresh", "b", title, now - 3600000)
    db.update("signals", {"signal_id": "old"}, {"relevance": 0.99})
    db.update("signals", {"signal_id": "fresh"}, {"relevance": 0.7})

    hot = heat.hot_clusters(db, settings, now=now)
    assert hot[0]["id"] == "fresh"
