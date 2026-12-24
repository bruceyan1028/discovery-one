"""The workbench and account API run on separate routes in dev."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import assets, board_feed, livefeed, stocks
from app.api import create_app
from app.boards import merge_board_snapshot


@pytest.fixture
def client(settings, seeded_db, monkeypatch):
    monkeypatch.setattr(livefeed, "connect", lambda: None)
    return TestClient(create_app(settings, database=seeded_db))


def test_packaged_board_images_are_complete():
    # An HTTP 200 and a valid image header can still hide a truncated file.
    for name, (path, media) in board_feed.media_files().items():
        if media == "image/svg+xml":
            assert ET.parse(path).getroot().tag.rsplit("}", 1)[-1] == "svg", name
            continue
        if media == "image/avif" and ".avif" not in Image.registered_extensions():
            continue  # Older Pillow builds can lack a system AVIF codec.
        try:
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                image.load()
        except (OSError, ValueError, SyntaxError) as exc:
            pytest.fail(f"Invalid board image {name}: {exc}")


def test_workbench_serves_all_local_images_without_an_api_or_network(client, monkeypatch):
    monkeypatch.setattr(assets, "_download", lambda *a, **kw: pytest.fail("must not fetch"))
    images = set()

    def check(row):
        src = row.get("avatarSrc") or row.get("logoSrc") or row.get("imageSrc")
        assert src and src.startswith("./data/boards/media/"), row.get("name") or row.get("company")
        images.add(src)

    for kind in ("dashboard", "industry", "software", "hardware"):
        response = client.get(f"/data/live-boards/{kind}.json")
        assert response.status_code == 200
        assert response.headers["x-board-source"] == "snapshot"
        assert b"/api/" not in response.content
        board = response.json()
        if kind == "dashboard":
            root = board["leaderboard"]
            assert any(item.get("coding") for item in root["models"])
            for group in [root, *root["buckets"]]:
                for model in group["models"]:
                    check(model)
            for section in board["hfTrending"]["sections"]:
                for item in section["items"]:
                    check(item)
        elif kind == "industry":
            assert "marketHistory" not in board and "hfAvatars" not in board
            for group in board["benchmarks"] + board["github"]["periods"]:
                for row in group["rows"]:
                    check(row)
            for group in board["hfNew"]["periods"]:
                for period in group["periods"]:
                    for row in period["items"]:
                        check(row)
            for item in board["funding"]["items"]:
                check(item)
        else:
            for product in board["products"]:
                check(product)
    assert len(images) > 400
    for image in images:
        asset = board_feed.media_files()[image.split("/")[-1]]
        assert asset[0].stat().st_size and asset[1].startswith("image/")
    hashed = next(Path(s).name for s in images if len(Path(s).stem) == 64)
    for image in ("anthropic.com.svg", hashed):
        result = client.get(f"/app/data/boards/media/{image}")
        assert result.status_code == 200 and result.headers["content-type"].startswith("image/")
        assert result.headers["x-content-type-options"] == "nosniff"
    assert client.get("/data/boards/media/private.txt").status_code == 404
    assert client.get("/data/live-boards/private.json").status_code == 404


def test_gallery_serves_large_images_without_buffering_entire_files(client, monkeypatch):
    files = board_feed.media_files()
    name = max(files, key=lambda k: files[k][0].stat().st_size)
    path, mime = files[name]
    expected = path.read_bytes()
    read_bytes = Path.read_bytes

    def bounded_read(current):
        assert current != path
        return read_bytes(current)

    monkeypatch.setattr(Path, "read_bytes", bounded_read)
    response = client.get(f"/data/boards/media/{name}")
    assert response.status_code == 200
    assert response.headers["content-type"] == mime
    assert response.headers["etag"] and "sandbox" in response.headers["content-security-policy"]
    assert int(response.headers["content-length"]) == len(expected)
    assert response.content == expected


def test_collection_selected_by_time_with_public_scope_and_rankings(monkeypatch):
    class Connection:
        def __init__(self):
            self.closed = False
            self.calls = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def cursor(self):
            return self

        def close(self):
            self.closed = True

        def execute(self, sql, args):
            self.calls.append((sql, args))

        def fetchall(self):
            return [
                {"record_id": "new", "stamp": "2026-12-20", "updated_at": "01"},
                {"record_id": "old", "stamp": "2026-12-18", "updated_at": "02"},
            ]

        def fetchone(self):
            return {"fields": json.dumps({"内容": json.dumps({"github": {}})}), "payload": {"products": [1]}}

    for kind in ("dashboard", "industry", "software", "hardware"):
        conn = Connection()
        monkeypatch.setattr(livefeed, "connect", lambda conn=conn: conn)
        data = board_feed._read_collection(kind)
        assert conn.closed and all(sql.startswith("SELECT") for sql, _ in conn.calls)
        if kind in ("dashboard", "industry"):
            assert data == {"github": {}}
            assert conn.calls[1][1] == (f"看板快照-{kind}", "new")
            assert all(
                "scope_type='public' AND owner_user_id=''" in " ".join(sql.split()) for sql, _ in conn.calls
            )
        else:
            assert data == {"products": [1]}
            assert conn.calls[0][1] == (f"ai-{kind}",)


def test_workbench_revalidates_and_keeps_good_blocks_across_failures(client, monkeypatch):
    monkeypatch.setattr(board_feed, "CACHE_SECONDS", 0)
    samples = [
        {
            "leaderboard": {
                "updatedAt": "2026-12-24",
                "models": [{"name": "new", "coding": 98, "debug": "PRIVATE"}],
            },
            "hfTrending": {"error": "PRIVATE", "sections": []},
            "private": "PRIVATE",
        },
        {"leaderboard": {"updatedAt": "2026-12-25", "models": []}},
        None,
        {"leaderboard": {"updatedAt": "2026-12-26", "models": [{"name": "next", "coding": 99}]}},
    ]
    monkeypatch.setattr(board_feed, "_read_collection", lambda kind: samples.pop(0))
    url = "/data/live-boards/dashboard.json"
    first = client.get(url)
    assert first.headers["x-board-source"] == "collection" and "PRIVATE" not in first.text
    assert first.json()["leaderboard"]["models"] == [{"name": "new", "coding": 98}]
    assert first.json()["hfTrending"]["sections"]
    headers = {"If-None-Match": first.headers["etag"]}
    assert client.get(url, headers=headers).status_code == 304
    cached = client.get(url)
    assert cached.headers["x-board-source"] == "cached"
    assert cached.json()["leaderboard"] == first.json()["leaderboard"]
    current = client.get(url, headers=headers)
    assert current.status_code == 200 and current.headers["etag"] != headers["If-None-Match"]
    assert current.json()["leaderboard"]["models"][0]["name"] == "next"


def test_weekly_products_do_not_roll_back_or_move_the_date_on_failure():
    before = {"generatedAt": "2026-12-23T16:00:00+08:00", "products": [{"name": "new"}]}
    assert merge_board_snapshot(before, {"generatedAt": "2026-12-23T07:00:00Z", "products": [1]}) == before
    assert merge_board_snapshot(before, {"generatedAt": "2026-12-23T10:00:00Z", "products": []}) == before
    assert merge_board_snapshot(before, {"generatedAt": "2026-12-23T10:00:00Z", "products": [1]})[
        "products"
    ] == [1]


def test_incomplete_daily_metrics_prefer_newer_measurements_and_keep_their_date(client, monkeypatch):
    monkeypatch.setattr(board_feed, "CACHE_SECONDS", 0)
    row = {
        "id": "a2357475-4e83-47bf-91a7-bf69f9c24c90", "name": "Claude Opus 5.6",
        "url": "https://artificialanalysis.ai/models/claude-opus-5-6",
        "intelligence": 65, "price": 8, "coding": None, "speed": None, "latency": None,
    }
    readings = [
        ("2026-12-24", row),
        ("2026-12-25", {**row, "speed": 140, "coding": 0}),
        ("2026-12-26", row),
        ("2026-12-27", {**row, "speed": 150, "coding": 62, "latency": 50}),
    ]

    def incoming(kind):
        stamp, model = readings.pop(0)
        return {"leaderboard": {"updatedAt": stamp, "models": [model]}}

    def read():
        return client.get("/data/live-boards/dashboard.json").json()["leaderboard"]["models"][0]

    monkeypatch.setattr(board_feed, "_read_collection", incoming)
    first = read()
    assert first["intelligence"] == 65 and first["speed"] == 127.5
    assert first["metricDates"] == dict.fromkeys(("coding", "latency", "speed"), "2026-12-24")
    fresh = read()
    assert fresh["speed"] == 140 and fresh["coding"] == 0 and fresh["metricDates"] == {"latency": "2026-12-24"}
    mixed = read()
    assert mixed["speed"] == 140 and mixed["coding"] == 0
    assert mixed["metricDates"] == {"latency": "2026-12-24", "speed": "2026-12-25", "coding": "2026-12-25"}
    restored = read()
    assert "metricDates" not in restored and restored["speed"] == 150


def test_partial_and_invalid_collections_keep_existing_rows_and_dates(client, monkeypatch):
    monkeypatch.setattr(board_feed, "CACHE_SECONDS", 0)
    monkeypatch.setattr(board_feed, "_read_upstream", lambda kind: None)
    items = [
        {"generatedAt": "2026-12-25", "products": [{"name": "First"}]},
        {"generatedAt": "2026-12-26", "products": ["invalid"]},
        {"generatedAt": "2026-12-27", "products": []},
        {"generatedAt": "2026-12-28", "error": "bad data"},
    ]
    monkeypatch.setattr(board_feed, "_read_collection", lambda kind: items.pop(0))
    url = "/data/live-boards/software.json"
    first = client.get(url)
    assert first.json()["products"] == [{"name": "First"}]
    while items:
        result = client.get(url)
        assert result.headers["x-board-source"] == "cached"
        assert result.json() == first.json()


def test_markets_use_current_codes_and_local_marks(client, monkeypatch):
    monkeypatch.setattr(stocks, "_cache", {})
    calls = []

    def quotes(url):
        calls.append(url)
        rows = []
        for n, code in enumerate(url.split("=")[-1].split(",")):
            fields = [""] * 36
            fields[3:5] = [str(100 + n), "100"]
            fields[30] = "20261223145001"
            rows.append(f'v_{code}="{"~".join(fields)}";')
        return "\n".join(rows)

    monkeypatch.setattr(stocks, "_get", quotes)
    monkeypatch.setattr(stocks, "_series", lambda symbol: [2, 4, 6])
    roster = {}
    for market in ("cn", "hk", "us"):
        data = client.get(f"/data/stocks?market={market}").json()
        assert len(data["stocks"]) == 8
        assert data == client.get(f"/api/stocks?market={market}").json()
        for i, row in enumerate(data["stocks"]):
            assert row["points"] == [2, 4, 6] and row["price"] == 100 + i
            assert (Path("web/public") / row["logo"]).is_file()
            roster[row["code"]] = row["name"]
    assert len(roster) == 24 and len(calls) == 3
    assert roster["usANT"] == "Anthropic" and roster["sh688836"] == "宇树科技"
    assert "usAVGO" not in roster and "sh688111" not in roster
    assert client.get("/data/stocks?market=unknown").status_code == 422


def test_partial_quote_and_trend_refresh_preserves_timestamps(monkeypatch):
    monkeypatch.setattr(stocks, "_cache", {})
    monkeypatch.setattr(stocks, "CACHE_TTL", 0)
    batch = 0

    def quotes(url):
        rows = []
        for index, code in enumerate(url.split("=")[-1].split(",")):
            if batch in (1, 2) and index == 0:
                continue
            fields = [""] * 36
            fields[3:5] = [str(100 + index + batch), "100"]
            fields[30] = f"20261223145{batch}00"
            rows.append(f'v_{code}="{"~".join(fields)}";')
        return "\n".join(rows)

    monkeypatch.setattr(stocks, "_get", quotes)
    monkeypatch.setattr(stocks, "_series", lambda s: [] if batch in (1, 2) else [1, 2, 3 + batch])
    first = stocks.market_quotes("us")
    for batch in (1, 2):
        update = stocks.market_quotes("us")
        assert update["updated_at"] == f"20261223145{batch}00"
        assert [q["code"] for q in update["stocks"]] == [q["code"] for q in first["stocks"]]
        held, live = update["stocks"][:2]
        assert held["price"] == 100 and held["quote_snapshot_at"] == "20261223145000"
        assert live["price"] == 101 + batch and live["points"] == [1, 2, 3]
        assert live["trend_snapshot_at"] == "20261223145000"
    batch = 3
    resumed = stocks.market_quotes("us")["stocks"]
    assert resumed[0]["price"] == 103 and resumed[1]["points"] == [1, 2, 6]
    assert all("quote_snapshot_at" not in row and "trend_snapshot_at" not in row for row in resumed)
    assert "quote_snapshot_at" not in first["stocks"][0]


def test_product_detail_exposes_specs_and_evidence_but_excludes_untrusted_media_and_raw_reviews(settings):
    src = {"url": "https://example.org/item", "name": "Store", "price": "€20", "headline": "Audio",
           "excerpt": "Audio guide", "highlights": [{"title": "Voice", "body": "Noise filter", "debug": "secret"}],
           "specs": [{"label": "Weight", "value": "24 g"}], "facts": ["Release"],
           "gallery": [{"url": "https://evil.invalid/x"}, {"url": "https://cdn.shopify.com/img/a.jpg"}],
           "customerReviews": ["secret"], "verificationNote": "secret"}
    product = {"name": "Test", "region": "EU", "sources": [src],
               "productHunt": {"tagline": "An audio player", "debug": "secret"}}
    row = board_feed.public_board("hardware", {"products": [product]}, settings)["products"][0]
    assert row["tagline"] == "An audio player" and row["region"] == "EU"
    assert row["gallery"] == ["https://cdn.shopify.com/img/a.jpg"]
    assert row["sources"][0]["specs"][0]["value"] == "24 g"
    assert row["sources"][0]["highlights"][0]["body"] == "Noise filter"
    assert "secret" not in json.dumps(row)
