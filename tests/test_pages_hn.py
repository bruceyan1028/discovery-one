import json
import time

from app.collectors import CollectorError, hackernews
from app.reader import hn_translation
from scripts import pages_hn
from scripts.reading_edition import save, validate


def edition(root):
    (root / "index.html").touch()
    save(root / "data/discovery-one.json", {
        "partial": True, "counts": {"signals": 1, "sources": 1}, "feedCounts": {"article": 1, "hn": 0},
        "articles": [{"id": "a", "cat": "article"}],
    })
    save(root / "data/articles/hn.json", [])


def submission(**fields):
    raw = {
        "id": 1, "type": "story", "time": int(time.time()), "score": 8, "by": "alice",
        "title": "Show HN: an AI library", "text": "First paragraph<p>Second paragraph",
        "descendants": 4, "kids": [2, 3, 4, 5],
    }
    return {**raw, **fields}


def test_public_discussion_translated_once_and_indexed(monkeypatch, tmp_path):
    edition(tmp_path)
    payloads = {
        1: submission(),
        2: {"id": 2, "parent": 1, "by": "bob", "type": "comment", "text": "Great!<p>First paragraph"},
        3: {"id": 3, "parent": 1, "by": "c", "type": "comment", "text": "removed", "deleted": True},
        4: {"id": 4, "parent": 2, "by": "d", "type": "comment", "text": "nested"},
    }
    monkeypatch.setattr(hackernews, "_story_ids", lambda *_: [1])
    monkeypatch.setattr(hackernews, "_fetch_story", lambda base, kid, settings: payloads[kid])
    calls = []

    def fake_translate(parts, **kwargs):
        calls.append(parts)
        return ["开源工具", "第一段", "第二段", "很好"]

    monkeypatch.setattr(hn_translation.gtranslate, "translate_texts", fake_translate)
    assert pages_hn.supplement(tmp_path) == 1
    assert pages_hn.supplement(tmp_path) == 0
    assert calls == [["an AI library", "First paragraph", "Second paragraph", "Great!"]]
    data = tmp_path / "data"
    snapshot = json.loads((data / "discovery-one.json").read_bytes())
    assert snapshot["counts"] == {"signals": 2, "sources": 2}
    assert snapshot["feedCounts"]["hn"] == 1
    [card] = json.loads((data / "articles/hn.json").read_bytes())
    assert card == snapshot["articles"][-1]
    assert card["title_zh"] == "HN 展示 · 开源工具"
    reader = json.loads((data / f"live-views/{card['id']}.json").read_bytes())
    assert reader["id"] == card["id"]
    view = reader["view"]
    assert view["kind"] == "hn" and view["body"] == ["First paragraph", "Second paragraph"]
    assert view["discussionUrl"] == "https://news.ycombinator.com/item?id=1"
    assert [p["who"] for p in view["picks"]] == ["bob"]
    assert view["translations"]["Great!"] == "很好"
    assert view["translations"]["Second paragraph"] == "第二段"
    validate(tmp_path)


def test_show_hn_title_preserves_project_name_and_fresh_paragraphs(monkeypatch):
    def translate(parts, **kwargs):
        assert parts == ["Knowledge on the map"]
        return ["地图上的知识"]

    monkeypatch.setattr(hn_translation.gtranslate, "translate_texts", translate)
    title = "Show HN: MapLib: Knowledge on the map"
    result = hn_translation.translate({"ask": title, "body": []})
    assert result["translations"][title] == "HN 展示 · MapLib · 地图上的知识"
    comparison = "Show HN: MapLib: Pocket Atlas for OpenStreetMap"
    assert hn_translation.translate({"ask": comparison, "body": []})["translations"][comparison] == (
        "HN 展示 · MapLib · OpenStreetMap 版 Pocket Atlas"
    )
    sentence = "A " + "word " * 46 + "sentence."
    text = " ".join([sentence] * 4)
    post = {"url": "https://example.org", "cn": "", "title": title}
    assert pages_hn.hacker_news(post, text, {})["body"] == [sentence] * 4
    assert pages_hn.hacker_news(post, text, {"hn": {"submission": text}})["body"] == [text]


def test_unsafe_or_stale_items_are_never_translated(monkeypatch, tmp_path):
    edition(tmp_path)
    rows = [submission(url="http://127.0.0.1/path"), submission(id=2, time=1),
            submission(id=3, text="https://example.org/?%74oken=test"), submission(id=4, dead=True)]
    items = hackernews.stories_to_items({}, rows)
    monkeypatch.setattr(pages_hn, "collect_hackernews", lambda *_: items)
    monkeypatch.setattr(pages_hn, "translate", lambda _: (_ for _ in ()).throw(AssertionError()))
    assert pages_hn.supplement(tmp_path) == 0
    assert not (tmp_path / "data/live-views").exists()


def test_feed_and_translation_failures_preserve_originals(monkeypatch, tmp_path):
    edition(tmp_path)

    def unavailable(*args):
        raise CollectorError("offline")

    monkeypatch.setattr(pages_hn, "collect_hackernews", unavailable)
    assert pages_hn.supplement(tmp_path) == 0
    items = hackernews.stories_to_items({}, [submission()])
    monkeypatch.setattr(pages_hn, "collect_hackernews", lambda *_: items)
    monkeypatch.setattr(hn_translation.gtranslate, "translate_texts", lambda *a, **k: ["", "", ""])
    assert pages_hn.supplement(tmp_path) == 1
    view = json.loads(next((tmp_path / "data/live-views").glob("*.json")).read_bytes())["view"]
    assert view["body"] == ["First paragraph", "Second paragraph"] and not view["titleZh"]
