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
    models = payload["leaderboard"]["models"]
    assert len(models) == 12
    assert models == sorted(models, key=lambda row: row["intelligence"], reverse=True)
    assert payload["leaderboard"]["models"][0]["logoSrc"].startswith("/api/assets/logo?domain=")
    assert payload["hfTrending"]["sections"][0]["items"][0]["logoSrc"].startswith(
        "/api/assets/logo?domain="
    )

    products = client.get("/api/products")
    assert products.status_code == 200
    assert products.json()["sourceWeek"] == "2026-W51"
    assert len(products.json()["products"]) == 21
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
    assert scores["GPT-6.3 Astra"] == 57.3
    assert scores["Claude Opus 5.6"] == 62.1
    models = payload["leaderboard"]["models"]
    assert all(row["coding"] > 0 for row in models)
    for metric in ("speed", "price", "latency"):
        assert [row["name"] for row in models if row[metric] is None] == ["Muse Wonder Full"]
    source = {**next(m for m in models if m["name"] == "Claude Fable 5.2"),
              "coding": 0, "speed": 32, "latency": None}
    source.pop("metricDates", None)
    variant = {**source, "id": "different"}
    legacy = {"id": "2f339a97-9a0d-499a-9cb5-e0db665bfa25",
              "url": "https://artificialanalysis.ai/models/gpt-6-astra"}
    rows = decorate_board("dashboard", {"leaderboard": {"models": [source, variant, legacy]}}, settings)
    filled, unmatched, previous = rows["leaderboard"]["models"]
    assert previous["coding"] == 50.7
    assert filled["coding"] == 0 and filled["speed"] == 32 and filled["latency"] > 0
    assert filled["metricDates"] == {"latency": "2026-12-24"}
    assert previous["metricDates"]["latency"] == "2026-12-23"
    assert unmatched["latency"] is None and "metricDates" not in unmatched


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


def test_partial_leaderboard_preserves_only_matching_metrics_and_their_observation_dates():
    identity = {"id": "v1", "name": "One", "url": "https://example.org/models/one"}
    old = {
        "updatedAt": "2026-12-21T06:00:00+08:00",
        "models": [
            {**identity, "speed": 22, "coding": 72.3, "latency": 0, "price": 2,
             "metricDates": {"coding": "2026-12-19"}},
            {"id": "out", "name": "Dropped", "url": "https://example.org/models/dropped"},
        ],
    }
    new = {
        "updatedAt": "2026-12-22T08:15:00+08:00",
        "models": [
            {**identity, "id": "v2", "coding": None},
            {**identity, "url": "https://example.org/models/another", "coding": None},
            {**identity, "intelligence": 80, "speed": 24, "price": 0, "coding": None},
        ],
    }
    result = merge_board_snapshot(old, new)
    variant, different, model = result["models"]
    assert [variant, different] == new["models"][:2]
    assert model == {
        **identity, "intelligence": 80, "speed": 24, "price": 0, "coding": 72.3, "latency": 0,
        "metricDates": {"coding": "2026-12-19", "latency": "2026-12-21"},
    }
    assert new["models"][-1]["coding"] is None and old["models"][0]["speed"] == 22
    again = merge_board_snapshot(result, {**new, "updatedAt": "2026-12-23"})
    assert again["models"] == result["models"]
    recovered = {**identity, "coding": 74, "speed": 27, "latency": 0.2, "price": 2, "intelligence": 84}
    assert merge_board_snapshot(again, {"updatedAt": "2026-12-24", "models": [recovered]})["models"] == [
        recovered
    ]


def test_unverified_model_measurements_are_not_carried_over():
    row = {"name": "One", "id": "r1", "url": "https://example.org/one"}
    new = {"updatedAt": "2026-12-22", "models": [row]}
    for old in [
        {**row, "price": -1, "speed": float("nan"), "latency": False, "coding": "n/a"},
        {**row, "id": "", "coding": 99},
        {**row, "url": "", "coding": 99},
    ]:
        assert merge_board_snapshot({"updatedAt": "2026-12-21", "models": [old]}, new) == new
    assert merge_board_snapshot({"models": [{**row, "coding": 99}]}, new) == new
