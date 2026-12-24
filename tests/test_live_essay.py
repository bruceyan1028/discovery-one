"""Offline checks for the reader payload shared by live and static deployments."""

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import livefeed
from app.api import create_app
from app.reader import live_article
from tests.test_livefeed import _Connection, _item, _record


def test_long_mismatched_text_keeps_both_languages():
    en = ("A sentence! Another sentence. " * 380) + "End of record."
    zh = "这段译文比六千字更长。" * 640
    view = livefeed._view(_item(), {"cnbody": zh, "rawbody": "First.\n\n" + en})
    paragraphs = [b for b in view["blocks"] if b["t"] == "p"]
    assert [b["text"] for b in paragraphs] == ["First.", en, zh]
    assert not any(b.get("text_zh") for b in paragraphs)
    assert [t["label"] for t in view["toc"]] == ["原文", "中文译文"]
    assert "文字版" in view["note"]


def test_collector_limit_and_empty_body_have_clear_notes():
    assert "不完整" in livefeed._view(_item(), {"rawbody": "a" * 15000})["note"]
    assert "摘要" in livefeed._view(_item(), {"analysis": "这是模型解读。"})["note"]
    assert "摘要" in livefeed._view(_item(), {"rawbody": "摘要"})["note"]
    cn = livefeed._view(_item(), {"cnbody": "仅中文。"})
    assert "中文译文" in cn["note"] and cn["blocks"][-1]["text"] == "仅中文。"


def test_old_record_restores_marked_headings_and_file_urls():
    view = livefeed._view(
        _item(),
        {
            "analysis": "## 概述 || Overview\n生成的解读。",
            "rawbody": "## One\n\nhttps://cdn.example.org/One.MP4?sig=Ab\n\nAfter.",
        },
    )
    assert [b["t"] for b in view["blocks"]] == ["h", "h", "p", "h", "h", "video", "p"]
    assert view["blocks"][1]["level"] == 3 and not view["blocks"][1]["num"]
    assert view["blocks"][-2]["src"].endswith("One.MP4?sig=Ab")
    assert view["toc"][0]["label"].startswith("AI 解读")
    assert view["toc"][-1]["label"] == "One"
    assert [b["id"] for b in view["blocks"] if b.get("num")] == [t["id"] for t in view["toc"]]
    assert len({t["id"] for t in view["toc"]}) == 3


def test_nested_media_has_no_duplicate_cover_or_unsafe_embeds():
    img = "https://example.com/graph.jpg"
    media = {
        "images": [{"url": img, "caption": "Figure 1"}, {"url": img}, {"url": "data:text/invalid"}],
        "videos": [
            {"embedUrl": "https://www.youtube-nocookie.com/embed/7ZKQAJSgHsY"},
            {"url": "https://www.youtube.com/watch?v=7ZKQAJSgHsY"},
            {"url": "https://evil.example.com/embed/7ZKQAJSgHsY"},
        ],
    }
    view = livefeed._view(_item(cover=img), {"rawbody": "Hello.", "media": json.dumps(json.dumps(media))})
    assert [b["t"] for b in view["blocks"]] == ["h", "p", "h", "img", "video"]
    assert view["blocks"][-1]["videoId"] == "7ZKQAJSgHsY"
    assert view["blocks"][-2]["caption"] == "Figure 1"


def test_stored_blocks_retain_structure_and_skip_network(monkeypatch, settings):
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: pytest.fail("already structured"))
    blocks = [
        {"t": "h", "text": "Title"},
        {"t": "h", "text": "Results", "level": 3},
        {"t": "p", "text": "Repeated."},
        {"t": "p", "text": "Repeated."},
        {"t": "list", "items": ["Unique.", "Another."]},
        {"t": "code", "text": "    print(3)\n", "truncated": True},
    ]
    view = livefeed._view(
        _item(),
        {
            "media": {"blocks": blocks},
            "rawbody": "Repeated.\n\nRepeated.\n\nUnique.\n\nAnother.",
            "cnbody": "甲。\n\n乙。\n\n丙。\n\n丁。",
        },
        settings=settings,
    )
    body = view["blocks"]
    assert "截断" in view["note"]
    assert body[1]["title"] == "Results" and body[1]["level"] == 3
    assert not body[2].get("text_zh") and not body[3].get("text_zh")
    assert body[4]["items_zh"] == ["丙。", "丁。"]
    assert body[5]["text"] == "    print(3)\n"
    assert [b["text"] for b in body[-2:]] == ["甲。", "乙。"]


