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
