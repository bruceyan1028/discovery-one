import json
from dataclasses import replace

from app.collectors.rss import parse_feed
from app.collectors.x_api import collect_x_api
from app.fetch import FetchResult
from app.pipeline.collect import build_keys, store_item
from app.pipeline.tagging import analyze_pending
from app.reader import transcript
from app.reader.thread import thread_content
from app.reader.view import build_view, ensure_view


def test_wechat_links():
    feed = "https://wechat2rss.bestblogs.dev/feed/" + "a" * 40 + ".xml"
    body = b"""<rss><channel>
    <item><title>A</title><link>https://wechat2rss.bestblogs.dev/link-proxy?u=https%3A%2F%2Fmp.weixin.qq.com%2Fs%2FAbC</link></item>
    <item><title>B</title><link>https://mp.weixin.qq.com/s/abc?from=rss</link></item>
    <item><title>C</title><link>https://example.org/</link></item></channel></rss>"""
    a, b = parse_feed(body, feed_url=feed)
    assert a.url == "https://mp.weixin.qq.com/s/AbC" and b.content_type == "wechat"
    assert build_keys("test", a)[0] != build_keys("test", b)[0]


def test_podcast_feed_to_view(seeded_db, settings, monkeypatch):
    body = b"""<rss xmlns:podcast="https://podcastindex.org/namespace/1.0"
    xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel><item>
    <title>Episode</title><link>https://example.org/ep</link>
    <description>00:00 Intro&lt;br/&gt;00:10 Launch</description>
    <itunes:duration>01:10</itunes:duration>
    <enclosure url="https://example.org/file.pdf" type="application/pdf"/>
    <enclosure url="https://example.org/audio.mp3" type="audio/mpeg"/>
    <podcast:transcript type="text/vtt" url="https://example.org/ep.vtt"/>
    </item></channel></rss>"""
    item, = parse_feed(body, content_type="podcast")
    db = seeded_db
    source = db.query_one("SELECT source_id FROM sources WHERE type='rss' LIMIT 1")
    assert store_item(db, source, item, settings) == "new"
    analyze_pending(db, settings)
    row = db.query_one("SELECT * FROM signals WHERE url=?", (item.url,))
    assert json.loads(row["analysis"])["version"] == 1
    assert analyze_pending(db, settings)["analyzed"] == 0
    calls = []

    def fetch(url, **kwargs):
        calls.append(url)
        return FetchResult(url, 200, {}, b"WEBVTT\n\n00:01.25 --> 00:03.50\n<v A>Hello")

    monkeypatch.setattr(transcript, "is_allowed_url", lambda *_: True)
    monkeypatch.setattr(transcript, "safe_get", fetch)
    view = ensure_view(db, settings, row["signal_id"], translate=False)
    assert view["duration"] == 70 and view["audio"].endswith("audio.mp3")
    assert [c["at"] for c in view["chapters"]] == [0, 10]
    assert view["transcript"] == [{"at": 1.25, "end": 3.5, "who": "A", "text": "Hello"}]
    assert ensure_view(db, settings, row["signal_id"]) == view
    assert calls == ["https://example.org/ep.vtt"]


def test_x_batch(monkeypatch, settings):
    responses = iter([{"data": {"id": "1"}}, {"data": [
        {"id": "22", "text": "Reply", "referenced_tweets": [{"type": "replied_to", "id": "21"}]},
        {"id": "21", "text": "Root", "public_metrics": {"like_count": 0}},
    ]}])
    monkeypatch.setattr("app.collectors.x_api.get_json", lambda *a, **kw: next(responses))
    source = {"url": "https://x.com/test", "config": {"include_replies": True}}
    item, = collect_x_api(source, replace(settings, x_bearer_token="test"))
    row = {"url": item.url, "analysis": json.dumps(item.extra)}
    view = build_view(row, [], cat="x", source=source, settings=settings)
    assert [p["text"] for p in view["tweets"]] == ["Root", "Reply"]
    assert view["tweets"][0]["stats"]["likes"] == "0"


def test_thread_quote():
    metrics = {"thread_segments": [{"text": "A", "media_keys": ["1"]}, {"text": "B", "quoted_post_id": "42"}],
               "quoted": {"post_id": "42", "text": "Original"}}
    a, b = thread_content("test", "", metrics, {"images": [{"id": "1", "url": "https://example.org/a.jpg"}]})["tweets"]
    assert a["media"] and "quote" not in a
    assert not b["media"] and b["quote"]["text"] == "Original"