def test_detail_reuses_record_html_offline(monkeypatch, settings):
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: pytest.fail("stored HTML"))
    html = """<article><h1>Title</h1><p>This is the <a href="/doc">full reference</a>.</p>
        <pre><code>if x:
    run()</code></pre><table><tr><th>Version</th></tr><tr><td>1</td></tr></table></article>"""
    view = livefeed._view(_item(), {"rawbody": html}, settings=settings)
    blocks = view["blocks"]
    assert [b["t"] for b in blocks] == ["h", "p", "code", "table"]
    assert blocks[1]["inlines"][1]["href"] == "https://example.com/doc"
    assert blocks[2]["text"].endswith("    run()")
    assert blocks[3]["rows"] == [["1"]]


def test_api_enriches_once_after_releasing_connection(settings, seeded_db, monkeypatch):
    original = "A longer paragraph about the impact of coastal winds on electric generation."
    row = _record("reader-sample", "example", "sample", "Title", None, rawbody=original, cnbody="已有译文。")
    events = []

    class Connection(_Connection):
        def close(self):
            events.append("closed")

    def page(url, cfg):
        events.append((url, cfg.fetch_timeout))
        return f'<article><p>{original}</p><iframe src="https://www.youtube.com/embed/7ZKQAJSgHsY"></iframe></article>'

    monkeypatch.setattr(livefeed, "connect", lambda: Connection([row]))
    monkeypatch.setattr(livefeed, "_view_cache", {})
    monkeypatch.setattr(live_article, "fetch_html", page)
    client = TestClient(create_app(settings, database=seeded_db))
    path = "/data/live-view/reader-sample"
    first = client.get(path)
    assert first.status_code == 200 and first.json() == client.get(path).json()
    assert events == ["closed", (row["url"], 4)]
    blocks = first.json()["view"]["blocks"]
    assert blocks[1]["text_zh"] == "已有译文。"
    assert blocks[-1]["t"] == "video" and blocks[-1]["videoId"] == "7ZKQAJSgHsY"


def test_refresh_keeps_diagrams_on_text_fallback_only_for_same_public_article(settings, monkeypatch):
    original = "A longer paragraph about impact on the electricity grid. " * 6
    row = _record("figures", "News", "wire", "Grid", None, published="1798056000000", rawbody=original)
    rich = f'<article><p>{original}</p><img src="/chart.jpg" width="800" height="450"><p>Data</p></article>'
    revised = f"<article><p>{original}</p><p>Updated data from the publisher.</p></article>"
    pages = iter([rich, None, revised, rich, None])
    monkeypatch.setattr(livefeed, "connect", lambda: _Connection([row]))
    monkeypatch.setattr(livefeed, "_view_cache", {})
    monkeypatch.setattr(livefeed, "VIEW_TTL", 0)
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: next(pages))
    first = livefeed.live_view("figures", settings=settings)
    assert first["readerSource"] == "source" and any(b["t"] == "img" for b in first["blocks"])
    assert livefeed.live_view("figures", settings=settings) == first
    edited = livefeed.live_view("figures", settings=settings)
    assert edited["readerSource"] == "source" and not any(b["t"] == "img" for b in edited["blocks"])
    assert livefeed.live_view("figures", settings=settings) == first
    row["url"] = "https://example.org/another"
    assert livefeed.live_view("figures", settings=settings)["readerSource"] == "text"


@pytest.mark.parametrize(
    "page", [None, "<article><p>Login required.</p></article>", "<p>Wrong story.</p>" * 50]
)
def test_failed_or_unrelated_source_preserves_stored_copy(page, monkeypatch, settings):
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: page)
    body = "Wind energy and electric generation. " * 8
    view = livefeed._view(_item(), {"rawbody": body}, settings=settings)
    assert view["blocks"][-1]["text"] == body.strip()
    assert "文字版" in view["note"]


def test_demo_and_other_kinds_never_fetch(monkeypatch, settings):
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: pytest.fail("unexpected network"))
    livefeed._view(_item(), {"rawbody": "Original."}, settings=replace(settings, demo_mode=True))
    for kind in ("video", "podcast", "paper", "hn", "xhs", "x"):
        livefeed._view(_item(cat=kind), {"rawbody": "Original."}, settings=settings)


@pytest.mark.parametrize("category", ["article", "wechat"])
def test_collection_can_refresh_public_pages_alongside_demo_workbench(monkeypatch, category):
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.delenv("MYSQL_HOST", raising=False)
    monkeypatch.delenv("LIVE_READER_FETCH", raising=False)
    calls = []
    para = "A real collected paragraph about the launch."

    def page(url, cfg):
        calls.append((url, cfg.fetch_timeout, cfg.fetch_max_redirects))
        return f"<article><p>{para}</p><pre>print(1)</pre></article>"

    monkeypatch.setattr(live_article, "fetch_html", page)
    item = _item(cat=category)

    def source():
        cfg = live_article.Settings.from_env()
        assert cfg.demo_mode
        result = livefeed._view(item, {"rawbody": para}, settings=cfg)
        assert result["readerRev"] == live_article.EXTRACT_REV
        return result["readerSource"]

    assert source() == "text"
    monkeypatch.setenv("MYSQL_HOST", "collection.example")
    assert source() == "source"
    monkeypatch.setenv("LIVE_READER_FETCH", "0")
    assert source() == "text"
    assert calls == [(item["url"], 4, 2)]


