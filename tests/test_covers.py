"""Cover selection: real images win, logos and placeholders never do."""

from app.covers import block_image, html_image, image_url, meta_cover, view_cover, youtube_cover


def test_image_url_normalises_and_rejects_chrome():
    assert image_url("//cdn.example.com/a.jpg") == "https://cdn.example.com/a.jpg"
    assert image_url("https://cdn.example.com/a.jpg") == "https://cdn.example.com/a.jpg"
    assert image_url("https://example.com/site-logo.png") is None
    assert image_url("https://example.com/loading.gif") is None
    assert image_url("https://example.com/favicon.ico") is None
    assert image_url("/relative/a.jpg") is None
    assert image_url("data:image/png;base64,AAAA") is None
    assert image_url(None) is None


def test_block_image_finds_first_content_image():
    blocks = [
        {"t": "p", "text": "hello"},
        {"t": "img", "src": "https://example.com/logo.png"},
        {"t": "img", "src": "https://example.com/figure.png"},
    ]
    assert block_image(blocks) == "https://example.com/figure.png"
    assert block_image("nope") is None


def test_view_cover_reads_thread_media_note_images_and_blocks():
    thread = {
        "kind": "thread",
        "tweets": [{"media": [{"kind": "image", "url": "https://pbs.twimg.com/media/a.jpg"}]}],
    }
    note = {"kind": "note", "images": ["https://example.com/note.jpg"]}
    essay = {"kind": "essay", "blocks": [{"t": "img", "src": "https://example.com/body.jpg"}]}
    assert view_cover(thread) == "https://pbs.twimg.com/media/a.jpg"
    assert view_cover(note) == "https://example.com/note.jpg"
    assert view_cover(essay) == "https://example.com/body.jpg"
    assert view_cover({"kind": "essay", "blocks": [], "cover": "https://example.com/c.jpg"}) == "https://example.com/c.jpg"
    assert view_cover(None) is None


def test_youtube_cover_derives_the_still():
    expected = "https://i.ytimg.com/vi/abc123DEF45/hqdefault.jpg"
    assert youtube_cover("https://www.youtube.com/watch?v=abc123DEF45") == expected
    assert youtube_cover("https://youtu.be/abc123DEF45") == expected
    assert youtube_cover("https://www.youtube.com/shorts/abc123DEF45") == expected
    assert youtube_cover("https://example.com/watch?v=abc123DEF45") is None


def test_meta_cover_resolves_relative_and_skips_logos():
    html = """
    <html><head>
      <meta property="og:image" content="/static/logo.png">
      <meta property="og:image" content="/media/hero.jpg">
      <meta name="twitter:image" content="https://cdn.example.com/twitter.jpg">
    </head></html>
    """
    assert meta_cover(html, "https://example.com/story/1") == "https://example.com/media/hero.jpg"


def test_html_image_falls_back_to_the_first_figure():
    html = """
    <img src="/static/arxiv-logo.svg" width="200">
    <figure><img src="2612.04570v1/peer_strength.png" width="900" alt="Figure 1"></figure>
    """
    assert html_image(html, "https://arxiv.org/html/2612.04570") == (
        "https://arxiv.org/html/2612.04570v1/peer_strength.png"
    )
