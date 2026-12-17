from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace

import pytest

from app import gtranslate
from app.reader import view as view_mod
from app.reader.extract import EXTRACT_REV
from app.reader.translate import translate_blocks, untranslated
from app.reader.view import _essay_blocks, _essay_note, build_view, ensure_view
from app.util import now_ms


def _view(settings, blocks, *, cat="article", **fields):
    row = {"signal_id": "item", "title": "My article", "summary": "A summary.", **fields}
    return build_view(row, blocks, settings=settings, cat=cat, source={"name": "Journal"})


def test_essay_preserves_rich_blocks_and_generates_matching_heading_anchors(settings):
    blocks = [
        {"t": "h", "level": 1, "text": "My article"},
        {"t": "h", "text": "  "},
        {"t": "h", "level": 3, "text": "Results", "text_zh": "结果"},
        {
            "t": "p",
            "text": "Read more",
            "text_zh": "了解更多",
            "inlines": [{"text": "Read ", "bold": True}, {"text": "more", "href": "https://example.org/doc"}],
        },
        {"t": "quote", "text": "Tip", "inlines": [{"text": "Tip", "italic": True}]},
        {"t": "img", "src": "/img/demo.png", "alt": "Chart", "caption": "Results"},
        {"t": "table", "head": ["Score"], "rows": [["0.7"]], "caption": "Scores"},
        {"t": "code", "text": "if ready:\n    print(0)\n", "language": "python"},
        {"t": "eq", "text": "x = 1"},
        {"t": "h", "title": "Conclusion", "title_zh": "结论"},
        {"text": "Legacy paragraph."},
    ]
    original = deepcopy(blocks)
    view = _view(settings, blocks)
    rendered = view["blocks"]
    assert view["readerRev"] == EXTRACT_REV
    assert blocks == original
    assert rendered[0] == {
        "t": "h",
        "id": "item-1",
        "num": "01",
        "title": "Results",
        "title_zh": "结果",
        "level": 3,
    }
    assert rendered[1] == original[3]
    assert rendered[2]["inlines"] == original[4]["inlines"]
    assert rendered[3:7] == original[5:9]
    assert rendered[-2]["level"] == 2
    assert rendered[-1]["t"] == "p"
    assert view["toc"] == [
        {"id": "item-1", "num": "01", "label": "Results"},
        {"id": "item-2", "num": "02", "label": "Conclusion"},
    ]
    assert _essay_blocks(rendered, "item") == rendered


def test_list_alignment_and_unsafe_links():
    blocks = _essay_blocks(
        [
            {
                "t": "list",
                "items": ["Docs", "", "Example"],
                "ordered": True,
                "itemInlines": [
                    [{"text": "Docs", "href": "https://example.org/", "bold": True}],
                    [],
                    [{"text": "Example", "href": "javascript:void(0)", "code": True}],
                ],
                "items_zh": ["文档", "跳过", ""],
            },
            {"t": "list", "items": ["one"], "items_zh": ["一", "二"], "itemInlines": [[{"text": "wrong"}]]},
            {
                "t": "quote",
                "text": "Click",
                "inlines": [{"text": "Click", "href": "data:text/html,demo", "html": "ignored"}],
            },
            {"t": "p", "text": "Whole paragraph", "inlines": [{"text": "Whole"}]},
        ],
        "item",
    )
    assert blocks[0] == {
        "t": "list",
        "ordered": True,
        "items": ["Docs", "Example"],
        "items_zh": ["文档", ""],
        "itemInlines": [
            [{"text": "Docs", "href": "https://example.org/", "bold": True}],
            [{"text": "Example", "code": True}],
        ],
    }
    assert blocks[1] == {"t": "list", "items": ["one"], "ordered": False}
    assert blocks[2]["inlines"] == [{"text": "Click"}]
    assert "inlines" not in blocks[3] and blocks[3]["text"] == "Whole paragraph"


