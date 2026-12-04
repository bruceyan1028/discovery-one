from __future__ import annotations

from fastapi.testclient import TestClient

from app.admin_token import load_or_create, token_path
from app.api import create_app
from tests.conftest import make_settings


def test_token_is_generated_once(tmp_path):
    settings = make_settings(tmp_path, demo_mode=True, admin_token="")
    token = load_or_create(settings)
    assert token
    assert token_path(settings).is_file()
    assert token_path(settings).read_text(encoding="utf-8").strip() == token
    assert load_or_create(settings) == token


def test_api_enables_admin_in_demo_mode(tmp_path, seeded_db):
    settings = make_settings(tmp_path, demo_mode=True, admin_token="")
    client = TestClient(create_app(settings, database=seeded_db))
    assert client.get("/api/health").json()["admin_enabled"] is True

    token = token_path(settings).read_text(encoding="utf-8").strip()
    saved = client.post(
        "/api/settings/model",
        json={"provider": "demo", "base_url": "", "model": ""},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert saved.status_code == 200
