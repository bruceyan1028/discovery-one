from __future__ import annotations

import json

from app.snapshot import CATS, build_snapshot, mcp_tools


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
    assert [tool["name"] for tool in data["mcp"]["tools"]] == [tool["name"] for tool in mcp_tools()]
    assert data["skill"]["scopes"] == ["daily:read", "sources:read", "push:send"]


def test_snapshot_is_valid_json_without_script_breakout(seeded_db, settings):
    text = json.dumps(build_snapshot(seeded_db, settings), ensure_ascii=False)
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
    from app.snapshot import _website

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


def test_write_snapshot_writes_the_canonical_document(seeded_db, settings, tmp_path):
    from app.snapshot import write_snapshot

    result = write_snapshot(seeded_db, settings)
    canonical = settings.site_dir / "data" / "discovery-one.json"
    assert canonical.is_file()
    assert result["path"] == str(canonical)
    assert result["articles"] > 0

    text = canonical.read_text(encoding="utf-8")
    assert "</script" not in text.lower()
    data = json.loads(text)
    assert data["schema"] == "discovery-one.snapshot"
    assert data["snapshot_date"] == result["snapshot_date"]
    assert len(data["articles"]) == result["articles"]


def test_write_snapshot_also_feeds_a_standalone_app_build(seeded_db, settings):
    from app.snapshot import write_snapshot

    app_dir = settings.site_dir / "app"
    app_dir.mkdir(parents=True)
    (app_dir / "index.html").write_text("<html></html>", encoding="utf-8")

    result = write_snapshot(seeded_db, settings)
    served = app_dir / "data" / "discovery-one.json"
    assert served.is_file()
    assert (settings.site_dir / "data" / "discovery-one.json").is_file()
    assert result["path"] == str(served)
    assert json.loads(served.read_text(encoding="utf-8"))["schema"] == "discovery-one.snapshot"


def test_export_command_writes_the_snapshot(seeded_db, settings, monkeypatch, capsys):
    import app.cli as cli

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["export"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["articles"] > 0
    assert (settings.site_dir / "data" / "discovery-one.json").is_file()


def test_daily_drops_entries_missing_from_the_board(seeded_db, settings):
    from app.snapshot import build_snapshot

    first = build_snapshot(seeded_db, settings)
    keep = first["articles"][0]["id"]
    seeded_db.insert(
        "briefs",
        {
            "brief_id": "audit-brief",
            "kind": "daily",
            "day": "2099-01-01",
            "title": "audit",
            "markdown": "",
            "html_path": None,
            "created_at": 1,
            "payload": json.dumps(
                {
                    "date": "2099-01-01",
                    "hot": [{"id": keep, "heat": 1.0}, {"id": "missing-signal", "heat": 2.0}],
                    "keywords": [],
                    "top": [
                        {"id": keep, "score": 9, "why": "", "sources": []},
                        {"id": "missing-signal", "score": 8, "why": "", "sources": []},
                    ],
                    "stocks": [],
                }
            ),
        },
    )

    data = build_snapshot(seeded_db, settings)
    assert [item["id"] for item in data["daily"]["hot"]] == [keep]
    assert [item["id"] for item in data["daily"]["top"]] == [keep]


def test_dedicated_sources_become_channel_only_articles(seeded_db, settings):
    from app.channels import recompute_channels
    from app.snapshot import build_snapshot

    source_id = seeded_db.query_one("SELECT source_id FROM signals LIMIT 1")["source_id"]
    seeded_db.insert(
        "channels",
        {
            "channel_id": "audit-legacy",
            "name": "Audit Channel",
            "description": "",
            "status": "active",
            "regions": "",
            "created_at": 0,
            "updated_at": 0,
        },
    )
    seeded_db.insert(
        "channel_sources",
        {"channel_id": "audit-legacy", "source_id": source_id, "note": ""},
    )
    # a dedicated source bypasses the relevance gate: its channel rules decide
    seeded_db.execute("UPDATE signals SET relevance=0.0 WHERE source_id=?", (source_id,))
    recompute_channels(seeded_db)

    data = build_snapshot(seeded_db, settings)
    own = [a for a in data["articles"] if a["dedicated"] == ["audit-legacy"]]
    assert own, "dedicated stories stay in the snapshot for the channel view"
    assert all(a["source"] for a in own)
    others = [a for a in data["articles"] if a["dedicated"] == []]
    assert others, "shared sources keep the empty dedicated list"

    channel = next(c for c in data["channels"] if c["id"] == "audit-legacy")
    assert set(a["id"] for a in own) <= set(channel["items"])


def test_daily_payload_skips_dedicated_stories(seeded_db, settings):
    from app.channels import recompute_channels
    from app.snapshot import build_snapshot

    source_id = seeded_db.query_one("SELECT source_id FROM signals LIMIT 1")["source_id"]
    seeded_db.insert(
        "channels",
        {
            "channel_id": "audit-legacy",
            "name": "Audit Channel",
            "description": "",
            "status": "active",
            "regions": "",
            "created_at": 0,
            "updated_at": 0,
        },
    )
    seeded_db.insert(
        "channel_sources",
        {"channel_id": "audit-legacy", "source_id": source_id, "note": ""},
    )
    recompute_channels(seeded_db)

    first = build_snapshot(seeded_db, settings)
    dedicated_id = next(a["id"] for a in first["articles"] if a["dedicated"] == ["audit-legacy"])
    general_id = next(a["id"] for a in first["articles"] if a["dedicated"] == [])

    seeded_db.insert(
        "briefs",
        {
            "brief_id": "audit-brief-2",
            "kind": "daily",
            "day": "2099-01-02",
            "title": "audit",
            "markdown": "",
            "html_path": None,
            "created_at": 1,
            "payload": json.dumps(
                {
                    "date": "2099-01-02",
                    "hot": [{"id": dedicated_id, "heat": 9.0}, {"id": general_id, "heat": 1.0}],
                    "keywords": [],
                    "top": [
                        {"id": dedicated_id, "score": 99, "why": "", "sources": []},
                        {"id": general_id, "score": 80, "why": "", "sources": []},
                    ],
                    "stocks": [],
                }
            ),
        },
    )

    data = build_snapshot(seeded_db, settings)
    assert [item["id"] for item in data["daily"]["hot"]] == [general_id]
    assert [item["id"] for item in data["daily"]["top"]] == [general_id]


def test_archived_stories_survive_platform_limits_in_publication_order(seeded_db, settings):
    # A recompute gives every match the same timestamp. Deliberately reverse
    # ingestion order to ensure it cannot determine which stories are visible.
    seeded_db.execute("UPDATE channel_entries SET matched_at=1")
    full = build_snapshot(seeded_db, settings)
    narrow = build_snapshot(seeded_db, settings, per_cat=1)
    assert narrow["channels"] == full["channels"]
    cards = {row["id"]: row for row in narrow["articles"]}
    assert any(row.get("channelOnly") for row in cards.values())
    for channel in narrow["channels"]:
        stamps = [cards[rid]["published_at"] for rid in channel["items"]]
        assert stamps == sorted(stamps, reverse=True)
        assert channel["weekly"] <= len(stamps)
    for item in narrow["daily"]["top"] + narrow["daily"]["hot"]:
        assert not cards[item["id"]].get("channelOnly")
