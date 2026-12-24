import json
from copy import deepcopy
from io import BytesIO

import pytest

from scripts.pages_archive import (
    PLATFORMS,
    can_deploy,
    preserve_readers,
    preserves_archive,
    reuse_archive,
    split_feeds,
    validate,
)


@pytest.fixture
def snapshot():
    return {
        "articles": [{"id": str(i), "cat": "article", "channelOnly": i < 4} for i in range(10)],
        "channels": [{"id": "topic", "items": ["0", "1", "2", "3"]}],
        "counts": {"signals": 10, "channels": 1},
        "daily": {"date": "2026-12-23", "hot": [{"id": "9"}], "top": [{"id": "8"}]},
    }


def test_archive_split_includes_latest_channel_and_platform_stories(snapshot, tmp_path):
    full = deepcopy(snapshot)
    assert split_feeds(snapshot, tmp_path) == len(PLATFORMS)
    assert snapshot["partial"]
    assert [card["id"] for card in snapshot["articles"]] == list("01245689")
    assert snapshot["channels"] == full["channels"]
    for platform in PLATFORMS:
        rows = json.loads((tmp_path / f"{platform}.json").read_text())
        assert snapshot["feedCounts"][platform] == len(rows)
        assert rows == (full["articles"] if platform == "article" else [])


@pytest.mark.parametrize("issue", ["truncated", "duplicate", "foreign", "partial", "channel", "daily", "unsafe"])
def test_archive_rejects_truncated_or_invalid_exports(snapshot, issue):
    if issue == "truncated":
        snapshot["articles"].pop()
    elif issue == "duplicate":
        snapshot["articles"][3]["id"] = "2"
    elif issue == "foreign":
        snapshot["articles"][3]["cat"] = "unknown"
    elif issue == "partial":
        snapshot["partial"] = True
    elif issue == "channel":
        snapshot["channels"][0]["items"].append("missing")
    elif issue == "daily":
        snapshot["daily"]["hot"][0]["id"] = "missing"
    elif issue == "unsafe":
        snapshot["articles"][6]["id"] = "../story"
    with pytest.raises(ValueError):
        validate(snapshot)


def test_archive_retention_guards_individual_channels_and_brief(snapshot, tmp_path):
    published = deepcopy(snapshot)
    split_feeds(published, tmp_path)
    assert preserves_archive(snapshot, published)
    for kind in ("channels", "articles", "brief"):
        candidate = deepcopy(snapshot)
        if kind == "channels":
            candidate["channels"][0]["items"].pop()
        elif kind == "articles":
            candidate["counts"]["signals"] -= 1
        else:
            candidate["daily"]["date"] = "2026-12-22"
        assert not preserves_archive(candidate, published)


