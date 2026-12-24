"""Public boards recover per source and do not depend on an open workbench tab."""

from datetime import datetime, timedelta, timezone
from http.client import IncompleteRead
from threading import Event

from app import board_feed, board_refresh, boards, databoard


def test_recent_and_trending_pools_cover_different_creation_windows(monkeypatch):
    now = datetime(2026, 12, 24, 9, tzinfo=timezone.utc)

    def row(name, days, heat):
        return {"id": "org/" + name, "createdAt": (now - timedelta(days=days)).isoformat(),
                "pipeline_tag": "text-generation", "trendingScore": heat}

    def fetch(url, *, params):
        assert url == "https://huggingface.co/api/models"
        assert params["limit"] <= 1000
        if params["sort"] == "trendingScore":
            return [row("old", 31, 120), row("this-month", 20, 80), row("this-week", 4, 40),
                    row("shared", 0.5, 2), row("future", -1, 60)]
        assert params["sort"] == "createdAt"
        return [row("today", 0.1, 4), row("shared", 0.5, 7), {},
                {**row("empty", 0.1, 20), "pipeline_tag": ""}]

    monkeypatch.setattr(databoard, "_get_json", fetch)
    groups = databoard._hf_periods("models", now)
    assert {p["key"]: [r["name"] for r in p["items"]] for p in groups} == {
        "daily": ["shared", "today"],
        "weekly": ["this-week", "shared", "today"],
        "monthly": ["this-month", "this-week", "shared", "today"],
    }


def test_bad_monthly_response_retains_only_the_affected_period(monkeypatch):
    now = datetime.now(timezone.utc)

    def candidates(kind, order):
        if order == "trendingScore":
            raise IncompleteRead(b"")
        return [{"id": "org/new", "createdAt": now.isoformat(), "cardData": {"short_description": "Demo"}}]

    monkeypatch.setattr(databoard, "_hf_candidates", candidates)
    prior = {"key": "monthly", "items": [{"repo": "org/popular"}], "updatedAt": "2026-01-01"}
    old = {"periods": [prior]}
    merged = boards.merge_board_snapshot(old, {"periods": databoard._hf_periods("spaces", now)})
    periods = {p["key"]: p for p in merged["periods"]}
    assert periods["daily"]["items"][0]["repo"] == "org/new"
    assert periods["monthly"] == prior


def test_failed_public_source_does_not_block_financing_or_other_benchmarks(monkeypatch):
    def disconnected(*args):
        raise IncompleteRead(b"")

    def benchmark(key, *args):
        if key == "swe":
            raise ValueError("bad response")
        return {"key": key, "rows": [{"modelId": "org/entry", "name": "entry"}]}

    funding = {"company": "Test", "date": "2026-01-01", "url": "https://example.org/source"}
    monkeypatch.setattr(databoard, "fetch_github", disconnected)
    monkeypatch.setattr(databoard, "fetch_hf_new", disconnected)
    monkeypatch.setattr(databoard, "fetch_funding", lambda limit: {"items": [funding]})
    monkeypatch.setattr(databoard, "fetch_benchmark", benchmark)
    parts = [board_feed._usable("industry", part) for part in board_refresh.updates("industry", {})]
    assert [p for p in parts if p] == [
        {"funding": {"items": [funding]}}, {"benchmarks": [benchmark("hle")]},
    ]


def test_retry_age_is_specific_to_each_hub_section(monkeypatch):
    fresh = datetime.now(timezone.utc).isoformat()
    previous = {
        "leaderboard": {"updatedAt": fresh},
        "hfTrending": {"updatedAt": fresh, "sections": [
            {"key": "models", "updatedAt": fresh}, {"key": "spaces", "updatedAt": "2022-12-01T00:00:00Z"},
        ]},
    }
    called = []

    def fetch(limit, key):
        called.append(key)
        if key == "spaces":
            raise TimeoutError()
        return {"rows": [{"name": "new"}], "updatedAt": fresh}

    monkeypatch.setattr(databoard, "fetch_hf_trending", fetch)
    items = list(board_refresh.updates("dashboard", previous))
    assert called == ["spaces", "datasets"]
    assert items[0]["hfTrending"]["sections"][0]["key"] == "datasets"


def test_financing_uses_group_date_and_rejects_unrelated_namesakes(monkeypatch):
    def row(name):
        return f"""<li><a class="ssr-co" href="/companies/{name}/">{name}</a>
                 <a class="ssr-amt" href="https://example.org/{name}-ai-round">$1M</a></li>"""

    def fetch(url, **kwargs):
        if url == "https://recentfunding.com/":
            return (f'<h2><span>DEC 22, 2026</span></h2><ol class="ssr-rows">'
                    f'{row("Studio")}{row("Bookshop")}</ol>').encode()
        category = "ai-agents" if "/Studio/" in url else "retail"
        return (f'<a class="tag" href="/categories/{category}/"></a>'
                '<time datetime="2024-01-01"></time>').encode()

    monkeypatch.setattr(databoard, "_get", fetch)
    monkeypatch.setattr(databoard, "translate_public", lambda *a: None)
    event, = databoard.fetch_funding()["items"]
    assert (event["company"], event["date"], event["industry"]) == ("Studio", "2026-12-22", "AI 智能体")


def test_background_and_browser_share_cooldown_without_blocking_hardware(settings, monkeypatch):
    calls = []
    ready = Event()
    feed = board_feed.BoardFeed(settings)
    monkeypatch.setenv("MYSQL_HOST", "test.example")
    monkeypatch.setattr(board_feed, "REFRESH_CHECK_SECONDS", 0.01)
    monkeypatch.setattr(feed.hardware, "refresh", lambda: True)
    monkeypatch.setattr(feed, "read", lambda key: calls.append(("read", key)))

    def refresh(kind):
        calls.append(("refresh", kind))
        if kind == "industry":
            ready.set()

    monkeypatch.setattr(feed, "refresh", refresh)
    with feed.running(False):
        assert not ready.wait(0.03)
    with feed.running(True):
        assert ready.wait(2)
        assert not feed.needs_refresh("dashboard")
        assert not feed.needs_refresh("industry")
    assert calls == [("read", "dashboard"), ("refresh", "dashboard"), ("read", "industry"), ("refresh", "industry")]


def test_daily_export_keeps_missing_ranges_and_previous_financing_rounds():
    def event(day):
        return {"company": "Tools", "date": day, "url": "https://example.org/" + day}

    def feed(period, day):
        group = {"key": period, "updatedAt": day, "items": [{"repo": "org/" + period}]}
        return {"hfNew": {"periods": [{"key": "datasets", "periods": [group]}]},
                "funding": {"items": [event(day)]}}

    result = databoard.keep_last_good(feed("daily", "2026-12-24"), feed("monthly", "2026-12-23"))
    windows = result["hfNew"]["periods"][0]["periods"]
    assert {r["key"]: r["updatedAt"] for r in windows} == {"daily": "2026-12-24", "monthly": "2026-12-23"}
    assert result["funding"]["items"] == [event("2026-12-24"), event("2026-12-23")]
