from __future__ import annotations

import json

from app.pipeline.seed import seed_sources
from app.site import build_site


def test_source_manager_page_is_generated(seeded_db, settings):
    result = build_site(seeded_db, settings)
    site = settings.site_dir

    page = (site / "sources.html").read_text(encoding="utf-8")
    assert "信源工作台" in page
    assert "__SOURCES_JSON__" not in page
    assert "assets/source-manager.js" in page
    assert "assets/source-manager.css" in page
    assert (site / "assets" / "source-manager.js").is_file()
    assert (site / "assets" / "source-manager.css").is_file()

    snapshot = json.loads((site / "sources.json").read_text(encoding="utf-8"))
    assert snapshot["version"] == 1
    assert snapshot["sources_file"].endswith("seeds/sources.demo.json")
    assert len(snapshot["sources"]) == 20
    assert all("config" in source for source in snapshot["sources"])
    assert any(source["config"] for source in snapshot["sources"])

    assert 'href="sources.html"' in (site / "index.html").read_text(encoding="utf-8")
    assert result["pages"] >= 4


def test_seed_honors_disabled_source(tmp_path, db):
    path = tmp_path / "sources.json"
    path.write_text(
        json.dumps(
            [
                {
                    "source_id": "example-disabled",
                    "name": "Example",
                    "type": "rss",
                    "url": "https://example.com/feed",
                    "tier": "community",
                    "enabled": False,
                    "config": {"content_type": "article", "max_items": 5},
                }
            ]
        ),
        encoding="utf-8",
    )
    seed_sources(db, path=path)
    row = db.query_one("SELECT enabled, config FROM sources WHERE source_id='example-disabled'")
    assert row["enabled"] == 0
    assert json.loads(row["config"])["max_items"] == 5


def test_seed_updates_metadata_but_keeps_enabled(tmp_path, db):
    path = tmp_path / "sources.json"
    base = {
        "source_id": "example-meta",
        "name": "Example",
        "type": "rss",
        "url": "https://example.com/feed",
        "tier": "community",
        "enabled": False,
        "config": {"content_type": "article", "max_items": 5, "website": "https://example.com/"},
    }
    path.write_text(json.dumps([base]), encoding="utf-8")
    seed_sources(db, path=path)

    updated = dict(base, name="Example Updated", config=dict(base["config"], max_items=9))
    path.write_text(json.dumps([updated]), encoding="utf-8")
    seed_sources(db, path=path)

    row = db.query_one("SELECT name, enabled, config FROM sources WHERE source_id='example-meta'")
    assert row["name"] == "Example Updated"
    assert row["enabled"] == 0
    config = json.loads(row["config"])
    assert config["max_items"] == 9
    assert config["website"] == "https://example.com/"



def test_channel_studio_page_is_generated(seeded_db, settings):
    build_site(seeded_db, settings)
    site = settings.site_dir
    page = (site / "channels.html").read_text(encoding="utf-8")
    assert "频道规则工作台" in page
    assert "__CHANNELS_JSON__" not in page
    assert "assets/channel-studio.js" in page
    assert (site / "assets" / "channel-studio.js").is_file()
    snapshot = json.loads((site / "channels.json").read_text(encoding="utf-8"))
    assert len(snapshot["channels"]) == 3
    assert len(snapshot["signals"]) == 20
    assert snapshot["channels"][0]["rules"]
    assert "channels.html" in (site / "index.html").read_text(encoding="utf-8")
