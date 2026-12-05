from __future__ import annotations

from fastapi.testclient import TestClient

from app import dependencies
from app.api import create_app
from tests.conftest import make_settings

AUTH = {"Authorization": "Bearer test-token"}


def test_masks_secrets_and_keeps_them_on_empty_save(tmp_path, seeded_db):
    settings = make_settings(tmp_path, admin_token="test-token")
    client = TestClient(create_app(settings, database=seeded_db))

    view = client.get("/api/settings/dependencies")
    assert view.status_code == 200
    keys = [item["key"] for group in view.json()["groups"] for item in group["items"]]
    for key in ("jina_api_key", "x_bearer_token", "youtube_api_key", "stock_api_base"):
        assert key in keys

    saved = client.post(
        "/api/settings/dependencies",
        json={"values": {"jina_api_key": "jina-secret-123456", "x_bearer_token": "tok-abcdef-999", "stock_api_base": "https://qt.gtimg.cn"}},
        headers=AUTH,
    )
    assert saved.status_code == 200
    items = {item["key"]: item for group in saved.json()["groups"] for item in group["items"]}
    assert items["jina_api_key"]["set"] is True
    assert "jina-secret-123456" not in str(items["jina_api_key"])
    assert items["stock_api_base"]["value"] == "https://qt.gtimg.cn"

    client.post("/api/settings/dependencies", json={"values": {"jina_api_key": ""}}, headers=AUTH)
    stored = dependencies.load(settings)
    assert stored["jina_api_key"] == "jina-secret-123456"

    assert client.post("/api/settings/dependencies", json={"values": {"x_bearer_token": "x"}}).status_code == 401


def test_saved_values_overlay_the_environment(tmp_path, seeded_db):
    settings = make_settings(tmp_path, admin_token="test-token")
    client = TestClient(create_app(settings, database=seeded_db))
    client.post(
        "/api/settings/dependencies",
        json={"values": {"youtube_api_key": "yt-1234567890", "x_api_base": "https://gw.example.test/2"}},
        headers=AUTH,
    )
    overlaid = dependencies.apply(settings)
    assert overlaid.youtube_api_key == "yt-1234567890"
    assert overlaid.x_api_base == "https://gw.example.test/2"
    # unknown keys are ignored
    dependencies.save(settings, {"nope": "1"})
    assert "nope" not in dependencies.load(settings)