def test_video_keeps_only_allowed_provider_fields():
    video = {"t": "video", "provider": "youtube", "videoId": "3GC2Km67WVk", "caption": "Demo"}
    file = {
        "t": "video",
        "provider": "file",
        "src": "https://example.org/movie.MP4?x=4",
        "poster": "https://example.org/p.jpg",
    }
    bilibili = {"t": "video", "provider": "bilibili", "videoId": "BV1xx411c7mD", "page": 2}
    rendered = _essay_blocks(
        [
            {
                **video,
                "src": "https://other.example.org",
                "embedUrl": "ignored",
                "poster": "data:image/svg+xml,bad",
            },
            file,
            bilibili,
            {**bilibili, "videoId": "av42", "page": -1},
        ],
        "item",
    )
    assert rendered == [video, file, bilibili, {**bilibili, "videoId": "av42", "page": 1}]


def test_essay_drops_malformed_objects_and_disallowed_media():
    blocks = [
        None,
        {"t": "video", "provider": "other", "videoId": "3GC2Km67WVk"},
        {"t": "video", "provider": "youtube", "videoId": "3GC2Km67WVk?other"},
        {"t": "video", "provider": "bilibili", "videoId": "BV123"},
        {"t": "video", "provider": "file", "src": "https://example.org/?file.mp4"},
        {"t": "video", "provider": "file", "src": "/video.mp4"},
        {"t": "video", "provider": ["youtube"], "videoId": []},
        {"t": "list", "items": "wrong shape"},
        {"t": "table", "head": {}, "rows": [None]},
    ]
    for value in (
        "javascript:alert(1)",
        "file:///x.mp4",
        "//example.org/a.mp4",
        "/\\example.org/a.mp4",
        "https://[",
    ):
        blocks.extend([{"t": "video", "provider": "file", "src": value}, {"t": "img", "src": value}])
    assert _essay_blocks(blocks, "item") == []


def test_essay_notes_distinguish_summary_partial_body_and_truncation(settings):
    intro = {"t": "p", "text": "A summary."}
    table = {"t": "table", "rows": [[0, None, "0.5"]]}
    assert "摘要" in _view(settings, [intro])["note"]
    assert "未获取到正文" in _view(settings, [], summary="")["note"]
    assert "不完整" in _essay_note([intro], status="partial")
    full = _view(settings, [intro, table], cat="wechat")
    assert not full["note"]
    assert full["blocks"][1]["rows"] == [["0", "", "0.5"]]
    limited = _view(settings, [intro, {**table, "truncated": True}])
    assert "截断" in limited["note"] and limited["blocks"][-1]["truncated"]


def _insert_essay(db, sid="structured-demo", **fields):
    db.insert(
        "signals",
        {
            "signal_id": sid,
            "source_id": "source",
            "url": "https://example.org/news",
            "url_key": sid,
            "dedup_key": sid,
            "title": "Article",
            "content_type": "article",
            "relevance": 1.0,
            "summary": "First sentence. Another sentence.",
            "published_at": now_ms(),
            "fetched_at": now_ms(),
            **fields,
        },
    )
    return sid


