from __future__ import annotations

from app.relevance import rule_score
from app.util import now_ms


def test_rule_score_separates_ai_news_from_general_news():
    ai = rule_score("OpenAI releases a new agent framework", "The model ships with tool calling.", None, None)
    assert ai >= 0.6
    general = rule_score("金粒门的新鲜零食，有“保鲜期”吗？", "“新鲜”是最大的卖点，也是最贵的成本。", None, None)
    assert general < 0.35
    weak = rule_score("山姆忙着卖 9.9 元的奶茶", "消费者买单吗？", None, None)
    assert weak <= 0.15


def test_taxonomy_hits_boost_the_score():
    low = rule_score("A new chip launch", "", None, None)
    high = rule_score("A new chip launch", "", '[{"id": "nvidia"}]', '[{"id": "nvidia"}]')
    assert high > low


def test_snapshot_skips_low_relevance(seeded_db, settings):
    from app.db import Database  # noqa: F401
    from app.snapshot import build_snapshot

    rows = seeded_db.query("SELECT signal_id FROM signals ORDER BY published_at DESC LIMIT 2")
    seeded_db.update("signals", {"signal_id": rows[0]["signal_id"]}, {"relevance": 0.9})
    seeded_db.update("signals", {"signal_id": rows[1]["signal_id"]}, {"relevance": 0.05})
    data = build_snapshot(seeded_db, settings)
    ids = {a["id"] for a in data["articles"]}
    assert rows[0]["signal_id"] in ids
    assert rows[1]["signal_id"] not in ids


def test_recompute_runs_llm_batches_concurrently(db, settings, monkeypatch):
    import threading
    import time

    from app import relevance

    now = now_ms()
    for i in range(25):
        db.insert(
            "signals",
            {
                "signal_id": f"amb-{i}",
                "source_id": "amb-src",
                "url": f"https://example.com/amb-{i}",
                "url_key": f"u-amb-{i}",
                "dedup_key": f"d-amb-{i}",
                "title": "Something happened in the industry",
                "summary": "",
                "content_type": "article",
                "lang": "en",
                "regions": "",
                "published_at": now,
                "fetched_at": now,
                "topics": "[]",
                "entities": "[]",
                "evidence": "[]",
                "relevance": 0.4,
                "analysis": "{}",
            },
        )

    monkeypatch.setattr(relevance, "rule_score", lambda *args, **kwargs: 0.4)

    active = 0
    peak = 0
    batches: list[int] = []
    lock = threading.Lock()

    def fake_batch(items, settings):
        nonlocal active, peak
        batches.append(len(items))
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return {item["signal_id"]: 0.9 for item in items}

    monkeypatch.setattr(relevance, "_llm_batch", fake_batch)
    stats = relevance.recompute(db, settings, days=30, use_llm=True)
    assert stats["ambiguous"] == 25
    assert stats["llm_checked"] == 25
    assert len(batches) == 3, "25 rows at 12 per batch"
    assert peak > 1, "batches should run concurrently"
    values = {row["relevance"] for row in db.query("SELECT relevance FROM signals")}
    assert values == {0.9}
