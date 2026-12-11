from __future__ import annotations

import json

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


def test_analysis_sections_become_headings():
    text = "## 一 || One\n第一段。\n\n## 二 || Two\n第二段。"
    blocks, toc = livefeed._analysis(text)
    assert [b["t"] for b in blocks] == ["h", "p", "h", "p"]
    assert blocks[0]["title_zh"] == "一" and blocks[0]["title"] == "One"
    assert [entry["label"] for entry in toc] == ["一", "二"]


def test_view_pairs_translated_paragraphs():
    row = {
        "analysis": "## 摘要 || Summary\n解读。",
        "cnbody": "第一段。\n\n第二段。",
        "rawbody": "First.\n\nSecond.",
        "media": None,
    }
    view = livefeed._view(_item(), row)
    assert view["kind"] == "essay"
    paragraphs = [b for b in view["blocks"] if b["t"] == "p"]
    # the analysis paragraph, then the paired original text
    assert paragraphs[1]["text"] == "First." and paragraphs[1]["text_zh"] == "第一段。"
    assert view["toc"][-1]["label"] == "中文全文"


def test_paper_view_uses_the_paper_shape():
    row = {"analysis": "【问题】\n正文。", "cnbody": None, "rawbody": "Abstract: text.", "media": None}
    view = livefeed._view(_item(cat="paper"), row)
    assert view["kind"] == "paper"
    assert view["abstract"] == "Abstract: text."
    assert view["abstractZh"] == "摘要"


def test_podcast_view_carries_the_feed_enclosure():
    media = json.dumps(
        {
            "images": [],
            "videos": [],
            "audio": {
                "url": "https://cdn.example.com/episode.mp3",
                "type": "audio/mpeg",
                "durationSec": 3386,
            },
        }
    )
    row = {"analysis": "", "cnbody": None, "rawbody": "", "media": media}
    view = livefeed._view(_item(cat="podcast"), row)
    assert view["kind"] == "podcast"
    assert view["audio"] == "https://cdn.example.com/episode.mp3"
    assert view["duration"] == 3386


def test_podcast_view_without_media_has_no_audio():
    row = {"analysis": "", "cnbody": None, "rawbody": "", "media": None}
    view = livefeed._view(_item(cat="podcast"), row)
    assert view["audio"] == ""
    assert view["duration"] == 0


def test_podcast_view_unwraps_a_click_tracker():
    real = "https://aod.cos.example.com/storages/episode.m4a"
    media = json.dumps(
        {
            "audio": {
                "url": f"https://jt.example.com//episode.m4a?channel=rss&jt={real}",
                "durationSec": 60,
            }
        }
    )
    row = {"analysis": "", "cnbody": None, "rawbody": "", "media": media}
    view = livefeed._view(_item(cat="podcast"), row)
    assert view["audio"] == real
    assert view["duration"] == 60


def test_source_logos_come_from_the_seed_registry():
    assert livefeed._source_logo({"sid": "e27-co-index-wp-php-feed", "source": "e27"})
    # a name match also works when the collection's id is not in the seed list
    assert livefeed._source_logo({"sid": "unknown", "source": "MIT Technology Review China"})
    assert livefeed._source_logo({"sid": "nairametrics-com-feed", "source": "Nairametrics"})
    assert livefeed._source_logo({"sid": "x-unknown", "source": "Nothing Here"}) is None


def test_board_public_items_carry_the_source_logo():
    item = livefeed._row(
        {
            "record_id": "r1", "q": None, "impact": "80", "novel": "70", "action": "60",
            "cn": "标题", "title": "Title", "why": "为什么", "summary": "摘要", "card": "",
            "points": "", "source": "e27", "category": "模型", "topics": ["AI"],
            "url": "https://example.com", "covers": None, "stype": "网页",
            "route": "RSS", "sid": "e27-co-index-wp-php-feed", "tax": None, "published": None,
            "updated_at": None,
        }
    )
    assert item and item["logo"] == "logos/sources/e27-co-index-wp-php-feed.ico"
    assert livefeed._public(item)["logo"] == "logos/sources/e27-co-index-wp-php-feed.ico"