@pytest.mark.parametrize("initial", [None, {"blocks": [{"t": "p", "text": "First sentence. Another sentence."}]}])
@pytest.mark.parametrize("retry_via", ["worker", "detail"])
def test_essay_retry_after_cooldown_replaces_summary_once(db, settings, monkeypatch, initial, retry_via):
    clock = now_ms()
    sid = _insert_essay(db, content_type="wechat" if retry_via == "worker" else "article")
    monkeypatch.setattr(view_mod, "now_ms", lambda: clock)
    calls = []
    complete = [{"t": "code", "text": "print(42)", "language": "py"}]

    def fetch(*args, signal_id, **kwargs):
        calls.append(signal_id)
        return initial if len(calls) == 1 else {"blocks": complete}

    monkeypatch.setattr(view_mod, "extract", fetch)
    assert view_mod.extract_pending(db, settings)["extracted"] == 1
    saved = db.query_one("SELECT extract_status, extracted_at FROM signals")
    assert saved == {"extract_status": "summary", "extracted_at": clock}
    clock += view_mod.ESSAY_RETRY_MS - 1
    assert "摘要" in ensure_view(db, settings, sid, translate=False)["note"]
    assert view_mod.extract_pending(db, settings)["extracted"] == 0
    assert calls == [sid]

    clock += 1
    if retry_via == "worker":
        assert view_mod.extract_pending(db, settings)["extracted"] == 1
    result = ensure_view(db, settings, sid, translate=False)
    assert result["blocks"] == complete and not result["note"]
    assert view_mod.extract_pending(db, settings)["extracted"] == 0
    assert calls == [sid, sid]
    assert db.query_one("SELECT extract_status, extract_rev FROM signals") == {
        "extract_status": "ok", "extract_rev": EXTRACT_REV,
    }


def test_failed_upgrade_keeps_body_until_retry_and_yields_to_new_work(db, settings, monkeypatch):
    clock = now_ms()
    monkeypatch.setattr(view_mod, "now_ms", lambda: clock)
    previous = [{"t": "p", "text": "Original text. " * 32}]
    old = _insert_essay(db, body=json.dumps(previous), extract_rev=EXTRACT_REV - 1, extract_status="ok")
    calls = []

    def fetch(*args, signal_id, **kwargs):
        calls.append(signal_id)
        return None if len(calls) == 1 else {"blocks": [{"t": "p", "text": "Complete text. " * 32}]}

    monkeypatch.setattr(view_mod, "extract", fetch)
    assert view_mod.extract_pending(db, settings, limit=1)["extracted"] == 1
    row = db.query_one("SELECT body, extract_rev, extract_status, extracted_at FROM signals")
    assert json.loads(row["body"]) == previous and row["extract_rev"] == EXTRACT_REV - 1
    assert row["extract_status"] == "partial" and row["extracted_at"] == clock
    assert ensure_view(db, settings, old, translate=False)["blocks"][0]["text"] == previous[0]["text"]
    assert view_mod.extract_pending(db, settings, limit=1)["extracted"] == 0 and calls == [old]
    clock += view_mod.ESSAY_RETRY_MS
    new = _insert_essay(db, "new", published_at=now_ms() - 10_000)
    view_mod.extract_pending(db, settings, limit=1)
    assert calls == [old, new]
    view_mod.extract_pending(db, settings, limit=1)
    assert calls == [old, new, old]
    row = db.query_one("SELECT extract_rev, extract_status FROM signals WHERE signal_id=?", (old,))
    assert row == {"extract_rev": EXTRACT_REV, "extract_status": "ok"}


def test_existing_failed_essay_retries_even_with_current_cached_body(db, settings, monkeypatch):
    sid = _insert_essay(
        db, extract_status="failed", extract_rev=EXTRACT_REV,
        body=json.dumps([{"t": "p", "text": "Temporary notice."}]),
        view_meta=json.dumps({"kind": "essay", "readerRev": EXTRACT_REV, "blocks": []}),
    )
    calls = []

    def fetch(*args, signal_id, **kwargs):
        calls.append(signal_id)
        return {"blocks": [{"t": "p", "text": "A complete article."}]}

    monkeypatch.setattr(view_mod, "extract", fetch)
    view_mod.extract_pending(db, settings)
    assert calls == [sid]
    assert ensure_view(db, settings, sid)["blocks"][0]["text"] == "A complete article."


def test_summary_retry_excludes_platforms_demo_and_missing_url(db, settings, monkeypatch):
    monkeypatch.setattr(view_mod, "extract", lambda *_a, **_kw: pytest.fail("unexpected network request"))
    fields = {"extract_status": "summary", "extract_rev": EXTRACT_REV, "extracted_at": 0}
    _insert_essay(db, "platform", content_type="podcast", **fields)
    _insert_essay(db, "paper", content_type="paper", **fields)
    _insert_essay(db, "missing-url", url="", **fields)
    assert view_mod.extract_pending(db, settings)["extracted"] == 0
    _insert_essay(db, "demo", **fields)
    assert view_mod.extract_pending(db, replace(settings, demo_mode=True))["extracted"] == 0


