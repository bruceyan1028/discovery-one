from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.brief import build_daily, build_weekly
from app.db import parse_db_url
from app.schedule import CronError, next_run, validate_cron
from app.site import build_site
from app.web import create_web_app


def test_sqlite_url_relative_and_absolute(tmp_path):
    backend, options = parse_db_url("sqlite:///data/x.db")
    assert backend == "sqlite"
    assert options["path"].is_absolute()
    assert str(options["path"]).endswith("/data/x.db")

    backend, options = parse_db_url(f"sqlite:///{tmp_path}/abs.db")
    assert backend == "sqlite"
    assert options["path"] == tmp_path / "abs.db"


def test_mysql_url():
    backend, options = parse_db_url("mysql://user:p%40ss@db.example:3307/discovery")
    assert backend == "mysql"
    assert options["host"] == "db.example"
    assert options["port"] == 3307
    assert options["user"] == "user"
    assert options["password"] == "p@ss"
    assert options["database"] == "discovery"


def test_cron_validation_and_next_run():
    fields = validate_cron("0 8 * * *")
    assert fields[0] == "0"
    with pytest.raises(CronError):
        validate_cron("0 8 *")
    tz = ZoneInfo("Asia/Shanghai")
    upcoming = next_run("0 8 * * *", "Asia/Shanghai", now=datetime(2026, 11, 24, 9, 0, tzinfo=tz))
    assert upcoming == datetime(2026, 11, 25, 8, 0, tzinfo=tz)
    sunday = next_run("0 8 * * 7", "Asia/Shanghai", now=datetime(2026, 11, 24, 9, 0, tzinfo=tz))
    assert sunday == datetime(2026, 11, 29, 8, 0, tzinfo=tz)


def test_brief_and_site_are_generated(seeded_db, settings):
    settings.ensure_dirs()
    daily = build_daily(seeded_db, settings)
    weekly = build_weekly(seeded_db, settings)
    assert daily["signals"] > 0
    assert weekly["signals"] > 0

    summary = build_site(seeded_db, settings)
    assert summary["channels"] == 3
    index = (settings.site_dir / "index.html").read_text(encoding="utf-8")
    assert "Discovery One" in index
    assert "AI 法律与合规" in index
    assert (settings.site_dir / "channels" / "legal.html").is_file()
    assert (settings.site_dir / "signals" / "demo-003.html").is_file()
    assert (settings.site_dir / "briefs" / "index.html").is_file()
    assert (settings.site_dir / "api.html").is_file()
    feed = (settings.site_dir / "feed.xml").read_text(encoding="utf-8")
    assert "<rss" in feed and "demo" not in feed.split("<item>")[0]

    markdown = (settings.site_dir / "briefs" / f"daily-{daily['day']}.md").read_text(encoding="utf-8")
    assert "AI 法律与合规" in markdown
    assert daily["day"] in markdown

    client = TestClient(create_web_app(settings))
    assert client.get("/").status_code == 200
    assert client.get("/channels/legal.html").status_code == 200
    assert client.get("/signals/demo-003.html").status_code == 200
    assert client.get("/healthz").json()["status"] == "ok"
