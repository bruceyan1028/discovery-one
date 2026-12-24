from __future__ import annotations

from pathlib import Path

import pytest

from app.channels import recompute_channels
from app.config import ROOT, Settings
from app.db import init_database
from app.pipeline.seed import seed_demo


def make_settings(tmp_path: Path, **overrides) -> Settings:
    values = dict(
        root=ROOT,
        db_url=f"sqlite:///{tmp_path}/test.db",
        demo_mode=False,
        admin_token="test-token",
        llm_base_url="",
        llm_api_key="",
        llm_model="",
        feishu_app_id="",
        feishu_app_secret="",
        feishu_chat_id="",
        site_dir=tmp_path / "site",
        data_dir=tmp_path / "data",
        google_translate=False,
        sources_file=ROOT / "seeds" / "sources.demo.json",
        channels_file=ROOT / "seeds" / "channels.demo.json",
        data_file=ROOT / "seeds" / "data.demo.json",
        jina_base_url="https://r.jina.ai",
        jina_api_key="",
        jina_timeout=30,
        x_api_base="https://api.x.com/2",
        x_bearer_token="",
        x_timeout=20,
        youtube_api_base="https://www.googleapis.com/youtube/v3",
        youtube_api_key="",
        youtube_timeout=20,
        browser_timeout_ms=20000,
        browser_wait_ms=2500,
        browser_headless=True,
        browser_executable_path="",
        tz="Asia/Shanghai",
        daily_cron="0 8 * * *",
        fetch_timeout=5,
        fetch_max_bytes=512 * 1024,
        fetch_max_redirects=3,
        fetch_user_agent="DiscoveryOneBot/0.1 (+https://example.invalid/discovery-one)",
        fetch_allowed_ports=(80, 443),
    )
    values.update(overrides)
    return Settings(**values)


@pytest.fixture(autouse=True)
def private_delivery_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("D1_DELIVERY_DIR", str(tmp_path / "private"))


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture()
def db(settings: Settings):
    return init_database(settings)


@pytest.fixture()
def seeded_db(db, settings: Settings):
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    recompute_channels(db)
    return db
