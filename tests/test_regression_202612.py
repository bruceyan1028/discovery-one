"""Regression tests for the Dec 2026 health audit fixes.

Coverage:
- prompt version upgrade triggers re-scoring
- demo scoring uses distinct run_ids
- robots cache stays bounded
- since parameter parsing handles seconds/milliseconds
- daily payload avoids N+1 queries
"""

from __future__ import annotations

from app.db import init_database
from app.pipeline.seed import seed_demo
from app.query import _parse_since
from app.robots import _CACHE, _CACHE_MAX, robots_text
from app.scoring import rubric, score
from app.util import now_ms
from tests.conftest import make_settings


def test_prompt_version_upgrade_triggers_rescore(tmp_path):
    """When prompt version changes, old scores are discarded and re-run."""
    from app import llm

    settings = make_settings(tmp_path, llm_base_url="http://llm", llm_model="test")
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)

    # Mark all signals as scored with old prompt version
    old_pv = "v1"
    current_pv = rubric.prompt_version()
    db.execute(
        "UPDATE signals SET prompt_version=?, score_status='scored', score=75 WHERE analysis IS NOT NULL",
        (old_pv,),
    )

    original_complete = llm.complete_json
    llm.complete_json = lambda *a, **k: {"attentionScore": 88, "contentType": "model_release"}
    try:
        result = score.score_pending(db, settings, limit=5)
        assert result["scored"] == 5, "should rescore signals with old prompt_version"

        rescored = db.query("SELECT prompt_version FROM signals WHERE score_status='scored' ORDER BY scored_at DESC LIMIT 5")
        for row in rescored:
            assert row["prompt_version"] == current_pv, "rescored signals should have current prompt_version"
    finally:
        llm.complete_json = original_complete


def test_demo_scoring_uses_distinct_run_ids(tmp_path):
    """Each demo scoring run gets a unique run_id to avoid score_id collisions."""
    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)

    score.score_pending(db, settings, limit=5)
    run_ids = {row["run_id"] for row in db.query("SELECT DISTINCT run_id FROM signal_scores")}
    assert len(run_ids) == 1
    assert list(run_ids)[0].startswith("demo-")

    score.score_pending(db, settings, limit=5)
    run_ids_after = {row["run_id"] for row in db.query("SELECT DISTINCT run_id FROM signal_scores")}
    assert len(run_ids_after) == 2, "second run should create a distinct run_id"


def test_robots_cache_stays_bounded(settings, monkeypatch):
    """The robots cache evicts old entries when it exceeds _CACHE_MAX."""
    from types import SimpleNamespace

    # Exercise the real LRU without making 1,124 network calls to .example.
    monkeypatch.setattr("app.robots.safe_get", lambda *a, **kw: SimpleNamespace(status=200, text=""))
    _CACHE.clear()
    for i in range(_CACHE_MAX + 100):
        origin = f"https://site{i}.example"
        robots_text(origin, settings)
    assert len(_CACHE) <= _CACHE_MAX, "cache grew beyond limit"
    assert "https://site0.example" not in _CACHE, "oldest entry should be evicted"


def test_since_handles_seconds_and_milliseconds(settings):
    """_parse_since distinguishes epoch seconds (10 digits) from milliseconds (13 digits)."""
    sec_ts = "1700000000"  # 10 digits: epoch seconds
    ms_ts = "1700000000000"  # 13 digits: epoch milliseconds

    result_sec = _parse_since(sec_ts, settings)
    result_ms = _parse_since(ms_ts, settings)

    assert result_sec == 1700000000 * 1000, "10-digit timestamp should be treated as seconds"
    assert result_ms == 1700000000000, "13-digit timestamp should be treated as milliseconds"


def test_daily_payload_batches_scored_types(tmp_path):
    """build_daily_payload reads signal_scores in one batch, not per-signal."""
    from app.scoring import daily

    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    score.score_pending(db, settings, limit=20)

    query_count = [0]
    original_query = db.query

    def counting_query(sql, *args):
        if "signal_scores" in sql:
            query_count[0] += 1
        return original_query(sql, *args)

    db.query = counting_query
    try:
        now = now_ms()
        daily.build_daily_payload(db, settings, now - 86400000, now)
        assert query_count[0] == 1, "should fetch all scored types in one query, not per-signal"
    finally:
        db.query = original_query