def test_media_only_blocks_do_not_displace_stored_text():
    media = {
        "blocks": [{"t": "img", "src": "https://example.com/graph.png"}],
        "videos": [{"url": "https://example.com/demo.mp4?_=2"}, {"url": "https://example.com/b.webm"}],
    }
    row = {
        "rawbody": "First.\n\nhttps://example.com/demo.mp4?_=1\n\nLast.",
        "cnbody": "第一段。\n\n末段。",
        "media": media,
    }
    body = livefeed._view(_item(), row)["blocks"]
    assert [b["text_zh"] for b in body if b["t"] == "p"] == ["第一段。", "末段。"]
    assert [b["src"] for b in body if b["t"] == "video"] == [
        "https://example.com/demo.mp4?_=1", "https://example.com/b.webm"
    ]
    assert sum(b["t"] == "img" for b in body) == 1


def test_enrichment_retains_standalone_media_absent_from_webpage(settings, monkeypatch):
    para = "An article with enough real text to identify it."
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: f"<article><p><strong>{para}</strong></p></article>")
    row = {"rawbody": para + "\n\nhttps://example.com/old.mp4", "cnbody": "旧译文。\n\nhttps://example.com/old.mp4"}
    blocks = livefeed._view(_item(), row, settings=settings)["blocks"]
    assert blocks[1]["inlines"][0]["bold"] and blocks[1]["text_zh"] == "旧译文。"
    assert blocks[-1]["t"] == "video" and blocks[-1]["src"].endswith("old.mp4")


def test_translation_markers_and_decimals_are_not_interchangeable():
    blocks = [
        {"t": "h", "text": "Method", "text_zh": "已有标题"},
        {"t": "p", "text": "Score 12"},
        {"t": "list", "items": ["Step A", "Step B"], "items_zh": ["已有第一步", ""]},
    ]
    row = {
        "rawbody": "## Method\n\nScore 1.2\n\nStep A\n\nStep B",
        "cnbody": "## 方法\n\n得分 1.2\n\n第一步\n\n第二步",
        "media": {"blocks": blocks},
    }
    body = livefeed._view(_item(), row)["blocks"]
    assert body[1]["title_zh"] == "已有标题"
    assert not body[2]["text_zh"]
    assert body[3]["items_zh"] == ["已有第一步", "第二步"]
    assert body[-1]["text"] == "得分 1.2"


def test_short_generic_matching_phrase_cannot_replace_the_record(settings, monkeypatch):
    page = "<article><p>Read on.</p><p>" + "Unrelated text. " * 100 + "</p></article>"
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: page)
    view = livefeed._view(_item(), {"rawbody": "Read on."}, settings=settings)
    assert view["blocks"][-1]["text"] == "Read on."


def test_quote_spacing_is_not_a_translation_change():
    body = [{"t": "quote", "text": "“Our results matter.”"}]
    assert not live_article._translate_existing(body, ["“ Our results matter. ”"], ["“结果很重要。”"])
    assert body[0]["text_zh"] == "“结果很重要。”"


def test_embedded_short_text_and_escaped_caption():
    html = """<article>简短导语。<iframe src="https://youtube.com/embed/7ZKQAJSgHsY"
        title="ITU&amp;apos;s AI for Good"></iframe></article>"""
    body = livefeed._view(_item(), {"rawbody": html})["blocks"]
    assert body[1]["text"] == "简短导语。"
    assert body[-1]["caption"] == "ITU's AI for Good"


def test_media_deduplication_does_not_collapse_repeated_prose():
    file = "https://example.com/demo.mp4"
    row = {"rawbody": f"Again.\n\nAgain.\n\n{file}?_=1\n\n{file}?_=2"}
    body = livefeed._view(_item(), row)["blocks"]
    assert [b["t"] for b in body] == ["h", "p", "p", "video"]
    assert body[-1]["src"] == file + "?_=1"
    html = "<p>Again.</p><p>Again.</p>"
    assert len([b for b in live_article.html_to_blocks(html) if b["t"] == "p"]) == 2


def test_plain_text_table_can_be_recovered_from_html(settings, monkeypatch):
    html = "<table><tr><th>Material</th><th>Weight</th></tr><tr><td>Paper</td><td>500g</td></tr></table>"
    monkeypatch.setattr(live_article, "fetch_html", lambda *_: html)
    body = livefeed._view(_item(), {"rawbody": "Material Weight Paper 500g"}, settings=settings)["blocks"]
    assert body[-1]["rows"] == [["Paper", "500g"]]


