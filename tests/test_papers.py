from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app import papers
from app.db import init_database
from app.papers import qualification, signal_score, title_excluded
from tests.conftest import make_settings


def qualified(**overrides):
    kwargs = {
        "meta": {"comment": "Accepted at NeurIPS 2025", "primary": "cs.AI"},
        "title": "A state-of-the-art benchmark and open-source toolkit for agents",
        "summary": "We release code and weights; see https://github.com/x/y for the benchmark. " * 12,
        "upvotes": 40,
    }
    kwargs.update(overrides)
    return qualification(
        kwargs["meta"],
        kwargs["title"],
        kwargs["summary"],
        kwargs.get("openalex"),
        upvotes=kwargs["upvotes"],
        is_arxiv=kwargs.get("is_arxiv", True),
        settings=kwargs.get("settings"),
    )


def test_signal_score_rewards_evidence_and_punishes_coursework():
    strong = signal_score(
        "SOTA benchmark released",
        "We release code at https://github.com/x/y and outperform the previous model " * 20,
    )
    weak = signal_score("A course project", "lecture homework for students")
    assert strong >= 80
    assert weak <= 20


def test_title_exclusions():
    assert title_excluded("课件下载：大模型入门")
    assert title_excluded("Retracted: a flawed study")
    assert not title_excluded("A new benchmark for agents")


def test_accepted_venue_passes():
    result = qualified()
    assert result["excluded"] == ""
    assert result["quality"] >= 60


def test_unaccepted_preprint_without_heat_falls_to_quality():
    # no Hugging Face page is "community unknown", not community zero; without
    # a venue the renormalised quality still cannot reach the floor
    result = qualified(meta={}, upvotes=0)
    assert result["excluded"] == "quality"
    assert result["score"] == 0.0


def test_unaccepted_preprint_with_journal_venue_passes_without_heat():
    result = qualified(meta={"journal_ref": "Journal of Machine Learning Research"}, upvotes=0)
    assert result["excluded"] == ""
    assert result["quality"] >= 60


def test_require_heat_setting_still_drops_heatless_preprints(tmp_path):
    result = qualified(meta={}, upvotes=0, settings=make_settings(tmp_path, arxiv_require_heat=True))
    assert result["excluded"] == "community"
    assert result["score"] == 0.0


def test_unaccepted_preprint_with_real_traction_passes():
    result = qualified(meta={}, upvotes=500)
    assert result["excluded"] == ""
    assert result["quality"] >= 60


def test_low_signal_preprint_is_dropped():
    result = qualified(
        meta={},
        title="Some notes",
        summary="A short note.",
        upvotes=500,
    )
    assert result["excluded"] in {"signal", "quality"}


def test_retraction_drops_the_paper():
    result = qualified(openalex={"retracted": True})
    assert result["excluded"] == "retracted"
    assert result["quality"] == 0.0


def _insert_arxiv(db, signal_id: str, ident: str, title: str, published: int) -> None:
    db.insert(
        "signals",
        {
            "signal_id": signal_id,
            "source_id": "arxiv-cs-ai",
            "url": f"https://arxiv.org/abs/{ident}",
            "url_key": f"url-{signal_id}",
            "dedup_key": f"dedup-{signal_id}",
            "title": title,
            "summary": "We release code at https://github.com/x/y and outperform prior work. " * 12,
            "content_type": "paper",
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


def test_per_day_cap_keeps_the_best_preprints(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, arxiv_max_per_day=1)
    db = init_database(settings)
    # Keep both publications on one local day even when CI runs just after midnight.
    yesterday = datetime.now(ZoneInfo(settings.tz)) - timedelta(days=1)
    now = int(yesterday.replace(hour=12).timestamp() * 1000)
    _insert_arxiv(db, "s1", "2501.00001", "A state-of-the-art benchmark for agents", now - 3600000)
    _insert_arxiv(db, "s2", "2501.00002", "A weaker benchmark note for agents", now - 7200000)

    monkeypatch.setattr(
        papers,
        "fetch_meta",
        lambda ids, settings: {
            "2501.00001": {"comment": "Accepted at NeurIPS 2025", "primary": "cs.AI"},
            "2501.00002": {"comment": "", "primary": "cs.AI"},
        },
    )
    monkeypatch.setattr(papers, "fetch_heat", lambda ids, settings: {"2501.00001": 500, "2501.00002": 500})

    stats = papers.qualify(db, settings)
    assert stats["capped"] == 1

    analyses = {
        row["signal_id"]: json.loads(row["analysis"])
        for row in db.query("SELECT signal_id, analysis FROM signals")
    }
    excluded = {sid: row["paper"]["excluded"] for sid, row in analyses.items()}
    assert sorted(excluded.values()) == ["", "daily_cap"]
