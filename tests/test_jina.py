from __future__ import annotations

import pytest

from app import collectors
from app.collectors import CollectorError
from app.collectors.jina import collect_jina, parse_jina_links

MARKDOWN = """# Example News

[Navigation](https://example.com/about)
[Blog](https://example.com/blog)
[Article One](https://example.com/news/article-one)
This is the first article summary.

[Article Two](https://example.com/news/article-two)
Second summary with **markdown** and [a link](https://example.com/x).

[External](https://other.example/news/nope)
[Asset](https://example.com/static/logo.png)
[Article One](https://example.com/news/article-one)
"""


def test_parse_jina_links_filters_and_summaries():
    items = parse_jina_links(
        MARKDOWN,
        "https://example.com/news",
        {"link_path_include": ["/news/"], "max_items": 10, "content_type": "article"},
    )
    assert [item.url for item in items] == [
        "https://example.com/news/article-one",
        "https://example.com/news/article-two",
    ]
    assert items[0].title == "Article One"
    assert "first article summary" in items[0].summary
    assert items[1].title == "Article Two"
    assert "Second summary" in items[1].summary
    assert "markdown" in items[1].summary


def test_parse_jina_links_honours_title_filter_and_cap():
    items = parse_jina_links(
        MARKDOWN,
        "https://example.com/news",
        {"link_path_include": ["/news/"], "max_items": 1, "title_exclude_regex": "Two"},
    )
    assert len(items) == 1
    assert items[0].title == "Article One"


def test_collect_jina_uses_reader(monkeypatch, settings):
    monkeypatch.setattr("app.collectors.jina._jina_get", lambda url, settings: MARKDOWN)
    items = collect_jina(
        {
            "url": "https://example.com/news",
            "config": {"link_path_include": ["/news/"], "max_items": 10},
        },
        settings,
    )
    assert len(items) == 2
    assert items[0].url.endswith("/article-one")


def test_collect_jina_reports_rate_limit(monkeypatch, settings):
    def fail(url, settings):
        raise CollectorError("jina_rate_limit: Jina rate limit; set JINA_API_KEY and retry")

    monkeypatch.setattr("app.collectors.jina._jina_get", fail)
    with pytest.raises(CollectorError) as exc:
        collect_jina({"url": "https://example.com/news", "config": {}}, settings)
    assert "JINA_API_KEY" in str(exc.value)


def test_jina_is_registered(monkeypatch, settings):
    monkeypatch.setattr("app.collectors.is_allowed_url", lambda url, settings: True)
    monkeypatch.setattr("app.collectors.jina._jina_get", lambda url, settings: MARKDOWN)
    items = collectors.collect(
        {
            "type": "jina",
            "url": "https://example.com/news",
            "config": {"link_path_include": ["/news/"], "max_items": 5},
        },
        settings,
    )
    assert len(items) == 2


def test_jina_get_sends_key_and_reader_url(monkeypatch, settings):
    from dataclasses import replace

    import app.collectors.jina as jina

    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b"[Article](https://example.com/news/article)\nSummary"

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = {key.lower(): value for key, value in request.header_items()}
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr(jina, "validate_url", lambda url, allowed_ports: None)
    monkeypatch.setattr(jina.urllib.request, "urlopen", fake_urlopen)
    text = jina._jina_get("https://example.com/news", replace(settings, jina_api_key="test-key"))
    assert text.startswith("[Article]")
    assert captured["url"] == "https://r.jina.ai/https://example.com/news"
    assert captured["headers"]["authorization"] == "Bearer test-key"
    assert captured["headers"]["x-engine"] == "browser"
