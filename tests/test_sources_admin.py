from __future__ import annotations

import json

import pytest

from app.sources_admin import SourceAdminError, apply_sources, health_report, import_opml, load_rows


def _row(**overrides):
    row = {
        "source_id": "example-feed",
        "name": "Example Feed",
        "type": "rss",
        "url": "https://example.com/feed.xml",
        "tier": "community",
        "enabled": True,
        "config": {"content_type": "article", "max_items": 10},
    }
    row.update(overrides)
    return row


def test_apply_dry_run_and_apply(tmp_path, db):
    path = tmp_path / "sources.json"
    path.write_text(json.dumps([_row()]), encoding="utf-8")
    plan = apply_sources(db, load_rows(path), dry_run=True)
    assert plan["dry_run"] is True
    assert plan["added"] == 1
    assert db.query_one("SELECT source_id FROM sources WHERE source_id='example-feed'") is None

    result = apply_sources(db, load_rows(path), dry_run=False)
    assert result["added"] == 1
    stored = db.query_one("SELECT name, enabled, config FROM sources WHERE source_id='example-feed'")
    assert stored["name"] == "Example Feed"
    assert stored["enabled"] == 1
    assert json.loads(stored["config"])["max_items"] == 10


def test_apply_keep_enabled_and_prune(tmp_path, db):
    path = tmp_path / "sources.json"
    path.write_text(json.dumps([_row(enabled=False)]), encoding="utf-8")
    apply_sources(db, load_rows(path), dry_run=False)
    db.update("sources", {"source_id": "example-feed"}, {"enabled": 1})

    path.write_text(json.dumps([_row(name="Changed", enabled=False)]), encoding="utf-8")
    result = apply_sources(db, load_rows(path), dry_run=False, keep_enabled=True)
    assert result["updated"] == 1
    stored = db.query_one("SELECT name, enabled FROM sources WHERE source_id='example-feed'")
    assert stored["name"] == "Changed"
    assert stored["enabled"] == 1

    path.write_text(json.dumps([]), encoding="utf-8")
    result = apply_sources(db, load_rows(path), dry_run=False, prune=True)
    assert result["disabled_missing"] == 1
    stored = db.query_one("SELECT enabled FROM sources WHERE source_id='example-feed'")
    assert stored["enabled"] == 0


def test_apply_rejects_invalid_rows(tmp_path, db):
    path = tmp_path / "sources.json"
    path.write_text(json.dumps([_row(source_id="Bad ID")]), encoding="utf-8")
    with pytest.raises(SourceAdminError):
        apply_sources(db, load_rows(path), dry_run=True)


def test_opml_import(tmp_path):
    opml = tmp_path / "feeds.opml"
    opml.write_text(
        """<?xml version="1.0"?><opml version="2.0"><body>
        <outline text="Example" title="Example Blog" xmlUrl="https://example.com/feed" htmlUrl="https://example.com/"/>
        <outline text="Duplicate" xmlUrl="https://example.com/feed"/>
        <outline text="Second" xmlUrl="https://second.example/rss.xml"/>
        </body></opml>""",
        encoding="utf-8",
    )
    out = tmp_path / "sources.json"
    result = import_opml(opml, out)
    assert result["imported"] == 2
    rows = load_rows(out)
    assert rows[0]["name"] == "Example Blog"
    assert rows[0]["config"]["website"] == "https://example.com/"
    assert rows[1]["source_id"].startswith("second-example-rss")


def test_health_report(db):
    db.insert(
        "sources",
        {
            "source_id": "failed-feed",
            "name": "Failed",
            "type": "rss",
            "url": "https://example.com/feed",
            "tier": "community",
            "enabled": 1,
            "license": "",
            "notes": "",
            "config": "{}",
            "last_fetched_at": 1,
            "last_status": "error",
            "last_error": "HTTP 403",
            "created_at": 1,
            "updated_at": 1,
        },
    )
    report = health_report(db, fail_only=True)
    assert report["failed"] == 1
    assert report["items"][0]["source_id"] == "failed-feed"
