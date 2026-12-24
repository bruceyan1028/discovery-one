from __future__ import annotations

import datetime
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


def test_gate_drops_general_news_and_keeps_ai():
    # 分类是媒体类型、主题是通用词，都不再单独算 AI 相关
    stablecoin = _item(
        category="其他", topics=["监管", "其他"],
        title="亚洲稳定币需求多为美元，本币牌照难以覆盖",
    )
    assert livefeed._gate_bands(stablecoin) == (False, True)  # 有证据、无实据
    assert livefeed.gate_records([stablecoin], None) == []  # 无模型时按拦下处理

    # 标题自身带 AI 词、双证标签、论文场馆和 GitHub 发布都直接保留
    assert livefeed.gate_records(
        [_item(category="其他", topics=["监管"], title="OpenAI 发布 GPT-6.3")], None
    )
    assert livefeed.gate_records(
        [_item(category="其他", topics=["Agent"], tax_topics=["agents"])], None
    )
    assert livefeed.gate_records([_item(cat="paper", category="其他", topics=[])], None)
    assert livefeed.gate_records(
        [_item(source="GitHub Trending", topics=["AI"], title="lobehub/lobehub cli-release/v0.0.534")],
        None,
    )


def test_gate_band_asks_the_model(monkeypatch):
    livefeed._gate_cache.clear()
    jabra = _item(
        id="jabra", category="其他", topics=["AI", "产品"], tax_topics=["enterprise-adoption"],
        title="Jabra称马来西亚混合办公中58%会议时间被认为不必要",
    )
    assert livefeed.gate_records([jabra], None) == []  # 无模型：模糊带拦下

    from types import SimpleNamespace

    settings = SimpleNamespace(llm_concurrency=1)
    livefeed._gate_cache.clear()
    monkeypatch.setattr(
        "app.relevance._llm_batch", lambda items, s: {"jabra": 0.9}
    )
    assert livefeed.gate_records([jabra], settings) == [jabra]
    livefeed._gate_cache.clear()
    monkeypatch.setattr(
        "app.relevance._llm_batch", lambda items, s: {"jabra": 0.2}
    )
    assert livefeed.gate_records([jabra], settings) == []


def test_baked_cards_need_their_own_ai_evidence():
    # 历史导入的烘焙卡曾强制 relevance=0.85，合并时按标题/AI 源重新把关
    assert not livefeed._baked_card_ok({"source": "HN", "title": "Show HN：WaveformQL 波形查看器"})
    assert not livefeed._baked_card_ok({"source": "智东西", "title": "鸿蒙的梅特卡夫时刻"})
    assert livefeed._baked_card_ok({"source": "Pandaily", "title": "Xiaomi Open-Sources Robotics"})
    assert livefeed._baked_card_ok({"source": "HN", "title": "Show HN：AI Era 时间线"})
    assert livefeed._baked_card_ok({"source": "e27", "title": "任意", "dedicated": ["country"]})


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


def test_dedicated_sources_are_marked_for_their_channel():
    keys, channels = livefeed._seed_dedicated_rules()
    nitda = _item(sid="nitda-gov-ng-feed", source="NITDA", title="NITDA Launches Automated Portal")
    assert livefeed._dedicated_channels(nitda, keys, channels) == ["country"]
    # a name match works when the collection row has no source id
    astana = _item(source="The Astana Times", title="GITEX AI Kazakhstan Returns in June")
    assert livefeed._dedicated_channels(astana, keys, channels) == ["country"]
    assert livefeed._dedicated_channels(_item(sid="e27", source="e27"), keys, channels) is None


def test_country_policy_sources_are_all_dedicated():
    keys, channels = livefeed._seed_dedicated_rules()
    for sid, name in (
        ("asean-org-feed", "ASEAN"),
        ("digitalnewsasia-com-rss-xml", "Digital News Asia"),
        ("nairametrics-com-feed", "Nairametrics"),
        ("wamda-com-feed", "Wamda"),
        ("techsauce-co-feed", "TechSauce"),
    ):
        assert livefeed._dedicated_channels(
            _item(sid=sid, source=name, title="AI policy update"), keys, channels
        ) == ["country"]