def test_collector_anchors_restore_figures_inside_translated_text():
    row = {
        "rawbody": "First paragraph. More text.\n\n## Results\n\nLast paragraph.",
        "cnbody": "首段。\n\n## 结果\n\n末段。",
        "media": {"images": [
            {"url": "https://example.com/c.png", "afterHeading": "Results"},
            {"url": "https://example.com/a.png", "afterText": "First paragraph."},
            {"url": "https://example.com/b.png", "after_text": "First paragraph."},
            {"url": "https://example.com/b.png", "afterHeading": "Results"},
            {"url": "javascript:alert(1)", "afterText": "First"},
        ]},
    }
    body = livefeed._view(_item(), row)["blocks"]
    assert [b["t"] for b in body] == ["h", "p", "img", "img", "h", "img", "p"]
    assert [b["src"].split("/")[-1] for b in body if b["t"] == "img"] == ["a.png", "b.png", "c.png"]
    assert (body[1]["text_zh"], body[4]["title_zh"], body[-1]["text_zh"]) == ("首段。", "结果", "末段。")


def test_embedded_html_retains_charts_between_translated_paragraphs():
    html = """<article><h1>Title</h1><p>The first paragraph.</p>
        <img src="/plot.png" alt="Plot"/><p>The second paragraph.</p>
        <table><tr><th>Item</th></tr><tr><td>42</td></tr></table>
        <p>The final paragraph.</p></article>"""
    row = {
        "rawbody": html, "cnbody": "第一段。\n\n第二段。\n\n最后一段。",
        "media": {"images": [
            {"url": "https://example.com/plot.png", "afterText": "The first"},
            {"url": "https://example.com/detail.png", "afterText": "The final"},
        ]},
    }
    body = livefeed._view(_item(), row)["blocks"]
    assert [b["t"] for b in body] == ["h", "p", "img", "p", "table", "p", "img"]
    assert [b["text_zh"] for b in body if b["t"] == "p"] == ["第一段。", "第二段。", "最后一段。"]
    assert body[2]["alt"] == "Plot" and body[4]["rows"] == [["42"]]


@pytest.mark.parametrize("swapped", [False, True])
def test_wordpress_attachment_keeps_the_inline_figure_and_its_caption(swapped):
    root = "https://example.com/wp-content/uploads/2026/12/"
    inline, saved = root + "result-1500x800-1.jpg", root + "result-1500x800-1-1024x546.jpg"
    if swapped:
        inline, saved = saved, inline
    row = {
        "rawbody": f'<article><p>Intro.</p><img alt="Result" src="{inline}"><p>End.</p></article>',
        "cnbody": "导语。\n\n结尾。",
        "media": {"images": [
            {"url": saved, "afterText": "End.", "caption": "Figure 1"},
            {"url": saved + "?page=2", "afterText": "End."},
            {"url": saved.replace("example.com", "elsewhere.example"), "afterText": "End."},
        ]},
    }
    body = livefeed._view(_item(), row)["blocks"]
    assert [b["t"] for b in body] == ["h", "p", "img", "p", "img", "img"]
    assert body[2]["src"] == inline and body[2]["alt"] == "Result" and body[2]["caption"] == "Figure 1"
    assert [b["text_zh"] for b in body if b["t"] == "p"] == ["导语。", "结尾。"]


def test_distinct_non_wordpress_figure_names_remain_separate():
    url = "https://example.com/figures/plot.jpg"
    other = url.replace(".jpg", "-800x600.jpg")
    row = {
        "rawbody": f'<article><p>Intro.</p><img src="{url}"><p>End.</p></article>',
        "media": {"images": [{"url": other, "afterText": "End."}]},
    }
    body = livefeed._view(_item(), row)["blocks"]
    assert [b["src"] for b in body if b["t"] == "img"] == [url, other]


def test_repeated_wordpress_byline_keeps_distinct_captioned_figures():
    root = "https://example.com/wp-content/uploads/"
    body = [
        {"t": "img", "src": root + "author-100x100.jpg", "alt": "Author"},
        {"t": "p", "text": "Story"},
        {"t": "img", "src": root + "author.jpg", "alt": "Author"},
        {"t": "img", "src": root + "chart-300x200.jpg", "alt": "Chart", "caption": "Inset"},
        {"t": "img", "src": root + "chart.jpg", "alt": "Chart", "caption": "Results"},
    ]
    assert not live_article._attachments({}, body, [])
    assert [b.get("src", "")[len(root):] for b in body] == ["", "author.jpg", "chart-300x200.jpg", "chart.jpg"]
