from __future__ import annotations

from fastapi.testclient import TestClient

from app.api import create_app
from app.reader.extract import html_to_blocks, summary_blocks
from app.reader.view import build_view, ensure_view
from app.util import now_ms
from tests.conftest import make_settings

SAMPLE = (
    "<html><body><nav>menu</nav><article><h1>Title</h1>"
    "<p>First paragraph long enough to keep in the blocks list.</p>"
    "<script>bad()</script><h2>Section</h2>"
    "<p>Second paragraph long enough to keep as well.</p></article></body></html>"
)


def _row(db):
    return db.query_one(
        "SELECT s.*, src.name AS src_name, src.type AS src_type, src.config AS src_config "
        "FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
        "ORDER BY s.published_at DESC LIMIT 1"
    )


def test_html_to_blocks_strips_chrome():
    blocks = html_to_blocks(SAMPLE)
    texts = [block["text"] for block in blocks]
    assert any("First paragraph" in text for text in texts)
    assert all("menu" not in text for text in texts)
    assert any(block["t"] == "h" for block in blocks)


def test_summary_blocks_split_sentences():
    blocks = summary_blocks("第一句足够长可以成为段落内容。第二句也足够长可以成为段落内容。")
    assert len(blocks) == 2
    assert blocks[0]["t"] == "p"


def test_build_view_shapes(seeded_db, settings):
    row = _row(seeded_db)
    blocks = [
        {"t": "p", "text": "A paragraph long enough to keep."},
        {"t": "h", "text": "Heading"},
        {"t": "p", "text": "Another paragraph long enough to keep."},
    ]
    essay = build_view(row, blocks, cat="article", source={"name": "OpenAI News", "config": {}}, settings=settings)
    assert essay["kind"] == "essay"
    assert essay["toc"] and essay["toc"][0]["label"] == "Heading"
    assert essay["blocks"][0]["t"] == "p"

    paper = build_view(row, blocks, cat="paper", source={"name": "arXiv"}, settings=settings)
    assert paper["kind"] == "paper"
    assert paper["body"]

    thread = build_view(row, blocks, cat="x", source={"name": "@karpathy"}, settings=settings)
    assert thread["kind"] == "thread"
    assert thread["tweets"] and thread["tweets"][0]["text"]

    video = build_view(row, blocks, cat="video", source={"name": "YouTube"}, settings=settings)
    assert video["kind"] == "video" and video["ai"]["points"]

    podcast = build_view(row, blocks, cat="podcast", source={"name": "Latent Space"}, settings=settings)
    assert podcast["kind"] == "podcast" and podcast["transcript"] == []

    note = build_view(row, blocks, cat="xhs", source={"name": "胶片日记"}, settings=settings)
    assert note["kind"] == "note" and note["caption"]

    hn = build_view(row, blocks, cat="hn", source={"name": "news.ycombinator.com"}, settings=settings)
    assert hn["kind"] == "hn" and hn["body"]


def test_ensure_view_demo_synthesizes_and_caches(seeded_db, tmp_path):
    settings = make_settings(tmp_path, demo_mode=True)
    row = _row(seeded_db)
    view = ensure_view(seeded_db, settings, row["signal_id"])
    assert view and view["kind"]
    stored = seeded_db.query_one(
        "SELECT view_meta, extract_status FROM signals WHERE signal_id=?",
        (row["signal_id"],),
    )
    assert stored["view_meta"]
    assert stored["extract_status"] == "summary"
    assert ensure_view(seeded_db, settings, row["signal_id"]) == view


def test_api_view_endpoint(seeded_db, tmp_path):
    settings = make_settings(tmp_path, demo_mode=True)
    row = _row(seeded_db)
    client = TestClient(create_app(settings, database=seeded_db))
    response = client.get(f"/api/signals/{row['signal_id']}/view")
    assert response.status_code == 200
    assert response.json()["view"]["kind"]


def test_snapshot_carries_the_view(seeded_db, tmp_path):
    from app.snapshot import build_snapshot

    settings = make_settings(tmp_path, demo_mode=True)
    row = _row(seeded_db)
    ensure_view(seeded_db, settings, row["signal_id"])
    snapshot = build_snapshot(seeded_db, settings)
    articles = {item["id"]: item for item in snapshot["articles"]}
    assert articles[row["signal_id"]]["view"]["kind"]


