"""Offline article fixtures exercise the HTML -> raw reader block boundary."""

from __future__ import annotations

import pytest

from app.reader import extract as extract_mod
from app.reader.article_media import safe_url
from app.reader.extract import _body_chars, html_to_blocks

BASE = "https://example.org/news/article"


def test_reader_releases_nested_elements_even_on_parse_failure(monkeypatch):
    observed = []

    def fail(soup, *_):
        observed.append(soup.select_one("article p"))
        raise ValueError("unrecognized document")

    monkeypatch.setattr(extract_mod, "_parse_soup", fail)
    with pytest.raises(ValueError, match="unrecognized document"):
        html_to_blocks("<html><body><article><p>正文</p></article></body></html>")
    assert observed[0].decomposed


def test_long_article_keeps_long_paragraphs_and_flags_only_real_truncation():
    long = "阅读" * 1250
    html = f"<article><p>{long}</p>" + "".join(f"<p>第{i}段</p>" for i in range(60)) + "</article>"
    blocks = html_to_blocks(html)
    assert len(blocks) == 61 and blocks[0]["text"] == long
    assert blocks[-1] == {"t": "p", "text": "第59段"}
    assert html_to_blocks(html, limit=61) == blocks
    assert html_to_blocks(html, limit=2) == [blocks[0], {**blocks[1], "truncated": True}]
    assert not html_to_blocks(html, limit=0)


def test_inline_formatting_links_and_quote_descendants_are_preserved_once():
    html = (
        '<article><h5>Context</h5><p><span>T</span>he <strong>next <em>step</em></strong> '
        '<a href="../doc"><code>docs()</code></a><br>and <a href="javascript:bad()">plain</a>.</p>'
        '<blockquote><p>First <em>idea</em>.</p><p>Second idea.</p></blockquote></article>'
    )
    heading, para, quote = html_to_blocks(html, base=BASE)
    assert heading == {"t": "h", "level": 5, "text": "Context"}
    assert para["text"] == "The next step docs() and plain."
    assert "".join(run["text"] for run in para["inlines"]) == para["text"]
    assert [run for run in para["inlines"] if len(run) > 1] == [
        {"text": "next ", "bold": True},
        {"text": "step", "bold": True, "italic": True},
        {"text": "docs()", "code": True, "href": "https://example.org/doc"},
    ]
    assert quote["t"] == "quote" and quote["text"] == "First idea. Second idea."
    assert {"text": "idea", "italic": True} in quote["inlines"]


def test_list_table_and_code_shape_and_character_count():
    blocks = html_to_blocks(
        '<article><ol><li><p><a href="/a">A</a></p></li><li>BC</li></ol>'
        '<ul><li>DE</li></ul><table><caption>Numbers</caption><tr><th>X</th><th></th><th>Y</th></tr>'
        '<tr><td>1</td><td></td><td>2</td></tr></table>'
        '<pre><code class="language-py">if x:<br>    print(x)\n</code></pre></article>',
        base=BASE,
    )
    assert blocks == [
        {
            "t": "list",
            "ordered": True,
            "items": ["A", "BC"],
            "itemInlines": [[{"text": "A", "href": "https://example.org/a"}], []],
        },
        {"t": "list", "ordered": False, "items": ["DE"]},
        {"t": "table", "caption": "Numbers", "head": ["X", "", "Y"], "rows": [["1", "", "2"]]},
        {"t": "code", "text": "if x:\n    print(x)\n", "language": "py"},
    ]
    assert _body_chars(blocks) == 9 + len(blocks[-1]["text"])


@pytest.mark.parametrize("first_cell", ["<td>A</td>", '<th scope="row">A</th>'])
def test_table_without_column_headers_keeps_first_row_as_data(first_cell):
    html = (
        f"<table><caption>Data</caption><tr>{first_cell}<td></td><td>1</td></tr>"
        "<tr><td>B</td><td>2</td><td></td></tr></table>"
    )
    blocks = html_to_blocks(html)
    assert blocks == [{"t": "table", "head": [], "rows": [["A", "", "1"], ["B", "2", ""]], "caption": "Data"}]
    assert _body_chars(blocks) == 4


