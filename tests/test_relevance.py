from __future__ import annotations

from app.relevance import rule_score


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
    from app.safelight_snapshot import build_snapshot

    rows = seeded_db.query("SELECT signal_id FROM signals ORDER BY published_at DESC LIMIT 2")
    seeded_db.update("signals", {"signal_id": rows[0]["signal_id"]}, {"relevance": 0.9})
    seeded_db.update("signals", {"signal_id": rows[1]["signal_id"]}, {"relevance": 0.05})
    data = build_snapshot(seeded_db, settings)
    ids = {a["id"] for a in data["articles"]}
    assert rows[0]["signal_id"] in ids
    assert rows[1]["signal_id"] not in ids