def test_legacy_placeholder_rows_infer_country_source_from_title_or_url():
    keys, channels = livefeed._seed_dedicated_rules()
    legacy_title = _item(
        source="采集",
        sid="",
        title="CBN says AI, cyber security risks are raising demand for new skills in financial sector",
        cn="尼日利亚央行称AI与网络安全风险正推高金融业技能需求",
        url="",
    )
    assert livefeed._dedicated_channels(legacy_title, keys, channels) == ["country"]
    legacy_url = _item(
        source="采集",
        sid="",
        title="Young innovators across Southeast Asia and Oceania turn community challenges into technology solutions",
        url="https://www.digitalnewsasia.com/business/young-innovators-across-southeast-asia-and-oceania-turn-community-challenges-technology?utm_source=rss",
    )
    assert livefeed._dedicated_channels(legacy_url, keys, channels) == ["country"]


def test_baked_card_gets_new_dedicated_mount():
    keys, channels = livefeed._seed_dedicated_rules()
    card = _item(source="Wamda", title="The Middle East's AI policy opportunity")
    card.pop("sid", None)
    normalized = livefeed._baked_dedicated_article(card, keys, channels)
    assert normalized and normalized["dedicated"] == ["country"]


def test_requested_dev_cards_are_suppressed_from_baked_snapshot():
    card = _item(
        id="ee38e406-3e8a-4e78-b132-4293abbc93a2",
        source="Wamda",
        url="https://www.wamda.com/2026/11/ziina-raises-52-million-series-b-growing-recurring-revenue-18-fold",
    )
    assert livefeed._suppressed_article(card)
    assert livefeed._suppressed_article({
        "url": "https://www.digitalnewsasia.com/business/young-innovators-across-southeast-asia-and-oceania-turn-community-challenges-technology/?utm_source=rss",
    })


def test_dedicated_gate_keeps_off_topic_astana_stories_out():
    keys, channels = livefeed._seed_dedicated_rules()
    water = _item(sid="astanatimes-com-feed", source="The Astana Times", title="Kazakhstan Aims to Cut Water Losses")
    assert livefeed._dedicated_channels(water, keys, channels) == []
    ai = _item(sid="astanatimes-com-feed", source="The Astana Times", title="Kazakhstan Highlights AI Priorities")
    assert livefeed._dedicated_channels(ai, keys, channels) == ["country"]


def test_article_entry_carries_its_dedicated_channels():
    entry = livefeed._article_entry(_item(sid="nitda-gov-ng-feed", source="NITDA"), 0, ["country"])
    assert entry["dedicated"] == ["country"]
    assert livefeed._article_entry(_item(), 0)["dedicated"] is None


def test_channel_feeds_carry_live_dedicated_cards():
    channels = [{"id": "country", "items": ["baked-1", "baked-2", "gone"], "weekly": 2}]
    baked = [
        {"id": "baked-1", "url": "https://example.com/same", "source": "The Astana Times", "dedicated": ["country"]},
        {"id": "baked-2", "url": "https://example.com/kept", "source": "The Astana Times", "dedicated": ["country"]},
    ]
    live = [
        {"id": "live-1", "url": "https://example.com/same", "source": "The Astana Times", "dedicated": ["country"], "age": 3.0},
        {"id": "live-2", "url": "https://example.com/new", "source": "NITDA", "dedicated": ["country"], "age": 9.0},
    ]
    merged = live + [baked[1]]
    out = livefeed._carry_channels(channels, merged, baked, live)
    # the replaced baked card becomes its live id, the missing one is dropped,
    # and the newest live-only story joins the channel
    assert out[0]["items"] == ["live-1", "baked-2", "live-2"]
    # only the genuinely new story adds to the week's count
    assert out[0]["weekly"] == 3


def _record(record_id, source, sid, title, updated_at, **overrides):
    row = {
        "record_id": record_id, "q": None, "impact": "80", "novel": "70", "action": "60",
        "cn": f"{title}（中文）", "title": title, "why": "why", "summary": "summary",
        "card": "", "points": "", "source": source, "category": "模型", "topics": ["AI", "LLM"],
        "url": f"https://example.com/{record_id}", "covers": None, "stype": "网页",
        "route": "RSS", "sid": sid,
        "tax": json.dumps({"relevance": "core", "topics": ["foundation-models"]}),
        "published": None, "updated_at": updated_at,
    }
    row.update(overrides)
    return row


