from __future__ import annotations

from app import livefeed


def _item(**overrides):
    base = {
        "id": "a",
        "title": "Title",
        "cn": "中文标题",
        "why": "为什么",
        "summary": "摘要",
        "read": "",
        "source": "来源",
        "category": "中文媒体",
        "topics": ["AI"],
        "url": "https://example.com/a",
        "cover": "",
        "score": 80.0,
        "cat": "article",
        "published_ms": 0,
    }
    base.update(overrides)
    return base


def test_score_covers_papers_and_news():
    paper = {"q": "84.6", "impact": "0", "novel": "0", "action": "0"}
    news = {"q": None, "impact": "80", "novel": "90", "action": "70"}
    assert livefeed._score(paper) == 84.6
    assert round(livefeed._score(news), 1) == 80.0


def test_platform_categories():
    assert livefeed._cat({"stype": "论文"}) == "paper"
    assert livefeed._cat({"stype": "公众号"}) == "wechat"
    assert livefeed._cat({"route": "HackerNews"}) == "hn"
    assert livefeed._cat({"sid": "discovery-one-xhs-1"}) == "xhs"
    assert livefeed._cat({"stype": "网页", "route": "RSS"}) == "article"


def test_relevance_gate_drops_general_feeds():
    assert livefeed._relevant(_item(category="其他", topics=["AI"]))
    assert not livefeed._relevant(_item(category="其他", topics=["其他"]))
    assert livefeed._relevant(_item(category="技术研究开源", topics=[]))


def test_brief_bullets_come_first_then_candidates():
    items = [
        _item(id="first", score=60.0),
        _item(id="second", score=90.0),
        _item(id="third", score=70.0),
    ]
    brief = {
        "关键要点": [{"title": "头条", "text": "说明", "refs": [1]}],
        "信号记录ID": ["first", "second", "third"],
    }
    top = livefeed._from_brief(brief, items)
    assert [item["id"] for item in top] == ["first", "second", "third"]
    assert top[0]["cn"] == "头条"
    assert top[0]["why"] == "说明"


def test_merge_snapshot_without_database(monkeypatch):
    monkeypatch.delenv("MYSQL_HOST", raising=False)
    assert livefeed.merge_snapshot({"articles": []}) is None