def test_ensure_view_keeps_essay_structure_on_cache_hit_and_updates_notes(db, settings):
    sid = _insert_essay(db)
    summary = ensure_view(db, settings, sid, translate=False, prefetched={sid: None})
    assert "摘要" in summary["note"]
    blocks = [{"t": "h", "text": "Chapter"}, {"t": "code", "text": "print('demo')", "language": "python"}]
    db.update("signals", {"signal_id": sid}, {"extract_rev": 0})
    view = ensure_view(db, settings, sid, translate=False, prefetched={sid: {"blocks": blocks}})
    assert not view["note"] and view["blocks"][1] == blocks[1]
    assert ensure_view(db, settings, sid) == view
    stored = db.query_one("SELECT body FROM signals WHERE signal_id=?", (sid,))
    assert json.loads(stored["body"]) == blocks

    # Rebuilding a translation is not a re-extraction. If the subsequent
    # fetch fails, the existing structured content remains available.
    db.update("signals", {"signal_id": sid}, {"extract_rev": 0})
    ensure_view(db, settings, sid, translate=False, rebuild=True)
    fallback = ensure_view(db, settings, sid, translate=False, prefetched={sid: None})
    assert fallback["blocks"] == view["blocks"] and "不完整" in fallback["note"]
    stored = db.query_one("SELECT body, extract_rev FROM signals WHERE signal_id=?", (sid,))
    assert json.loads(stored["body"]) == blocks and stored["extract_rev"] == 0


def test_reextract_reuses_only_unambiguous_whole_translations(db, settings):
    old = [
        {"t": "p", "text": "Read docs.", "text_zh": "阅读文档。"},
        {"t": "h", "text": "Results", "text_zh": "结果"},
        {"t": "quote", "text": "It works!", "text_zh": "可行！"},
        {"t": "p", "text": "Score: 1.0", "text_zh": "得分为一"},
        {"t": "p", "text": "Old duplicate", "text_zh": "旧版重复"},
        {"t": "quote", "text": "Old duplicate"},
        {"t": "h", "text": "New duplicate", "text_zh": "新版重复"},
        {"t": "p", "text": "Already translated", "text_zh": "旧译文"},
        {"t": "p", "text": "Run git", "text_zh": "运行 Git"},
    ]
    sid = _insert_essay(db, body=json.dumps(old), extract_rev=0, extract_status="ok")
    fresh = [
        {"t": "h", "text": "Results", "level": 3},
        {"t": "quote", "text": "It works!"},
        {"t": "p", "text": "Read docs.", "inlines": [{"text": "Read docs.", "href": "https://example.org/"}]},
        {"t": "p", "text": "Score: 10"},
        {"t": "p", "text": "Old duplicate"},
        {"t": "h", "text": "New duplicate"},
        {"t": "p", "text": "New duplicate"},
        {"t": "p", "text": "Already translated", "text_zh": "新译文"},
        {"t": "p", "text": "Run git", "inlines": [{"text": "Run "}, {"text": "git", "code": True}]},
    ]
    original = deepcopy(fresh)
    view = ensure_view(db, settings, sid, translate=False, prefetched={sid: {"blocks": fresh}})
    assert fresh == original
    assert view["blocks"][0]["title_zh"] == "结果"
    assert view["blocks"][2]["inlines"] == original[2]["inlines"]
    stored = db.query_one("SELECT body, extract_rev FROM signals WHERE signal_id=?", (sid,))
    assert stored["extract_rev"] == EXTRACT_REV
    assert json.loads(stored["body"]) == [
        {**original[0], "text_zh": "结果"},
        {**original[1], "text_zh": "可行！"},
        {**original[2], "text_zh": "阅读文档。"},
        *original[3:],
    ]


