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
