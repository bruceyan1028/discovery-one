from __future__ import annotations

import pytest

from app import llm
from app.scoring import rubric, score
from tests.conftest import make_settings


def _llm_settings(tmp_path):
    return make_settings(tmp_path, llm_base_url="http://llm.local", llm_model="test-model")


def _first_row(db):
    return db.query_one(
        "SELECT s.*, src.name AS src_name, src.type AS src_type, src.tier AS src_tier, "
        "src.config AS src_config FROM signals s LEFT JOIN sources src "
        "ON src.source_id = s.source_id ORDER BY s.signal_id LIMIT 1"
    )


def test_rubric_weights_and_thresholds():
    for weights in rubric.WEIGHTS.values():
        assert sum(weights.values()) == 10
    assert rubric.combine(
        {"sig": 10, "nov": 10, "cred": 10, "reson": 10, "act": 10}, "model_release"
    ) == 100
    assert rubric.threshold("official", "article") == 55
    assert rubric.threshold("community", "paper") == 65
    assert rubric.passes(60, "media", "article") is True
    assert rubric.passes(59, "media", "article") is False
    assert rubric.why_for("research_paper", 85).startswith("研究论文")


def test_double_score_and_cache(tmp_path):
    from app.db import init_database
    from app.pipeline.seed import seed_demo

    settings = _llm_settings(tmp_path)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    calls = []

    def fake(messages, settings, **kwargs):
        calls.append(1)
        return {"attentionScore": 78, "contentType": "model_release"}

    llm.complete_json = fake
    try:
        row = _first_row(db)
        result = score.score_signal(db, settings, row, run_id="run-1")
        assert result["score"] == 78
        assert len(calls) == 2

        # a second run reuses both attempts: no new calls, same score
        again = score.score_signal(db, settings, row, run_id="run-2")
        assert again["score"] == 78
        assert len(calls) == 2

        rows = db.query(
            "SELECT attempt FROM signal_scores WHERE signal_id=? ORDER BY attempt",
            (row["signal_id"],),
        )
        assert [r["attempt"] for r in rows] == [1, 2]
        stored = db.query_one(
            "SELECT score, score_status, prompt_version FROM signals WHERE signal_id=?",
            (row["signal_id"],),
        )
        assert float(stored["score"]) == 78.0
        assert stored["score_status"] == "scored"
        assert stored["prompt_version"] == rubric.prompt_version()
    finally:
        llm.complete_json = original_complete


original_complete = llm.complete_json


def test_failed_calls_mark_the_signal(tmp_path):
    from app.db import init_database
    from app.pipeline.seed import seed_demo

    settings = _llm_settings(tmp_path)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    llm.complete_json = lambda *a, **k: None
    try:
        row = _first_row(db)
        assert score.score_signal(db, settings, row, run_id="run-x") is None
        stored = db.query_one(
            "SELECT score, score_status FROM signals WHERE signal_id=?",
            (row["signal_id"],),
        )
        assert stored["score"] is None
        assert stored["score_status"] == "failed"
        assert db.query("SELECT * FROM signal_scores") == []
    finally:
        llm.complete_json = original_complete


def test_score_pending_is_disabled_without_llm(seeded_db, settings):
    result = score.score_pending(seeded_db, settings)
    assert result["reason"] == "scoring_disabled"
    assert result["scored"] == 0


def test_score_pending_respects_budget(tmp_path):
    from app.db import init_database
    from app.pipeline.seed import seed_demo

    settings = _llm_settings(tmp_path)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    llm.complete_json = lambda *a, **k: {"attentionScore": 70, "contentType": "industry_event"}
    try:
        result = score.score_pending(db, settings, limit=3)
        assert result["scored"] == 3
        assert db.query(
            "SELECT * FROM signals WHERE score_status='scored'"
        ).__len__() == 3
    finally:
        llm.complete_json = original_complete


def test_fallback_model_is_used_when_primary_fails(tmp_path):
    from app.db import init_database
    from app.pipeline.seed import seed_demo

    settings = make_settings(
        tmp_path,
        llm_base_url="http://llm.local",
        llm_model="primary-model",
        llm_fallback_model="fallback-model",
    )
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)

    def fake(messages, settings, *, model=None, **kwargs):
        if model == "fallback-model":
            return {"attentionScore": 72, "contentType": "industry_event"}
        return None

    llm.complete_json = fake
    try:
        row = _first_row(db)
        result = score.score_signal(db, settings, row, run_id="run-fb")
        assert result["score"] == 72
        rows = db.query(
            "SELECT DISTINCT model FROM signal_scores WHERE signal_id=?",
            (row["signal_id"],),
        )
        assert [r["model"] for r in rows] == ["fallback-model"]
    finally:
        llm.complete_json = original_complete
