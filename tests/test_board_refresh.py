import json

from fastapi.testclient import TestClient

from app import board_feed, board_refresh, boards, databoard, livefeed
from app.api import create_app


def test_refresh_after_response_keeps_other_dates_and_limits_network(settings, seeded_db, monkeypatch):
    monkeypatch.setenv("MYSQL_HOST", "test")
    monkeypatch.setattr(livefeed, "connect", lambda: None)
    monkeypatch.setattr(board_feed, "_read_upstream", lambda _: None)
    calls = []

    def refresh(kind, previous):
        calls.append(kind)
        yield {"funding": {"updatedAt": "2027-01-02", "items": []}}
        yield {
            "github": {
                "updatedAt": "2027-01-02",
                "periods": [
                    {"key": "daily", "rows": [{"name": "today/new"}]},
                    {"key": "monthly", "rows": [], "error": "offline"},
                ],
            }
        }

    monkeypatch.setattr(board_refresh, "updates", refresh)
    url = "/data/live-boards/industry.json"
    client = TestClient(create_app(settings, database=seeded_db))
    before = client.get(url)
    after = client.get(url, headers={"If-None-Match": before.headers["etag"]})
    assert after.headers["x-board-source"] == "public"
    assert after.status_code == 200 and before.headers["etag"] != after.headers["etag"]
    old = {row["key"]: row for row in before.json()["github"]["periods"]}
    new = {row["key"]: row for row in after.json()["github"]["periods"]}
    assert new["daily"]["rows"][0]["name"] == "today/new"
    assert new["monthly"] == old["monthly"] and new["weekly"] == old["weekly"]
    assert before.json()["funding"] == after.json()["funding"]
    assert client.get(url, headers={"If-None-Match": after.headers["etag"]}).status_code == 304
    assert calls == ["industry"]


def test_older_collection_does_not_backdate_newer_public_data():
    latest = {"generatedAt": "2026-12-23T10:00:00Z", "github": {"updatedAt": "2026-12-23T18:00:00+08:00"}}
    old = {"generatedAt": "2026-12-22", "github": {"updatedAt": "2026-12-22"}}
    assert boards.merge_board_snapshot(latest, old) == latest
    old["funding"] = {"updatedAt": "2026-12-24", "items": [{"company": "new"}]}
    merged = boards.merge_board_snapshot(latest, old)
    assert merged == {**latest, "funding": old["funding"]}


def test_weekly_product_thumbnails_use_pack_and_require_matching_public_heading(settings, monkeypatch):
    products = [{"name": "Product", "url": url + "/"} for url in boards._product_marks()]
    data = board_feed.public_board("software", {"products": products}, settings)
    assert len(data["products"]) == 21
    assert all(item["imageSrc"].startswith("./data/boards/media/") for item in data["products"])
    calls = []

    def fetch(url, **kwargs):
        calls.append(url)
        return b'<h1>Tool 2</h1><img alt="Product Thumbnail" src="https://ph-files.imgix.net/test.png">'

    monkeypatch.setattr(databoard, "_get", fetch)
    p = {"name": "Tool", "url": "https://www.producthunt.com/products/tool"}
    assert board_refresh.product_thumbnail(p) == "https://ph-files.imgix.net/test.png"
    assert not board_refresh.product_thumbnail({**p, "name": "Different"})
    assert not board_refresh.product_thumbnail({**p, "url": "https://example.org/products/tool"})
    assert calls == ["https://www.hunted.space/dashboard/tool"] * 2


def test_funding_roundup_extends_history_with_unique_sourced_events():
    row = """<tr>
      <td><a class="co" href="/companies/tool/"><span class="clogo">T</span>Tool
      <img src="https://recentfunding.com/logo/tool.png"></a></td>
      <td data-l="Industry">AI</td><td data-l="Stage">series-a</td>
      <td data-l="Amount"><a href="https://example.com/announcement">$1M</a></td>
      <td data-l="Announced"><time datetime="2026-12-20">Dec 20</time></td></tr>"""
    rows = databoard.parse_funding_roundup(
        "<table>" + row * 2 + row.replace("AI", "other").replace("tool", "alt") + "</table>"
    )
    assert len(rows) == 1 and rows[0]["date"] == "2026-12-20"
    assert rows[0]["logoUrl"].endswith("tool.png") and rows[0]["company"] == "Tool"
    assert rows[0]["amountDisplay"] == "$1M" and rows[0]["round"] == "Series A"
    old = {"items": [{"company": "Older", "date": "2026-11-01"}]}
    merged = board_refresh.funding_history(old, {"items": rows})
    assert merged["items"] == [rows[0], *old["items"]]
    assert board_refresh.funding_history(merged, {"items": rows}) is merged


def test_comparison_table_uses_best_effort_and_keeps_missing_metrics_missing(monkeypatch):
    base = {"release": {"slug": "model", "name": "Model"}, "intelligenceIndex": 50, "name": "low"}
    high = {
        **base,
        "name": "high",
        "intelligenceIndex": 60,
        "scores": {"frontiercode-2-0": 0.6, "terminalbench-4-1": 0.4},
        "price1mInputTokens": 0,
        "price1mOutputTokens": 0,
    }
    other = {**base, "release": {"slug": "other", "name": "Other"}}
    payload = json.dumps({"initialModels": [base, high, other, {**base, "deprecated": True}]})
    doc = "".join(f"self.__next_f.push({json.dumps([1, part])})" for part in (payload[:26], payload[26:]))
    first, second = board_refresh.parse_leaderboard(doc)
    assert board_refresh.parse_leaderboard(("🚀" + doc).encode()) == [first, second]
    assert first["variant"] == "high" and first["intelligence"] == 60
    assert first["coding"] == 50 and first["price"] == 0
    assert second["coding"] is second["latency"] is second["speed"] is second["price"] is None
    monkeypatch.setattr(databoard, "_get", lambda *a, **kw: doc.encode())
    assert not board_refresh.fetch_leaderboard()