def test_archive_keeps_previous_build_on_unavailable_baseline(snapshot, monkeypatch, tmp_path):
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(snapshot))
    url = "https://example.org/data/discovery-one.json"
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: BytesIO(path.read_bytes()))
    assert can_deploy(path, url)

    def unavailable(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr("urllib.request.urlopen", unavailable)
    assert not can_deploy(path, url)


def test_reader_cache_keeps_only_verified_current_public_articles(snapshot, tmp_path):
    out = tmp_path / "views"
    out.mkdir()
    cache = tmp_path / "state" / "readers.json"
    full = {"kind": "essay", "readerRev": 5, "toc": [], "blocks": [
        {"t": "p", "text": "Original", "text_zh": "译文"}, {"t": "img", "src": "https://example.org/chart.png"},
    ]}
    summary = {**full, "blocks": [], "note": "仅获取到摘要"}

    def write(rid, view):
        (out / f"{rid}.json").write_text(json.dumps({"id": rid, "view": view}))

    for card in snapshot["articles"]:
        card.update(title="A", url="https://example.org/a", published_at="2026-12-22 09:00")
        write(card["id"], full)
    write("6", {**full, "readerRev": 4})
    write("7", {**full, "blocks": [{"t": "img", "src": "https://example.org/cover"}]})
    assert preserve_readers(snapshot, out, cache) == 0
    assert len(json.loads(cache.read_bytes())) == 8
    for card in snapshot["articles"]:
        write(card["id"], summary)
    (out / "1.json").unlink()
    snapshot["articles"][2]["title"] = "New story"
    snapshot["articles"][3]["url"] += "?p=2"
    snapshot["articles"][4]["published_at"] = "2026-12-22 09:10"
    write("5", {**summary, "note": "访问受限"})
    write("8", {**full, "blocks": [{"t": "p", "text": "Updated"}]})
    snapshot["articles"][9]["cat"] = "paper"
    assert preserve_readers(snapshot, out, cache) == 2
    assert len(json.loads(cache.read_bytes())) == 3
    for rid in ("0", "1"):
        assert json.loads((out / f"{rid}.json").read_bytes())["view"] == full
    assert json.loads((out / "8.json").read_bytes())["view"]["blocks"][0]["text"] == "Updated"
    assert not json.loads((out / "5.json").read_bytes())["view"]["blocks"]


def test_archival_reuse_skips_new_featured_changed_and_unverified_stories(snapshot, tmp_path):
    views = tmp_path / "views"
    views.mkdir()
    cache = tmp_path / "readers.json"
    for card in snapshot["articles"]:
        card.update(title="Article", published_at="2026-12-08 08:00", age=120, url="https://example.org/article")
        rid = card["id"]
        view = {
            "kind": "essay", "readerRev": 5, "readerSource": "text" if rid == "4" else "source",
            "toc": [], "blocks": [{"t": "p", "text": "Article contents"}],
        }
        (views / f"{rid}.json").write_text(json.dumps({"id": rid, "view": view}))
    preserve_readers(snapshot, views, cache)
    snapshot["articles"][1]["age"] = 10
    snapshot["articles"][2]["url"] += "?edition=2"
    snapshot["articles"][3]["view"] = {"note": "访问受限"}
    hits = []
    for day in range(1, 8):
        trial = deepcopy(snapshot)
        trial["snapshot_date"] = f"2026-12-{day:02d}"
        count = reuse_archive(trial, cache)
        reused = [a["id"] for a in trial["articles"] if a.get("view", {}).get("readerSource")]
        assert count == len(reused) and set(reused) <= set("0567")
        hits.extend(reused)
    assert [hits.count(rid) for rid in "0567"] == [6, 6, 6, 6]


def test_text_only_refetch_cannot_displace_verified_figures_or_tables(snapshot, tmp_path):
    views = tmp_path / "views"
    views.mkdir()
    cache = tmp_path / "saved.json"
    chart = {"t": "img", "src": "https://example.org/diagram.png"}
    table = {"t": "table", "head": ["Year"], "rows": [["2026"]]}
    prose = {"t": "p", "text": "Original paragraph", "text_zh": "译文"}
    source = {"kind": "essay", "readerRev": 5, "readerSource": "source", "toc": [], "blocks": [prose, chart, table]}

    def save(rid, row):
        (views / f"{rid}.json").write_text(json.dumps({"id": rid, "view": row}))

    for card in snapshot["articles"]:
        card.update(url="https://example.org/a", title="Article", published_at="2026-12-23 10:00")
        save(card["id"], source)
    assert preserve_readers(snapshot, views, cache) == 0
    fallback = {**source, "readerSource": "text", "blocks": [prose, chart], "note": "当前为采集到的文字版"}
    save("0", fallback)
    save("1", {**fallback, "blocks": [prose, table]})
    save("2", {**source, "blocks": [prose]})
    save("3", {**fallback, "note": "需要登录"})
    save("4", fallback)
    snapshot["articles"][4]["url"] += "?v=2"
    assert preserve_readers(snapshot, views, cache) == 2
    for rid in ("0", "1"):
        assert json.loads((views / f"{rid}.json").read_text())["view"] == source
    for rid in ("2", "3", "4"):
        assert json.loads((views / f"{rid}.json").read_text())["view"] != source
