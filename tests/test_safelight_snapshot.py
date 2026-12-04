from __future__ import annotations

import json

from app.safelight_snapshot import CATS, MCP_TOOLS, SCHEMA, VERSION, build_snapshot
from app.site import build_site


def test_build_site_writes_safelight_snapshot(seeded_db, settings):
    build_site(seeded_db, settings)
    path = settings.site_dir / "data" / "safelight.json"
    assert path.is_file()
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["schema"] == SCHEMA
    assert data["version"] == VERSION
    assert data["generated_at"]
    assert data["snapshot_date"].count("-") == 2

    assert data["counts"]["signals"] == len(data["articles"])
    assert data["counts"]["signals"] > 0
    assert data["counts"]["channels"] >= 1
    assert data["counts"]["sources"] > 0


def test_articles_carry_the_card_contract(seeded_db, settings):
    data = build_snapshot(seeded_db, settings)
    known = {cat for cat, _ in CATS}
    assert {a["cat"] for a in data["articles"]} <= known
    assert "paper" in {a["cat"] for a in data["articles"]}

    for article in data["articles"]:
        assert article["id"]
        assert article["title"]
        assert article["source"]
        assert article["mark"]
        assert article["tone"].startswith("#")
        assert article["age"] >= 0
        assert isinstance(article["unread"], bool)
        assert article["view_type"] in {"essay", "paper", "video", "podcast", "thread", "note"}
        assert isinstance(article["ai_points"], list)


def test_channels_and_sources_are_grouped(seeded_db, settings):
    data = build_snapshot(seeded_db, settings)

    article_ids = {a["id"] for a in data["articles"]}
    for channel in data["channels"]:
        assert channel["id"]
        assert channel["label"]
        assert isinstance(channel["items"], list)
        assert len(channel["items"]) <= 200
        assert set(channel["items"]) <= article_ids

    labels = [group["cat"] for group in data["sources"]["groups"]]
    assert labels == [cat for cat, _ in CATS]
    for group in data["sources"]["groups"]:
        for item in group["items"]:
            assert item["id"]
            assert item["name"]
            assert isinstance(item["on"], bool)
            assert item["fresh"]


def test_daily_and_agent_surfaces(seeded_db, settings):
    data = build_snapshot(seeded_db, settings)
    daily = data["daily"]
    assert daily["date"]
    for key in ("hot", "keywords", "top", "stocks"):
        assert isinstance(daily[key], list)

    assert data["mcp"]["endpoint"] == "/mcp"
    assert [tool["name"] for tool in data["mcp"]["tools"]] == [tool["name"] for tool in MCP_TOOLS]
    assert data["skill"]["scopes"] == ["daily:read", "sources:read", "push:send"]


def test_snapshot_is_valid_json_without_script_breakout(seeded_db, settings):
    build_site(seeded_db, settings)
    text = (settings.site_dir / "data" / "safelight.json").read_text(encoding="utf-8")
    assert "</script" not in text.lower()


def test_sources_and_articles_carry_logos(seeded_db, settings):
    source = seeded_db.query_one("SELECT source_id, config FROM sources LIMIT 1")
    config = json.loads(source["config"] or "{}")
    config["logo"] = f"logos/sources/{source['source_id']}.png"
    seeded_db.update(
        "sources",
        {"source_id": source["source_id"]},
        {"config": json.dumps(config)},
    )

    data = build_snapshot(seeded_db, settings)
    items = [item for group in data["sources"]["groups"] for item in group["items"]]
    item = next(i for i in items if i["id"] == source["source_id"])
    assert item["logo"] == config["logo"]

    own = [a for a in data["articles"] if a.get("logo") == config["logo"]]
    assert own, "articles from that source should carry the same avatar"


def test_website_is_a_reader_page_never_a_feed():
    from app.safelight_snapshot import _website

    assert _website({"url": "https://www.36kr.com/feed"}) == "https://www.36kr.com/"
    assert _website({"url": "https://rss.arxiv.org/rss/cs.AI"}) == "https://arxiv.org/list/cs.AI"
    assert _website({"url": "https://x.com/karpathy"}) == "https://x.com/karpathy"
    assert _website({"url": "https://blog.google/technology/google-deepmind/rss/"}) == "https://blog.google/"
    assert (
        _website({"url": "https://feeds.megaphone.fm/x", "config": {"website": "https://pod.example/"}})
        == "https://pod.example/"
    )


def test_source_rows_carry_a_website(seeded_db, settings):
    data = build_snapshot(seeded_db, settings)
    items = [item for group in data["sources"]["groups"] for item in group["items"]]
    assert items
    for item in items:
        assert "website" in item
        assert "/feed" not in item["website"].rstrip("/").lower()
