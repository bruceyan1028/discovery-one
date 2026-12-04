from __future__ import annotations

from app import llm, model_settings
from app.api import create_app
from app.model_settings import effective, masked, models, save
from fastapi.testclient import TestClient
from tests.conftest import make_settings


def _store(settings, key="sk-test-1234567890abcdef"):
    save(
        settings,
        {
            "provider": "deepseek",
            "base_url": "https://llm.example/v1",
            "model": "deepseek-v4",
            "api_key": key,
        },
    )


def test_save_and_mask(tmp_path):
    settings = make_settings(tmp_path)
    _store(settings)

    view = masked(settings)
    assert view["enabled"] is True
    assert view["key_set"] is True
    assert "sk-test-1234567890abcdef" not in str(view)
    assert view["key_masked"].startswith("sk-tes")

    eff = effective(settings)
    assert eff["base_url"] == "https://llm.example/v1"
    assert eff["model"] == "deepseek-v4"


def test_env_is_the_fallback(tmp_path):
    settings = make_settings(
        tmp_path,
        llm_base_url="https://env.example/v1",
        llm_model="env-model",
        llm_api_key="env-key",
    )
    eff = effective(settings)
    assert eff["model"] == "env-model"
    assert eff["api_key"] == "env-key"

    _store(settings, key="stored-key")
    eff = effective(settings)
    assert eff["model"] == "deepseek-v4"
    assert eff["api_key"] == "stored-key"


def test_models_put_the_stored_model_first(tmp_path):
    settings = make_settings(tmp_path, llm_model="a,b", llm_fallback_model="c")
    _store(settings)
    assert models(settings) == ["deepseek-v4", "a", "b", "c"]


def test_llm_uses_the_stored_config(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    _store(settings, key="stored-key")
    captured = {}

    def fake_post(url, payload, api_key, timeout=30):
        captured.update(url=url, payload=payload, key=api_key)
        return {"choices": [{"message": {"content": '{"ok": true}'}}]}

    monkeypatch.setattr(llm, "_post_json", fake_post)
    assert llm.complete_json([{"role": "user", "content": "hi"}], settings) == {"ok": True}
    assert captured["url"] == "https://llm.example/v1/chat/completions"
    assert captured["key"] == "stored-key"
    assert captured["payload"]["model"] == "deepseek-v4"


def test_api_round_trip_and_mask(tmp_path, seeded_db):
    settings = make_settings(tmp_path, admin_token="test-token")
    client = TestClient(create_app(settings, database=seeded_db))

    assert client.get("/api/settings/model").json()["key_set"] is False

    saved = client.post(
        "/api/settings/model",
        json={
            "provider": "deepseek",
            "base_url": "https://llm.example/v1",
            "model": "deepseek-v4",
            "api_key": "sk-secret-123456789",
        },
        headers={"Authorization": "Bearer test-token"},
    )
    assert saved.status_code == 200
    assert saved.json()["key_set"] is True

    view = client.get("/api/settings/model").json()
    assert view["model"] == "deepseek-v4"
    assert "sk-secret-123456789" not in str(view)

    unauthorized = client.post("/api/settings/model", json={}, headers={"Authorization": "Bearer wrong"})
    assert unauthorized.status_code == 401
