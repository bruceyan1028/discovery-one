from __future__ import annotations

from app.collectors import rss
from app.fetch import FetchResult

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>T</title>
<item><title>Hello</title><link>https://example.com/a</link>
<description>World</description></item>
</channel></rss>"""


def _result() -> FetchResult:
    return FetchResult(
        url="https://example.com/feed.xml",
        status=200,
        headers={"content-type": "application/rss+xml"},
        body=FEED,
        content_type="application/rss+xml",
    )


def test_collect_rss_uses_source_fetch_limits(monkeypatch, settings):
    calls = {}

    def fake_get(url, **kwargs):
        calls.update(kwargs)
        return _result()

    monkeypatch.setattr(rss, "safe_get", fake_get)
    source = {
        "url": "https://example.com/feed.xml",
        "config": {"max_bytes": 8 * 1024 * 1024, "timeout": 30},
    }
    items = rss.collect_rss(source, settings)
    assert [item.title for item in items] == ["Hello"]
    assert calls["max_bytes"] == 8 * 1024 * 1024
    assert calls["timeout"] == 30


def test_collect_rss_defaults_to_global_limits(monkeypatch, settings):
    calls = {}

    def fake_get(url, **kwargs):
        calls.update(kwargs)
        return _result()

    monkeypatch.setattr(rss, "safe_get", fake_get)
    rss.collect_rss({"url": "https://example.com/feed.xml"}, settings)
    assert calls["max_bytes"] is None
    assert calls["timeout"] is None


def test_collect_rss_can_exclude_a_specific_title(monkeypatch, settings):
    monkeypatch.setattr(
        rss,
        "safe_get",
        lambda url, **kwargs: FetchResult(
            url=url,
            status=200,
            headers={"content-type": "application/rss+xml"},
            body=b"""<rss version="2.0"><channel>
            <item><title>Old Gemini 4 Live post</title><link>https://example.com/a</link></item>
            <item><title>Another AI post</title><link>https://example.com/b</link></item>
            </channel></rss>""",
            content_type="application/rss+xml",
        ),
    )
    source = {
        "url": "https://example.com/feed.xml",
        "config": {"title_exclude_regex": "^Old Gemini 4 Live post$"},
    }
    assert [item.title for item in rss.collect_rss(source, settings)] == ["Another AI post"]


def test_collect_rss_returns_no_items_for_html_page(monkeypatch, settings):
    monkeypatch.setattr(
        rss,
        "safe_get",
        lambda url, **kwargs: FetchResult(
            url=url,
            status=200,
            headers={"content-type": "text/html"},
            body=b"<html><body>not a feed</body></html>",
        ),
    )
    assert rss.collect_rss({"url": "https://example.com/feed.xml"}, settings) == []
