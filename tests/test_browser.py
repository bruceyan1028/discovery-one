from __future__ import annotations

from app.collectors import CollectorError
from app.collectors.browser import collect_browser, parse_rendered_items
from app.fetch import FetchResult

HTML = """
<html><body>
<a href="/blog">Blog</a>
<a href="/blog/article-one">Nov 24, 2026 A first rendered article</a>
<a href="/blog/article-two">Nov 20, 2026 A second rendered article</a>
<a href="/resources/guide">A guide that should be excluded</a>
<a href="https://other.example/blog/nope">External article</a>
<a href="/static/logo.png">An image asset</a>
</body></html>
"""


def test_parse_rendered_items_filters_and_dates():
    items = parse_rendered_items(
        HTML,
        "https://example.com/newsroom",
        {"link_path_include": ["/blog/"], "content_type": "article", "max_items": 10},
    )
    assert [item.url for item in items] == [
        "https://example.com/blog/article-one",
        "https://example.com/blog/article-two",
    ]
    assert items[0].title == "A first rendered article"
    assert items[0].published == "Nov 24, 2026"
    assert items[0].content_type == "article"


def test_collect_browser_uses_rendered_html(monkeypatch, settings):
    monkeypatch.setattr("app.collectors.browser._render_html", lambda url, settings: HTML)
    items = collect_browser(
        {
            "url": "https://example.com/newsroom",
            "config": {"link_path_include": ["/blog/"], "max_items": 10},
        },
        settings,
    )
    assert len(items) == 2


def test_collect_browser_falls_back_to_raw_html(monkeypatch, settings):
    def no_browser(url, settings):
        raise CollectorError("browser_missing: install the optional browser extra")

    monkeypatch.setattr("app.collectors.browser._render_html", no_browser)
    monkeypatch.setattr(
        "app.collectors.browser.safe_get",
        lambda url, settings=None, accept="text/html": FetchResult(
            url=url,
            status=200,
            headers={"content-type": "text/html"},
            body=HTML.encode(),
        ),
    )
    items = collect_browser(
        {
            "url": "https://example.com/newsroom",
            "config": {"link_path_include": ["/blog/"], "max_items": 10},
        },
        settings,
    )
    assert len(items) == 2