def test_translate_blocks_fills_chinese_and_skips_chinese(monkeypatch, tmp_path):
    from app import llm
    from app.reader.translate import translate_blocks
    from tests.conftest import make_settings

    settings = make_settings(tmp_path, llm_base_url="http://llm.local", llm_model="first,second")

    calls = {"models": []}

    def fake(messages, settings, *, model=None, **kwargs):
        calls["models"].append(model)
        if model == "first":
            return None  # the first candidate fails; the second answers
        return {"translations": {"0": "第一段中文", "1": "第三段中文"}}

    monkeypatch.setattr(llm, "complete_json", fake)
    blocks = [
        {"t": "p", "text": "First English paragraph about AI"},
        {"t": "p", "text": "这段本来就是中文，不需要翻译"},
        {"t": "p", "text": "Third English paragraph"},
    ]
    assert translate_blocks(blocks, settings) is True
    assert blocks[0]["text_zh"] == "第一段中文"
    assert "text_zh" not in blocks[1]
    assert blocks[2]["text_zh"] == "第三段中文"
    assert calls["models"][0] == "first" and calls["models"][-1] == "second"


def test_translate_blocks_noop_without_model(tmp_path):
    from app.reader.translate import translate_blocks
    from tests.conftest import make_settings

    settings = make_settings(tmp_path, llm_base_url="", llm_model="")
    blocks = [{"t": "p", "text": "English text"}]
    assert translate_blocks(blocks, settings) is False
    assert "text_zh" not in blocks[0]


def test_html_to_blocks_drops_related_lists_and_footers():
    from app.reader.extract import html_to_blocks

    html = (
        "<html><body><article>"
        "<h2>标题</h2><p>这是一段足够长的真实正文内容，用来测试抽取器是否保留它。</p>"
        '<div class="related-articles"><a>相关文章一</a><a>相关文章二</a></div>'
        "<ul><li><a>推荐阅读：某个链接标题</a></li></ul>"
        "<p>雷峰网原创文章，未经授权禁止转载。详情见 转载须知 。</p>"
        "</article></body></html>"
    )
    texts = [b["text"] for b in html_to_blocks(html)]
    assert texts[0] == "标题"
    assert any("真实正文内容" in t for t in texts)
    assert all("相关文章" not in t and "推荐阅读" not in t for t in texts)
    assert all("未经授权" not in t for t in texts)


def test_html_to_blocks_keeps_content_images():
    from app.reader.extract import html_to_blocks

    html = (
        "<article><h2>标题</h2>"
        "<p>真实正文内容足够长的一段文字，用于确认抽取结果保留。</p>"
        '<figure><img data-src="/img/fig1.jpg" alt="示意图"><figcaption>图一：结构示意</figcaption></figure>'
        '<p><img src="https://cdn.example.com/icon-menu.png"></p>'
        "</article>"
    )
    blocks = html_to_blocks(html, base="https://example.com/post/1")
    imgs = [b for b in blocks if b["t"] == "img"]
    assert imgs == [
        {"t": "img", "src": "https://example.com/img/fig1.jpg", "alt": "示意图", "caption": "图一：结构示意"}
    ]


def test_html_to_blocks_filters_qr_ads_and_trailing_images():
    from app.reader.extract import html_to_blocks

    html = (
        "<article><h2>标题</h2>"
        "<p>真实正文内容足够长的一段文字，用于确认抽取结果保留，这里有六十个字以上的正文内容用于测试尾部图片过滤规则是否生效，确保结尾的二维码被移除掉。</p>"
        '<figure><img src="/img/content.jpg" alt="示意图"><figcaption>图一</figcaption></figure>'
        '<p><img src="https://cdn.example.com/qrcode-wechat.png"></p>'
        '<figure><img src="/img/footer-qr.jpg" alt="扫码关注公众号"></figure>'
        '<p><img src="/img/tail-ad.jpg"></p>'
        '<p><img src="/img/ad-banner.jpg" width="970" height="90"></p>'
        "</article>"
    )
    imgs = [b for b in html_to_blocks(html, base="https://example.com/post/1") if b["t"] == "img"]
    assert [b["src"] for b in imgs] == ["https://example.com/img/content.jpg"]


def test_clean_summary_strips_feed_chrome():
    from app.reader.platforms import clean_summary

    raw = (
        "arXiv:2612.04890v1 Announce Type: new Abstract: Modern systems rely on <b>scaling</b> "
        "model capacity. The post RoBlock appeared first on MarkTechPost."
    )
    cleaned = clean_summary(raw)
    assert cleaned.startswith("Modern systems rely on scaling")
    assert "Announce Type" not in cleaned and "<b>" not in cleaned and "appeared first" not in cleaned


def test_paper_body_that_repeats_the_abstract_is_dropped():
    from app.reader.platforms import body_policy

    abstract = "Modern recommender systems rely on scaling model capacity to improve performance."
    blocks = [{"t": "p", "text": abstract}]
    assert body_policy("paper", abstract, blocks) == []
    assert body_policy("paper", abstract, [{"t": "p", "text": "A genuinely different section about experiments."}])