class _Cursor:
    def __init__(self, records):
        self.records = records
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        sql = " ".join(sql.split())
        if "MAX(updated_at)" in sql:
            self.rows = [{"m": datetime.datetime(2026, 12, 12, 10, 0)}]
        elif "table_key='条目表'" in sql:
            self.rows = list(self.records)
        else:
            self.rows = []

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class _Connection:
    def __init__(self, records):
        self.records = records

    def cursor(self):
        return _Cursor(self.records)

    def close(self):
        pass


def test_merge_keeps_channel_only_sources_off_the_public_surfaces(monkeypatch):
    updated = datetime.datetime(2026, 12, 12, 10, 0)
    records = [
        _record("n1", "NITDA", "nitda-gov-ng-feed", "NITDA Launches Automated Portal", updated),
        _record("a1", "The Astana Times", "astanatimes-com-feed", "GITEX AI Kazakhstan Returns", updated),
        _record("a2", "The Astana Times", "astanatimes-com-feed", "Kazakhstan Aims to Cut Water Losses", updated),
        _record("e1", "e27", "e27-co-index-wp-php-feed", "Model launch", updated),
    ]
    monkeypatch.setattr(livefeed, "connect", lambda: _Connection(records))
    base = {
        "schema": "discovery-one.snapshot",
        "articles": [],
        "channels": [{"id": "country", "label": "国别 AI 政策", "items": [], "weekly": 0}],
    }
    out = livefeed.merge_snapshot(base)
    arts = {article["id"]: article for article in out["articles"]}
    # the agency and the on-topic outlet story are channel-only; the off-topic
    # Astana story stays in the collection, and the shared source stays public
    assert arts["n1"]["dedicated"] == ["country"]
    assert arts["a1"]["dedicated"] == ["country"]
    assert "a2" not in arts
    assert arts["e1"]["dedicated"] is None
    assert out["channels"][0]["items"] == ["n1", "a1"]
    # the daily board carries only the shared source
    assert [item["id"] for item in out["daily"]["top"]] == ["e1"]
    assert out["daily"]["today_count"] == 1
    assert out["daily"]["source"] == "records"


def test_public_daily_identifies_a_published_brief_without_copying_full_board(monkeypatch):
    monkeypatch.setattr(livefeed, "connect", lambda: _Connection([]))
    monkeypatch.setattr(livefeed, "live_articles", lambda **kw: [])
    monkeypatch.setattr(livefeed, "market_stocks", lambda: {})
    board = {"live": True, "date": "2026-12-23", "source": "brief", "intro": "private draft metadata"}
    monkeypatch.setattr(livefeed, "daily_board", lambda **kw: board)
    for static in (False, True):
        snap = livefeed.merge_snapshot({"articles": []}, static=static)
        assert snap["daily"]["source"] == "brief"
        assert "intro" not in snap["daily"]


def test_merge_marks_historical_country_source_cards_and_carries_them(monkeypatch):
    updated = datetime.datetime(2026, 12, 12, 10, 0)
    shared = _record("e1", "e27", "e27-co-index-wp-php-feed", "OpenAI model launch", updated)
    monkeypatch.setattr(livefeed, "connect", lambda: _Connection([shared]))
    base = {
        "schema": "discovery-one.snapshot",
        "articles": [
            {
                "id": "w1",
                "title": "Wamda AI policy opportunity",
                "title_zh": "Wamda AI 政策机会",
                "summary": "AI policy summary",
                "source": "Wamda",
                "url": "https://www.wamda.com/2026/11/ai-policy-opportunity",
                "published_at": "2026-12-11 10:00",
            }
        ],
        "channels": [{"id": "country", "label": "国别 AI 政策", "items": [], "weekly": 0}],
    }
    out = livefeed.merge_snapshot(base)
    cards = {article["id"]: article for article in out["articles"]}
    assert cards["w1"]["dedicated"] == ["country"]
    assert out["channels"][0]["items"] == ["w1"]
    assert [item["id"] for item in out["daily"]["top"]] == ["e1"]


