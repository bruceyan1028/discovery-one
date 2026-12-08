from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app import llm
from app.api import create_app
from app.brief import build_daily
from app.scoring import score
from tests.conftest import make_settings


def _settings(tmp_path):
    return make_settings(tmp_path, llm_base_url="http://llm.local", llm_model="test-model")


def test_daily_payload_round_trip(tmp_path):
    from app.db import init_database
    from app.pipeline.seed import seed_demo

    settings = _settings(tmp_path)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    original = llm.complete_json
    llm.complete_json = lambda *a, **k: {"attentionScore": 85, "contentType": "model_release"}
    try:
        scored = score.score_pending(db, settings, limit=20)
        assert scored["scored"] == 20

        build_daily(db, settings)
        row = db.query_one("SELECT day, payload FROM briefs WHERE kind='daily' ORDER BY day DESC LIMIT 1")
        assert row and row["payload"]
        payload = json.loads(row["payload"])

        assert payload["date"] == row["day"]
        assert 1 <= len(payload["top"]) <= 10
        first = payload["top"][0]
        assert first["score"] == 85
        assert first["why"]
        assert first["sources"] and first["sources"][0]["name"]

        assert payload["keywords"], "seeded topics should produce a word cloud"
        assert {"term", "heat", "delta"} <= set(payload["keywords"][0])
        assert payload["hot"], "every cluster is a fallback when none has two participants"
        assert {"id", "heat"} <= set(payload["hot"][0])
        assert payload["stocks"] == []

        client = TestClient(create_app(settings, database=db))
        latest = client.get("/api/daily")
        assert latest.status_code == 200
        assert latest.json()["date"] == payload["date"]
        by_day = client.get(f"/api/daily/{payload['date']}")
        assert by_day.status_code == 200
        assert client.get("/api/daily/1999-01-01").status_code == 404
    finally:
        llm.complete_json = original


def test_daily_top_merges_duplicate_events(tmp_path):
    import time

    from app.db import init_database
    from app.pipeline.seed import seed_demo

    settings = _settings(tmp_path)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    sources = [row["source_id"] for row in db.query("SELECT source_id FROM sources LIMIT 2")]
    now = int(time.time() * 1000)
    titles = [
        "Alibaba Releases Qwen4-35B-A3B: Open-Weight MoE Model With 1M Context",
        "Alibaba Releases Qwen4-35B-A3B, the First Mid-Size Qwen4 Open Weights",
    ]
    for i, title in enumerate(titles):
        db.insert(
            "signals",
            {
                "signal_id": f"dup-{i}",
                "source_id": sources[i],
                "url": f"https://example.test/{i}",
                "url_key": f"dup-key-{i}",
                "dedup_key": f"dup-dedup-{i}",
                "title": title,
                "summary": "same announcement, two outlets",
                "content_type": "article",
                "published_at": now - 1000,
                "fetched_at": now,
                "relevance": 0.9,
                "analysis": json.dumps({"ai_points": ["one event"]}),
                "score": 92 - i,
                "score_status": "ok",
            },
        )

    build_daily(db, settings)
    payload = json.loads(
        db.query_one("SELECT payload FROM briefs WHERE kind='daily' ORDER BY day DESC LIMIT 1")["payload"]
    )
    ids = [item["id"] for item in payload["top"]]
    assert "dup-0" in ids, "the representative keeps the higher score"
    assert "dup-1" not in ids, "the duplicate outlet merges into one event"
    merged = next(item for item in payload["top"] if item["id"] == "dup-0")
    assert len({src["name"] for src in merged["sources"]}) == 2
    assert 0 < len(payload["hot"]) <= 5


def test_daily_top_skips_rows_under_relevance_floor(tmp_path):
    """A high score alone must not earn a rank: the board would never list the story."""
    import time

    from app.db import init_database
    from app.pipeline.seed import seed_demo
    from app.relevance import FLOOR

    settings = _settings(tmp_path)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    source = db.query_one("SELECT source_id FROM sources LIMIT 1")["source_id"]
    now = int(time.time() * 1000)
    db.insert(
        "signals",
        {
            "signal_id": "low-relevance",
            "source_id": source,
            "url": "https://example.test/low-relevance",
            "url_key": "low-relevance",
            "dedup_key": "low-relevance",
            "title": "Off-topic story that scored high",
            "summary": "not about AI",
            "content_type": "article",
            "published_at": now - 1000,
            "fetched_at": now,
            "relevance": FLOOR - 0.1,
            "analysis": json.dumps({"ai_points": ["off topic"]}),
            "score": 99,
            "score_status": "ok",
        },
    )
    build_daily(db, settings)
    payload = json.loads(
        db.query_one("SELECT payload FROM briefs WHERE kind='daily' ORDER BY day DESC LIMIT 1")["payload"]
    )
    assert "low-relevance" not in [item["id"] for item in payload["top"]]


def test_llm_group_validation_rejects_partial_coverage():
    from app.scoring.daily import _valid_groups

    assert _valid_groups({"groups": [[0, 2], [1]]}, 3) == [[0, 2], [1]]
    assert _valid_groups({"groups": [[0, 1]]}, 3) is None  # index 2 missing
    assert _valid_groups({"groups": [[0], [0]]}, 2) is None  # duplicated index
    assert _valid_groups({"groups": [[0, 5]]}, 2) is None  # out of range
    assert _valid_groups({"nope": 1}, 2) is None