def test_arxiv_pdf_url_rewrites_abs_and_pdf_links():
    from app.reader.pdf import arxiv_pdf_url

    assert arxiv_pdf_url("https://arxiv.org/abs/2612.04890") == "https://arxiv.org/pdf/2612.04890.pdf"
    assert arxiv_pdf_url("https://www.arxiv.org/pdf/2612.04890v2.pdf") == "https://arxiv.org/pdf/2612.04890.pdf"
    assert arxiv_pdf_url("https://example.com/abs/1") is None


def test_arxiv_html_math_tables_and_figures():
    from app.reader.extract import html_to_blocks

    html = (
        "<article><h2>Introduction</h2>"
        "<p>正文段落足够长，用于确认文本块被保留下来。</p>"
        "<p>Inline math: <math><semantics><annotation encoding=\"application/x-tex\">x^{(l)}=Xv</annotation></semantics></math>.</p>"
        '<table class="ltx_equation ltx_eqn_table"><tr><td><math><semantics><annotation encoding="application/x-tex">q_i=\\sigma_i\\lambda_i</annotation></semantics></math></td></tr></table>'
        '<table><tr><th>Model</th><th>AUC</th></tr><tr><td>RoBlock</td><td>0.81</td></tr></table>'
        '<figure><img src="2612.04890v1/x.png" width="320" height="200"><figcaption>Figure 1: demo</figcaption></figure>'
        "</article>"
    )
    blocks = html_to_blocks(html, base="https://arxiv.org/html/2612.04890")
    kinds = [b["t"] for b in blocks]
    assert "h" in kinds
    eqs = [b["text"] for b in blocks if b["t"] == "eq"]
    assert any("q_i=" in text for text in eqs)
    tables = [b for b in blocks if b["t"] == "table"]
    assert tables and tables[0]["head"][:2] == ["Model", "AUC"]
    imgs = [b for b in blocks if b["t"] == "img"]
    assert imgs and imgs[0]["src"].startswith("https://arxiv.org/html/2612.04890v1/")


def test_pick_pending_respects_floors_and_fairness():
    from app.reader.view import _pick_pending

    def row(sid, content_type, relevance, source_type="rss"):
        return {
            "signal_id": sid,
            "source_id": f"src-{sid}",
            "src_name": sid,
            "src_type": source_type,
            "src_config": "{}",
            "content_type": content_type,
            "relevance": relevance,
        }

    rows = [
        row("paper-1", "paper", 0.9),
        row("paper-2", "paper", 0.9),
        row("article-1", "article", 0.9),
        row("article-low", "article", 0.01),
    ]
    picked = _pick_pending(rows, 2)
    assert picked == ["article-1", "paper-1"]

    # the low-relevance row never wins a slot, even with budget left over
    assert "article-low" not in _pick_pending(rows, 10)


def test_extract_pending_prefetches_pages_before_writing(db, settings, monkeypatch):
    from app.reader import view as view_mod

    now = now_ms()
    db.insert(
        "sources",
        {
            "source_id": "prefetch-src",
            "name": "Prefetch Source",
            "type": "rss",
            "url": "https://example.com/feed",
            "tier": "media",
            "enabled": 1,
            "license": "",
            "notes": "",
            "config": "{}",
            "last_fetched_at": now,
            "last_status": "ok",
            "last_error": "",
            "created_at": now,
            "updated_at": now,
        },
    )
    db.insert(
        "signals",
        {
            "signal_id": "prefetch-1",
            "source_id": "prefetch-src",
            "url": "https://example.com/post",
            "url_key": "u-prefetch-1",
            "dedup_key": "d-prefetch-1",
            "title": "A prefetched story",
            "summary": "Short summary.",
            "content_type": "article",
            "lang": "en",
            "regions": "",
            "published_at": now,
            "fetched_at": now,
            "topics": "[]",
            "entities": "[]",
            "evidence": "[]",
            "relevance": 0.9,
            "analysis": "{}",
        },
    )

    calls: list[str] = []

    def fake_extract(url, settings, signal_id=None, feed_url=""):
        calls.append(signal_id or "")
        return {"blocks": [{"t": "p", "text": "Hello body paragraph."}], "via": "html"}

    monkeypatch.setattr(view_mod, "extract", fake_extract)
    stats = view_mod.extract_pending(db, settings, limit=10)
    assert stats["extracted"] == 1
    assert calls == ["prefetch-1"], "the page is fetched once, in the prefetch pass"
    row = db.query_one("SELECT body, view_meta, extract_status FROM signals")
    assert row["extract_status"] == "ok"
    assert "Hello body paragraph." in row["body"]
    assert row["view_meta"]
