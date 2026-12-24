"""The dev feed mixes newly collected records with old published cards."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import pytest
from fastapi.testclient import TestClient

from app import livefeed
from app.api import create_app
from app.reader import live_article
from tests.test_livefeed import _Connection, _record

TITLE = "A new approach to AI research"
BODY = "We measured progress using the same tasks and language models. " * 4
CARD = {
    "id": "published", "title": TITLE, "title_zh": "人工智能研究新方法",
    "cat": "article", "source": "Journal", "url": "https://example.org/news",
    "summary": "The feed summary.", "logo": "logos/source.svg",
}
OLD = {
    "kind": "essay", "deck": "旧导语", "ai": {"points": ["要点"]}, "filed": ["AI"],
    "blocks": [
        {"t": "h", "title": TITLE, "id": "old-1"},
        {"t": "h", "title": "Results", "title_zh": "结果", "id": "old-2"},
        {"t": "p", "text": BODY.strip(), "text_zh": "旧译文。"},
        {"t": "img", "src": "https://example.org/old.jpg", "caption": "旧图"},
    ],
}


def _publish(settings, *cards):
    path = settings.site_dir / "app/data/discovery-one.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"articles": list(cards)}), encoding="utf-8")
    return path


@pytest.fixture()
def collection(monkeypatch):
    records = []
    monkeypatch.setattr(livefeed, "connect", lambda: _Connection(records))
    monkeypatch.setattr(livefeed, "_view_cache", {})
    return records


def test_export_cache_bounds_big_stories_without_truncation(monkeypatch):
    view = {"blocks": [{"t": "p", "text": "完整正文和图表" * 400}]}
    size = len(livefeed.to_json(view))
    cache = {}
    monkeypatch.setattr(livefeed, "_view_cache", cache)
    monkeypatch.setattr(livefeed, "VIEW_CACHE_BYTES", 2 * size)
    for n in range(600):
        livefeed._remember_view((n,), view)
    livefeed._remember_view(("large",), {"text": "x" * size * 3})
    assert list(cache) == [(598,), (599,)]
    assert livefeed.from_json(cache[(599,)][1]) == view


def test_simultaneous_cold_reads_only_merge_one_snapshot(settings, seeded_db, monkeypatch):
    _publish(settings, CARD)
    entered, resume = Event(), Event()
    calls = []

    def merge(base, *, static, settings, archive):
        assert isinstance(archive, livefeed.ChannelArchive)
        calls.append(static)
        entered.set()
        assert resume.wait(5)
        return {"articles": base["articles"], "static": static}

    monkeypatch.setattr(livefeed, "merge_snapshot", merge)
    client = TestClient(create_app(settings, database=seeded_db))
    url = "/app/data/discovery-one.json"
    with ThreadPoolExecutor(max_workers=4) as pool:
        first = pool.submit(client.get, url)
        assert entered.wait(5)
        others = [pool.submit(client.get, url) for _ in range(3)]
        resume.set()
        for result in [first, *others]:
            assert result.result().json() == {"articles": [CARD], "static": False}
    assert client.get(url + "?static=1").json() == {"articles": [CARD], "static": True}
    assert calls == [False, True]


@pytest.mark.parametrize("cat", ["article", "wechat"])
def test_published_card_upgrades_without_writing_snapshot(settings, seeded_db, collection, monkeypatch, cat):
    settings = replace(settings, demo_mode=True, live_reader_fetch=True)
    path = _publish(settings, {**CARD, "view": OLD, "cat": cat})
    before = path.read_bytes()
    page = f'<article><h1>{TITLE}</h1><h2>Results</h2><p>{BODY}</p><pre>  run()</pre></article>'
    calls = []
    monkeypatch.setattr(live_article, "fetch_html", lambda url, cfg: calls.append(url) or page)
    client = TestClient(create_app(settings, database=seeded_db))
    resp = client.get("/data/live-view/published")
    assert resp.status_code == 200 and resp.json()["id"] == "published"
    v = resp.json()["view"]
    assert v["readerRev"] == 5 and v["readerSource"] == "source"
    assert v["ai"] == OLD["ai"] and v["filed"] == OLD["filed"] and v["deck"] == OLD["deck"]
    assert v["logo"] == CARD["logo"] and v["titleZh"] == CARD["title_zh"]
    assert [b["t"] for b in v["blocks"]] == ["h", "p", "code", "img"]
    assert v["blocks"][1]["text_zh"] == "旧译文。" and v["blocks"][-1]["caption"] == "旧图"
    assert v["toc"] == [{"id": "body-1", "label": "结果", "num": "01"}]
    assert resp.json() == client.get("/data/live-view/published").json()
    assert calls == [CARD["url"]] and path.read_bytes() == before


def test_upgrading_a_snapshot_keeps_cover_inline_and_trailing_figures():
    paragraphs = [{"t": "p", "text": text} for text in ("First", "Second")]
    images = [{"t": "img", "src": f"https://example.org/{i}.png"} for i in range(4)]
    saved = [images[0], paragraphs[0], *images[1:3], paragraphs[1], images[3]]
    fresh = [*paragraphs, {"t": "code", "text": "run()"}]
    fresh.extend(live_article._attachments({"blocks": saved}, fresh, []))
    assert [b["t"] for b in fresh] == ["img", "p", "img", "img", "p", "code", "img"]
    assert [b["src"] for b in fresh if b["t"] == "img"] == [b["src"] for b in images]


@pytest.mark.parametrize("meta", [
    f"<head><title>{TITLE} | Journal</title></head>",
    f'<meta property="og:title" content="{TITLE}">',
    f"<header><h1>{TITLE}</h1></header>",
])
def test_absent_body_verifies_page_identity(settings, collection, monkeypatch, meta):
    _publish(settings, CARD)
    page = f'{meta}<article><p>{BODY}</p><img src="/figure.jpg"></article>'
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: page)
    v = livefeed.live_view("published", settings=settings)
    assert v["readerSource"] == "source" and not v["note"]
    assert v["blocks"][-1]["src"] == "https://example.org/figure.jpg"


def test_long_feed_intro_remains_available_until_the_source_is_restored(settings, collection, monkeypatch):
    card = {**CARD, "published_at": "2026-12-08 18:29", "summary": "旧订阅摘要" * 600}
    _publish(settings, card)
    page = f"<article><h1>{TITLE}</h1><p>{BODY}</p></article>"
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: page)
    offline = livefeed.live_view("published", settings=replace(settings, live_reader_fetch=False))
    assert offline["deck"] == card["summary"] and "摘要" in offline["note"]
    restored = livefeed.live_view("published", settings=settings)
    assert restored["meta"].startswith("2026-12-08") and len(restored["deck"]) == 220
    assert restored["blocks"][-1]["text"] == BODY.strip()


@pytest.mark.parametrize("page", [
    None, f"<article><p>{TITLE} {BODY}</p></article>",
    f"<article><h1>{TITLE}</h1><p>Short teaser</p></article>",
    f"<article><h1>{TITLE}</h1><p>{BODY} Sign in to continue</p></article>",
])
def test_empty_history_cannot_accept_error_pages(settings, collection, monkeypatch, page):
    _publish(settings, CARD)
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: page)
    v = livefeed.live_view("published", settings=settings)
    assert not v["blocks"] and "摘要" in v["note"] and v["deck"] == CARD["summary"]


def test_old_teaser_can_retry_and_recover_after_cooldown(settings, collection, monkeypatch):
    teaser = {"kind": "essay", "note": "仅摘要", "blocks": [{"t": "p", "text": "旧摘要。"}]}
    _publish(settings, {**CARD, "view": teaser})
    pages = iter([None, f"<article><h1>{TITLE}</h1><p>{BODY}</p></article>"])
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: next(pages))
    now = [1000]
    monkeypatch.setattr(livefeed.time, "time", lambda: now[0])
    result = livefeed.live_view("published", settings=settings)
    assert result["readerSource"] == "snapshot" and result["note"] == "仅摘要"
    assert result["blocks"][0]["text"] == "旧摘要。"
    assert livefeed.live_view("published", settings=settings) == result
    now[0] += livefeed.VIEW_TTL
    upgraded = livefeed.live_view("published", settings=settings)
    assert upgraded["readerSource"] == "source" and not upgraded["note"]


@pytest.mark.parametrize("page", [
    None,
    f"<article><h2>Results</h2><p>{BODY[:100]}</p><p>{BODY[100:]}</p></article>",
    f"<article><h2>Results</h2><p>{BODY[:210]}</p><pre>run()</pre></article>",
])
def test_snapshot_refresh_keeps_original_translation_if_split_or_shortened(settings, collection, monkeypatch, page):
    _publish(settings, {**CARD, "view": OLD})
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: page)
    v = livefeed.live_view("published", settings=settings)
    assert v["readerSource"] == "snapshot" and not v["note"]
    assert v["blocks"][1]["text"] == BODY.strip() and v["blocks"][1]["text_zh"] == "旧译文。"
    assert v["blocks"][-1]["src"].endswith("old.jpg")


def test_only_published_eligible_articles_and_no_negative_caching(settings, collection, monkeypatch):
    _publish(settings, {**CARD, "title": "Fishing", "title_zh": ""}, {**CARD, "id": "paper", "cat": "paper"})
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: pytest.fail("unexpected source"))
    for rid in ("published", "paper", "unknown", "brand-new"):
        assert livefeed.live_view(rid, settings=settings) is None
    collection.append(_record("brand-new", "Journal", "site", TITLE, None, rawbody="<p>New article.</p>"))
    v = livefeed.live_view("brand-new", settings=settings)
    assert v["readerSource"] == "html" and v["blocks"][-1]["text"] == "New article."


def test_self_hosted_site_does_not_intercept_or_fetch_from_baked_copy(settings, monkeypatch):
    _publish(settings, CARD)
    monkeypatch.setattr(livefeed, "connect", lambda: None)
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: pytest.fail("unexpected source"))
    assert livefeed.live_view("published", settings=settings) is None


def test_published_marker_is_applied_without_fetching_on_list(settings, collection, monkeypatch):
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: pytest.fail("list must not fetch"))
    result = livefeed.merge_snapshot({"articles": [CARD]}, settings=settings)
    assert result["articles"][0]["readerOrigin"] == "snapshot" and "readerOrigin" not in CARD


def test_compressed_export_and_plain_mirror_reuse_one_cache(settings, seeded_db, monkeypatch):
    _publish(settings, CARD)
    calls = []

    def merge(base, **kwargs):
        calls.append(kwargs["static"])
        return {"articles": base["articles"], "body": "频道归档" * 1000}

    monkeypatch.setattr(livefeed, "merge_snapshot", merge)
    client = TestClient(create_app(settings, database=seeded_db))
    url = "/app/data/discovery-one.json?static=1"
    zipped = client.get(url, headers={"Accept-Encoding": "br, gzip"})
    assert zipped.headers["content-encoding"] == "gzip" and zipped.headers["vary"] == "Accept-Encoding"
    assert int(zipped.headers["content-length"]) < len(zipped.content)
    plain = client.get(url, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers and zipped.json() == plain.json()
    assert plain.json()["body"] == "频道归档" * 1000
    assert plain.headers["etag"] != zipped.headers["etag"]
    cached = client.get(url, headers={"Accept-Encoding": "gzip;q=0", "If-None-Match": plain.headers["etag"]})
    assert cached.status_code == 304 and calls == [True]

    # Server-side consumers pass their own HTTP request to the snapshot function.
    from fastapi import Request

    endpoint = next(route.endpoint for route in client.app.routes if getattr(route, "path", "") == url.split("?")[0])
    request = Request({"type": "http", "method": "POST", "headers": [
        (b"accept-encoding", b"gzip"), (b"if-none-match", plain.headers["etag"].encode()),
    ]})
    assert json.loads(endpoint(request, static=True).body) == plain.json()
    assert calls == [True]