@pytest.mark.parametrize(
    ("markup", "kind"),
    [
        ("<pre><code>    print(1)</code></pre>", "code"),
        ("<table><tr><td>Value</td></tr></table>", "table"),
        ('<video src="/clip.mp4"></video>', "video"),
        ("<ol><li>Step one</li><li>Step two</li></ol>", "list"),
        ("<p>$x=1$</p>", "eq"),
    ],
)
def test_short_structured_article_keeps_configured_body(monkeypatch, settings, markup, kind):
    html = '<article><p>' + "Unrelated teaser. " * 20 + f'</p></article><div id="story">{markup}</div>'
    monkeypatch.setattr(extract_mod, "fetch_html", lambda *_: html)
    monkeypatch.setattr(extract_mod, "feed_blocks", lambda *_: pytest.fail("unexpected feed fallback"))
    monkeypatch.setattr(extract_mod, "jina_blocks", lambda *_: pytest.fail("unexpected text fallback"))
    result = extract_mod.extract(BASE, settings, source_config={"content_selector": "#story"})
    assert result["via"] == "html" and result["chars"] < 300
    assert [b["t"] for b in result["blocks"]] == [kind]


def test_short_structured_feed_body_survives_text_fallback(monkeypatch, settings):
    xml = (
        f"<rss><channel><item><link>{BASE}</link>"
        "<description><![CDATA[<table><tr><td>42</td></tr></table>]]></description>"
        "</item></channel></rss>"
    )
    monkeypatch.setattr(extract_mod, "fetch_html", lambda url, _: "<p>Teaser</p>" if url == BASE else xml)
    monkeypatch.setattr(extract_mod, "jina_blocks", lambda *_: pytest.fail("unexpected text fallback"))
    result = extract_mod.extract(BASE, settings, feed_url="https://example.org/feed.xml")
    assert result["via"] == "feed" and result["chars"] == 2
    assert result["blocks"][0]["rows"] == [["42"]]


def test_short_plain_text_still_uses_fallback(monkeypatch, settings):
    monkeypatch.setattr(extract_mod, "fetch_html", lambda *_: "<p>Teaser</p>")
    full_text = [{"t": "p", "text": "Full article. " * 30}]
    monkeypatch.setattr(extract_mod, "jina_blocks", lambda *_: full_text)
    result = extract_mod.extract(BASE, settings)
    assert result["via"] == "jina" and result["blocks"] == full_text


def test_inline_media_order_lazy_images_and_trailing_figure_kept():
    blocks = html_to_blocks(
        '<article><p>Before<img data-lazy-src="photo.jpg" src="/placeholder.gif">Middle'
        '<video src="/movie.mp4"></video>After</p>'
        '<figure><img src="photo.jpg" alt="Photo"><figcaption>Opening</figcaption></figure>'
        '<picture><source srcset="/small.png 200w, /large.png 800w"><img src="fallback.png"></picture>'
        '<figure><img data-original="/last.jpg"><figcaption>Closing</figcaption></figure></article>',
        base=BASE,
    )
    assert [block["t"] for block in blocks] == ["p", "img", "p", "video", "p", "img", "img"]
    assert [block["text"] for block in blocks if block["t"] == "p"] == ["Before", "Middle", "After"]
    assert blocks[1] == {
        "t": "img", "src": "https://example.org/news/photo.jpg", "alt": "Photo", "caption": "Opening"
    }
    assert blocks[-2]["src"] == "https://example.org/large.png"
    assert blocks[-1]["src"] == "https://example.org/last.jpg" and blocks[-1]["caption"] == "Closing"


