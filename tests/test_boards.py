from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import assets
from app.api import create_app
from app.boards import BoardError, decorate_board, get_board, merge_board_snapshot


@pytest.fixture()
def client(settings, seeded_db):
    return TestClient(create_app(settings, database=seeded_db))


def test_real_board_payloads_are_served_with_cached_asset_urls(client, monkeypatch):
    monkeypatch.delenv("BOARD_API_BASE", raising=False)
    dashboard = client.get("/api/boards/dashboard")
    assert dashboard.status_code == 200
    payload = dashboard.json()
    assert payload["leaderboard"]["models"][0]["name"] == "Claude Fable 5.2"
    assert payload["leaderboard"]["models"][0]["logoSrc"].startswith("/api/assets/logo?domain=")
    assert payload["hfTrending"]["sections"][0]["items"][0]["logoSrc"].startswith(
        "/api/assets/logo?domain="
    )

    products = client.get("/api/products")
    assert products.status_code == 200
    assert products.json()["sourceWeek"] == "2026-W50"
    assert products.json()["products"][0]["imageSrc"].startswith("/api/assets/image?url=")

    hardware = client.get("/api/hardware")
    assert hardware.status_code == 200
    assert hardware.json()["sourceWeek"] == "2026-W51"


def test_board_decorator_keeps_source_fields_and_rejects_unknown_kind(settings, monkeypatch):
    monkeypatch.delenv("BOARD_API_BASE", raising=False)
    payload = get_board("dashboard", settings)
    first = payload["leaderboard"]["models"][0]
    assert first["logoDomain"] == "anthropic.com"
    assert first["logoSrc"].startswith("/api/assets/logo")
    with pytest.raises(BoardError, match="unknown board"):
        decorate_board("unknown", {}, settings)


def test_asset_validation_and_disk_cache(settings, monkeypatch):
    calls = 0

    def fake_download(url: str, *, timeout: int = 8):
        nonlocal calls
        assert "example.com" in url
        calls += 1
        return b"\x89PNG\r\n\x1a\nfixture", "image/png"

    monkeypatch.setattr(assets, "_download", fake_download)
    first, media = assets.get_logo("example.com", settings)
    second, again = assets.get_logo("example.com", settings)
    assert first == second
    assert media == again == "image/png"
    assert calls == 1
    assert list((settings.data_dir / "assets" / "logos").glob("*.type"))
    with pytest.raises(assets.AssetError, match="invalid logo domain"):
        assets.get_logo("localhost:8080", settings)
    with pytest.raises(assets.AssetError, match="host is not allowed"):
        assets.get_image("https://127.0.0.1/private.png", settings)


def test_shipped_logo_pack_avoids_the_network(settings, monkeypatch):
    monkeypatch.setattr(assets, "_download", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("network")))
    payload, media = assets.get_logo("anthropic.com", settings)
    assert payload
    assert media == "image/svg+xml"


def test_dashboard_coding_tab_has_scores(settings, monkeypatch):
    monkeypatch.delenv("BOARD_API_BASE", raising=False)
    payload = get_board("dashboard", settings)
    scores = {
        model["name"]: model.get("coding")
        for model in payload["leaderboard"]["models"]
    }
    assert scores["Claude Fable 5.2"] == 55.2
    assert scores["Gemini 4 Carbon"] == 53.4
    assert scores["GPT-6.3 Astra"] is None
    assert scores["GPT-6 Astra"] is None


def test_funding_events_carry_company_marks(settings, monkeypatch):
    monkeypatch.delenv("BOARD_API_BASE", raising=False)
    payload = get_board("industry", settings)
    items = payload["funding"]["items"]
    marked = [item for item in items if item.get("logoSrc")]
    assert len(marked) > len(items) * 0.8
    assert all(item["logoSrc"].startswith("/api/assets/image?url=") for item in marked)


def test_benchmark_rows_without_a_brand_do_not_borrow_the_hf_mark(settings, monkeypatch):
    monkeypatch.delenv("BOARD_API_BASE", raising=False)
    payload = get_board("industry", settings)
    row = next(
        row
        for benchmark in payload["benchmarks"]
        for row in benchmark["rows"]
        if row.get("modelId", "").startswith("ornith-ai/")
    )
    assert "logoSrc" not in row


def test_hugging_face_mark_is_the_yellow_face(settings, monkeypatch):
    monkeypatch.setattr(
        assets, "_download", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("network"))
    )
    payload, media = assets.get_logo("huggingface.co", settings)
    assert b"FFD21E" in payload
    assert media == "image/svg+xml"


def test_invalid_asset_requests_return_not_found(client):
    assert client.get("/api/assets/logo", params={"domain": "localhost"}).status_code == 404
    assert (
        client.get("/api/assets/image", params={"url": "https://127.0.0.1/private.png"}).status_code
        == 404
    )


def test_failed_upstream_section_keeps_last_good_snapshot_rows():
    previous = {
        "benchmarks": [
            {"key": "swe", "updatedAt": "2026-12-09T09:00:00+08:00", "rows": [1], "error": ""},
            {"key": "hle", "updatedAt": "2026-12-09T09:00:00+08:00", "rows": [2], "error": ""},
        ]
    }
    incoming = {
        "benchmarks": [
            {"key": "swe", "updatedAt": "2026-12-10T09:00:00+08:00", "rows": [3], "error": ""},
        ]
    }
    merged = merge_board_snapshot(previous, incoming)
    assert merged["benchmarks"][0]["rows"] == [3]
    assert merged["benchmarks"][1]["rows"] == [2]
