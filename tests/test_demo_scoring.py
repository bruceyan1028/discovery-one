from __future__ import annotations

from app.db import init_database
from app.pipeline.seed import seed_demo
from app.scoring import daily, score
from app.util import now_ms
from tests.conftest import make_settings


def test_demo_mode_scores_without_key(tmp_path):
    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)

    result = score.score_pending(db, settings)
    assert result["demo"] is True
    assert result["scored"] == 20
    assert result["model"] == "demo-local"

    scored = db.query_one("SELECT COUNT(*) AS n FROM signals WHERE score IS NOT NULL")
    assert int(scored["n"]) == 20
    models = db.query("SELECT DISTINCT model FROM signal_scores")
    assert [row["model"] for row in models] == ["demo-local"]

    now = now_ms()
    payload = daily.build_daily_payload(db, settings, now - 86400000, now)
    assert payload["demo"] is True
    assert payload["top"], "demo scores should still produce a ranked list"


def test_demo_scoring_never_runs_when_disabled(tmp_path):
    settings = make_settings(tmp_path, demo_mode=True, scoring_enabled=False)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    result = score.score_pending(db, settings)
    assert result["reason"] == "scoring_disabled"
    assert result["scored"] == 0