def test_large_page_discards_navigation_before_building_the_dom(monkeypatch):
    html = (
        '<html><head><title>Study</title><script>let stub = "<article>"</script></head>\n'
        '<body><nav><nav>Nested</nav>' + '<a href="/intro">Link</a>' * 6000 + '</nav>\n'
        '<main><article><p>First &amp; second</p><svg><title>Ignored</title></svg>'
        '<figure><img src="/fig.png" alt="Result"/><figcaption>Experiment</figcaption></figure>'
        '<table><tr><th>Item</th></tr><tr><td>42</td></tr></table><p>Conclusion</p></article></main>'
        '<footer>End</footer></body></html>'
    )
    soup = extract_mod.BeautifulSoup
    sizes = []

    def capture(page, *args, **kwargs):
        sizes.append(len(page))
        return soup(page, *args, **kwargs)

    monkeypatch.setattr(extract_mod, "BeautifulSoup", capture)
    titles = []
    blocks = html_to_blocks(html, base=BASE, page_titles=titles)
    assert sizes[0] < 500 and "Study" in titles
    assert [b["t"] for b in blocks] == ["p", "img", "table", "p"]
    assert blocks[0]["text"] == "First & second" and blocks[1]["caption"] == "Experiment"
    assert blocks[2]["rows"] == [["42"]]


def test_unclosed_navigation_does_not_cut_the_rest_of_a_large_page():
    markup = '<nav>' + 'x' * 100_000 + '<main><article><p>Still present</p></article></main>'
    assert extract_mod.compact_page(markup) == markup


def test_embedded_video_allowlist_and_bilibili_pages():
    html = (
        '<article><iframe src="about:blank" data-src="//www.youtube-nocookie.com/embed/7ZKQAJSgHsY?autoplay=1"></iframe>'
        '<iframe src="https://youtu.be/7ZKQAJSgHsY"></iframe>'
        '<iframe data-lazy-src="//player.bilibili.com/player.html?bvid=BV1xx411c7mD&amp;page=2"></iframe>'
        '<iframe src="https://www.bilibili.com/video/BV1xx411c7mD?p=3"></iframe>'
        '<iframe src="//player.bilibili.com/player.html?aid=42&amp;page=-4"></iframe>'
        '<iframe src="https://www.youtube.com.untrusted.org/embed/7ZKQAJSgHsY"></iframe>'
        '<iframe src="https://www.youtube.com/embed/invalid"></iframe>'
        '<iframe src="https://other.org/file.mp4"></iframe><iframe srcdoc="bad"></iframe></article>'
    )
    assert html_to_blocks(html, base=BASE) == [
        {"t": "video", "provider": "youtube", "videoId": "7ZKQAJSgHsY"},
        {"t": "video", "provider": "bilibili", "videoId": "BV1xx411c7mD", "page": 2},
        {"t": "video", "provider": "bilibili", "videoId": "BV1xx411c7mD", "page": 3},
        {"t": "video", "provider": "bilibili", "videoId": "av42", "page": 1},
    ]


def test_featured_hero_video_deduplicates_cache_busters_but_keeps_other_files_and_queries():
    blocks = html_to_blocks(
        '<article><header class="entry-header"><video src="/intro.mp4?_=1"></video></header>'
        '<div class="entry-content"><p>Intro</p>'
        '<figure><video poster="/cover.jpg"><source src="/intro.mp4?_=2#t=1"></video>'
        '<figcaption>Opening</figcaption></figure>'
        '<video src="/intro.mp4?clip=2"></video><video><source src="/next.webm"></video>'
        '<uni-media or-mp4-video-url="/last.mp4" video-title="Closing"></uni-media></div></article>',
        base=BASE,
    )
    assert blocks[0] == {
        "t": "video",
        "provider": "file",
        "src": "https://example.org/intro.mp4?_=1",
        "poster": "https://example.org/cover.jpg",
        "caption": "Opening",
    }
    assert blocks[1] == {"t": "p", "text": "Intro"}
    assert [b["src"] for b in blocks[2:]] == [
        "https://example.org/intro.mp4?clip=2", "https://example.org/next.webm", "https://example.org/last.mp4"
    ]
    assert blocks[-1]["caption"] == "Closing"


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)", "data:text/html,unsafe", "file:///tmp/a", "http://127.0.0.1/a",
        "http://[::1]/a", "http://localhost/a", "https://owner@example.org/a",
        "https://example.org:9999/a", "https://example.org\\@evil.org/a", "https://[",
    ],
)
def test_unsafe_article_urls_are_rejected(url):
    assert safe_url(url, BASE) == ""