def test_reextract_rejects_a_login_notice_without_advancing_revision(db, settings):
    old = [{"t": "p", "text": "This is a full article. " * 30, "text_zh": "完整译文"}]
    cover = "https://example.org/article.png"
    sid = _insert_essay(
        db, body=json.dumps(old), view_meta=json.dumps({"kind": "essay", "cover": cover}),
        extract_rev=0, extract_status="ok",
    )
    login = {"blocks": [{"t": "p", "text": "Sign in to continue."}], "cover": "https://example.org/login.png"}
    view = ensure_view(db, settings, sid, translate=False, prefetched={sid: login})
    assert view["blocks"] == old and "不完整" in view["note"]
    assert view["cover"] == cover
    stored = db.query_one("SELECT body, extract_rev FROM signals WHERE signal_id=?", (sid,))
    assert json.loads(stored["body"]) == old and stored["extract_rev"] == 0

    fresh = [{"t": "list", "items": ["A detailed finding. " * 14, "A second finding. " * 10]}]
    retried = ensure_view(db, settings, sid, translate=False, prefetched={sid: {"blocks": fresh}})
    assert not retried["note"] and retried["blocks"][0]["items"] == fresh[0]["items"]
    stored = db.query_one("SELECT body, extract_rev FROM signals WHERE signal_id=?", (sid,))
    assert json.loads(stored["body"]) == fresh and stored["extract_rev"] == EXTRACT_REV


def test_only_whole_prose_is_translated_without_editing_original_spans(monkeypatch, settings):
    blocks = [
        {"t": "p", "text": "Read docs", "inlines": [{"text": "Read docs", "href": "https://example.org/"}]},
        {"t": "p", "text": "Run git", "inlines": [{"text": "Run "}, {"text": "git", "code": True}]},
        {"t": "video", "text": "Video caption", "provider": "youtube", "videoId": "3GC2Km67WVk"},
        {"t": "code", "text": "print(42)"},
        {"t": "eq", "text": "E=mc^2"},
        {"t": "p", "text": "x" * 1201},
    ]
    original = deepcopy(blocks)
    assert untranslated(blocks) == [0]

    def fake(texts):
        assert texts == ["Read docs"]
        return ["完整译文" * 550]

    monkeypatch.setattr(gtranslate, "translate_texts", fake)
    assert translate_blocks(blocks, replace(settings, google_translate=True), use_llm=False)
    assert blocks == [{**original[0], "text_zh": "完整译文" * 550}, *original[1:]]


def test_paper_does_not_lose_lists_tables_or_equations_following_abstract(settings):
    abstract = "The abstract has a short explanation of this paper."
    blocks = [
        {"t": "p", "text": abstract},
        {"t": "list", "items": ["First", "Second"]},
        {"t": "eq", "text": "x = 1"},
        {"t": "table", "head": ["Score"], "rows": [["0.7"]], "caption": "Scores"},
    ]
    paper = _view(settings, blocks, cat="paper", summary=abstract)
    assert paper["kind"] == "paper"
    assert paper["body"][1:] == blocks[1:]


def test_lead_video_survives_title_deduplication_with_real_subheading(settings):
    from app.reader.extract import html_to_blocks

    raw = html_to_blocks(
        '<article><div class="entry-header"><video src="/demo.webm"></video></div>'
        '<h1>AI</h1><h2>AI methods</h2><ol><li><a href="/doc">Details</a></li></ol></article>',
        base="https://example.org/article",
    )
    view = _view(settings, raw, title="AI")
    assert [b["t"] for b in view["blocks"]] == ["video", "h", "list"]
    assert view["toc"][0]["label"] == "AI methods"
    assert view["blocks"][-1]["itemInlines"][0][0]["href"] == "https://example.org/doc"