def test_daily_board_follows_the_gate(monkeypatch):
    updated = datetime.datetime(2026, 12, 12, 10, 0)
    ai = _record("ai1", "e27", "e27-co-index-wp-php-feed", "OpenAI 发布新模型", updated)
    coin = _record(
        "coin1", "e27", "e27-co-index-wp-php-feed", "亚洲稳定币需求", updated,
        topics=["监管"], tax=None,
    )
    monkeypatch.setattr(livefeed, "connect", lambda: _Connection([ai, coin]))
    board = livefeed.daily_board()
    # 词云与计数只统计过闸记录，稳定币故事不上看板
    assert board["count"] == 1
    assert [it["id"] for it in board["top"]] == ["ai1"]
    assert all(term != "监管" for term in (kw["term"] for kw in board["keywords"]))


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
    assert view["toc"][-1]["label"] == "双语正文"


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


def test_card_queries_stream_without_loading_article_bodies():
    class Stream(_Cursor):
        def execute(self, sql, params=None):
            assert livefeed.VIEW_COLS not in sql
            assert "JSON_TYPE(" in sql
            super().execute(sql, params)

        def fetchall(self):
            raise AssertionError("card queries must not buffer the window")

        def fetchall_unbuffered(self):
            return iter(self.rows)

    now = datetime.datetime(2026, 12, 23, 13)
    cur = Stream([_record("day", "Feed", "src", "New AI models", now)])
    assert livefeed._fetch(cur, now - datetime.timedelta(days=3), now)[0]["id"] == "day"
    assert livefeed._fetch_ids(cur, ["day"])[0]["id"] == "day"


def test_live_window_follows_beijing_wall_time(monkeypatch):
    captured = {}

    class _WindowCursor(_Cursor):
        def execute(self, sql, params=None):
            if "table_key='条目表'" in " ".join(sql.split()):
                captured["start"], captured["end"] = params
            super().execute(sql, params)

    class _WindowConnection(_Connection):
        def cursor(self):
            return _WindowCursor(self.records)

    monkeypatch.setattr(livefeed, "connect", lambda: _WindowConnection([]))
    livefeed.live_articles(days=3)

    expected = datetime.datetime.now(livefeed.CN_TZ).replace(tzinfo=None, microsecond=0)
    # records.updated_at is Beijing wall time; a UTC container clock would put
    # the window eight hours behind and drop the morning's collected batch
    assert captured["end"].tzinfo is None
    assert 0 < (captured["end"] - expected).total_seconds() <= 61
    assert captured["end"] - captured["start"] == datetime.timedelta(days=3)


def test_merge_recomputes_baked_ages_from_published_at(monkeypatch):
    monkeypatch.setattr(livefeed, "connect", lambda: _Connection([]))
    published = (datetime.datetime.now(livefeed.CN_TZ) - datetime.timedelta(hours=30)).strftime(
        "%Y-%m-%d %H:%M"
    )
    base = {
        "articles": [
            {
                "id": "baked", "url": "https://example.com/baked", "age": 1.0,
                "published_at": published, "title": "old AI story", "source": "HN",
            },
            {
                "id": "unstamped", "url": "https://example.com/unstamped", "age": 2.0,
                "title": "unknown AI story", "source": "HN",
            },
        ],
        "channels": [],
    }
    out = livefeed.merge_snapshot(base)
    ages = {article["id"]: article["age"] for article in out["articles"]}
    # a baked card's frozen age is replaced by its real distance from now
    assert 29.5 <= ages["baked"] <= 30.5
    # without a publish time the old age is the only information left
    assert ages["unstamped"] == 2.0


def test_shared_live_archive_uses_both_titles_and_preserves_exclusions():
    _, rules = livefeed._seed_dedicated_rules()
    shared = _item(title="New release", cn="DeepSeek 上线机器人 AI 智能体")
    matches = livefeed._shared_channels(shared, rules)
    assert {"deepseek", "agents", "embodied"} <= set(matches)
    assert livefeed._shared_channels(_item(title="DeepSeek hiring"), rules) == []
    assert "jensen" in livefeed._shared_channels(_item(title="Jensen Huang on AI"), rules)
    assert "funding" in livefeed._shared_channels(_item(cn="AI 公司获得新一轮融资"), rules)


