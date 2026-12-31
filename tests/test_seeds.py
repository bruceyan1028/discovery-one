from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "seeds"


def _read(name: str):
    return json.loads((SEEDS / name).read_text(encoding="utf-8"))


def test_example_sources_are_complete_and_referenced():
    sources = _read("sources.demo.json")
    demo_signals = _read("data.demo.json")
    channels = _read("channels.demo.json")

    source_ids = [source["source_id"] for source in sources]
    source_id_set = set(source_ids)
    urls = [source["url"] for source in sources]

    assert 15 <= len(sources) <= 20, "the plan promises 15–20 example sources"
    assert len(source_ids) == len(source_id_set), "source ids must be unique"
    assert len(urls) == len(set(urls)), "source urls must be unique"

    allowed_types = {"rss", "jsonapi", "html_list", "sitemap", "jina", "x_api", "youtube_api", "browser"}
    for source in sources:
        assert source["name"].strip()
        assert source["url"].startswith(("http://", "https://"))
        assert source["type"] in allowed_types
        assert source["tier"].strip()
        assert source["license"].strip()
        assert "robots.txt checked" in source["notes"], "record the manual robots check"

    referenced = {row["source_id"] for row in demo_signals}
    assert referenced <= source_id_set, f"demo signals reference missing sources: {referenced - source_id_set}"

    dedicated = {
        mount["source_id"]
        for channel in channels
        for mount in channel.get("dedicated_sources", [])
    }
    assert dedicated <= source_id_set, f"channels reference missing sources: {dedicated - source_id_set}"

    for channel in channels:
        for rule in channel.get("rules", []):
            conditions = rule.get("conditions")
            specs = conditions if isinstance(conditions, list) else [conditions]
            for spec in specs:
                if isinstance(spec, dict) and spec.get("type") == "sourceId":
                    missing = set(spec.get("any") or []) - source_id_set
                    assert not missing, f"{rule['rule_id']} references missing sources: {missing}"
            missing = set(rule.get("sourceIds") or []) - source_id_set
            assert not missing, f"{rule['rule_id']} references missing sources: {missing}"


def test_full_example_profile_is_consistent():
    sources = _read("sources.full.json")
    channels = _read("channels.full.json")
    demo_signals = _read("data.full.json")

    source_ids = {source["source_id"] for source in sources}
    assert len(sources) == 146
    assert len(source_ids) == len(sources)

    referenced = {row["source_id"] for row in demo_signals}
    assert referenced <= source_ids, f"full demo signals reference missing sources: {referenced - source_ids}"

    for channel in channels:
        for mount in channel.get("dedicated_sources", []):
            assert mount["source_id"] in source_ids, f"{channel['channel_id']} missing {mount['source_id']}"
        for rule in channel.get("rules", []):
            conditions = rule.get("conditions")
            specs = conditions if isinstance(conditions, list) else [conditions]
            for spec in specs:
                if isinstance(spec, dict) and spec.get("type") == "sourceId":
                    missing = set(spec.get("any") or []) - source_ids
                    assert not missing, f"{rule['rule_id']} references missing sources: {missing}"
            missing = set(rule.get("sourceIds") or []) - source_ids
            assert not missing, f"{rule['rule_id']} references missing sources: {missing}"


def test_country_channel_owns_its_agency_and_media_sources():
    channels = {channel["channel_id"]: channel for channel in _read("channels.full.json")}
    country = channels["country"]
    mounted = {mount["source_id"] for mount in country.get("dedicated_sources", [])}
    assert {
        "astanatimes-com-feed",
        "nitda-gov-ng-feed",
        "asean-org-feed",
        "digitalnewsasia-com-rss-xml",
        "nairametrics-com-feed",
        "wamda-com-feed",
        "en-trend-az-azerbaijan",
        "tengrinews-kz-news-rss",
        "news-az-rss-xml",
        "asiaplus-news-feed",
        "maghrebemergent-news-fr-feed",
        "gazeta-uz-en-rss",
        "kz-kursiv-media-feed",
        "informburo-kz-rss-pubsubhubbub-feed-xml",
        "techsauce-co-feed",
    } <= mounted
    gate = next(rule for rule in country["rules"] if rule["rule_id"] == "country-dedicated-gate")
    # the AI-title gate exists to keep the general-interest outlet on topic;
    # the agency's own policy posts belong to the channel as they are
    assert gate["sourceIds"] == ["astanatimes-com-feed"]


def test_seed_no_signals_loads_sources_without_demo_content(db, settings, monkeypatch, capsys):
    import app.cli as cli

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["seed", "--no-signals"]) == 0
    capsys.readouterr()

    assert db.query_one("SELECT COUNT(*) AS n FROM sources")["n"] > 0
    assert db.query_one("SELECT COUNT(*) AS n FROM channels")["n"] > 0
    assert db.query_one("SELECT COUNT(*) AS n FROM signals")["n"] == 0