def test_archive_includes_overflow_without_hiding_shared_platform_records():
    now = datetime.datetime.now(livefeed.CN_TZ)
    records = [_record(str(i), "Wire", "wire", "DeepSeek AI release", now,
                       published=str(int((now.timestamp() - i * 86400) * 1000))) for i in range(4)]
    cards = livefeed.live_articles(per_cat=1, conn=_Connection(records))
    assert [c["id"] for c in cards if not c.get("channelOnly")] == ["0"]
    assert all("deepseek" in c["channelIds"] and not c["dedicated"] for c in cards)
    channels = [{"id": "deepseek", "items": [], "weekly": 999}]
    view = livefeed._carry_channels(channels, cards, [], cards)
    assert view[0]["items"] == ["0", "1", "2", "3"]
    assert view[0]["weekly"] == 4


def test_new_story_displaces_oldest_even_when_archive_is_full():
    old = [{"id": str(i), "age": 240 + i} for i in range(200)]
    new = [{"id": "today", "age": 0.5, "url": "https://example.org/now", "channelIds": ["agents"]},
           {"id": "duplicate", "age": 5, "url": "https://example.org/now", "channelIds": ["agents"]}]
    previous = [{"id": "agents", "items": [a["id"] for a in old], "weekly": 70}]
    updated = livefeed._carry_channels(previous, new + old, old, new)[0]
    assert updated["items"][0] == "today" and updated["items"][-1] == "198"
    assert updated["weekly"] == 1 and len(updated["items"]) == 200
    assert livefeed._carry_channels([updated], new + old, old, new)[0] == updated


def test_channel_cutoff_does_not_drift_as_display_ages_round_together(monkeypatch):
    monkeypatch.setattr(livefeed, "CHANNEL_LIMIT", 3)
    channel = [{"id": "agents", "items": []}]
    cards = [
        {"id": key, "age": 12.4, "published_at": "2026-12-23 " + clock, "channelIds": ["agents"]}
        for key, clock in [("old", "16:23"), ("later", "16:26"), ("a", "16:27"), ("b", "16:27")]
    ]
    first = livefeed._carry_channels(channel, cards, [], cards)
    assert set(first[0]["items"][:2]) == {"a", "b"}
    assert first[0]["items"][-1] == "later"
    cards[0]["age"] = 12.5
    cards.reverse()
    assert livefeed._carry_channels(channel, cards, [], cards) == first


def test_archive_backfills_after_restart_and_survives_temporary_failure(monkeypatch):
    now = datetime.datetime.now(livefeed.CN_TZ)
    rows = [_record(str(i), "Wire", "wire", "DeepSeek AI release", now,
                    published=str(int((now.timestamp() - i * 86400) * 1000))) for i in (4, 20, 32)]
    rows += [_record("excluded", "Wire", "wire", "DeepSeek hiring for AI", now)]
    keys, channels = livefeed._seed_dedicated_rules()
    archive = livefeed.ChannelArchive()
    result = archive.read(_Connection(rows), keys, channels, 3)
    assert {r["id"] for r in result} == {"4", "20"}
    assert all("deepseek" in r["channelIds"] and r["channelOnly"] for r in result)
    archive.next_check = 0
    assert archive.read(None, keys, channels, 3) == result


def test_failed_recent_read_never_replaces_good_channels_with_only_older_cards(monkeypatch):
    class Broken(_Connection):
        def cursor(self):
            raise OSError("transient failure")
    monkeypatch.setattr(livefeed, "connect", lambda: Broken([]))
    archive = livefeed.ChannelArchive()
    archive.cards = [{"id": "old", "url": "https://example.org/old", "age": 144, "channelIds": ["agents"]}]
    base = {"channels": [{"id": "agents", "items": ["old"]}], "articles": archive.cards}
    assert livefeed.merge_snapshot(base, archive=archive) is None
    assert archive.cards[0]["id"] == "old"
