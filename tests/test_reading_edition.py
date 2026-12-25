import gzip
import json

import pytest

from scripts.reading_edition import fetch, inspect, publish


def fixture():
    return [
        ["reader", {"id": "original", "view": {"kind": "essay", "toc": [], "blocks": []}}],
        ["snapshot", {
            "schema": "discovery-one.snapshot", "version": 1, "generated_at": "2026-02-01",
            "snapshot_date": "2026-02-01",
            "articles": [{"id": "original", "url": "https://example.org/post", "cat": "article", "source": "News"}],
            "channels": [{"id": "one", "items": ["original", "excluded"]}],
            "daily": {"hot": [], "top": [{"id": "original"}]},
        }],
        ["dashboard", {"leaderboard": {"models": [{}]}}],
        ["industry", {"benchmarks": [{}]}],
        ["software", {"products": [{}]}],
        ["hardware", {"products": [{}]}],
        ["done", 1],
    ]


def write(rows, root):
    (root / "index.html").write_text("reading")
    blob = gzip.compress(b"\n".join(json.dumps(row).encode() for row in rows))
    publish(blob, root, "feed.example.net", "fixture-key")


def test_reader_and_references_use_only_public_ids(tmp_path):
    write(fixture(), tmp_path)
    data = tmp_path / "data"
    index = json.loads((data / "discovery-one.json").read_bytes())
    key = index["articles"][0]["id"]
    assert key != "original"
    assert index["channels"][0]["items"] == [key]
    assert index["daily"]["top"][0]["id"] == key
    assert json.loads((data / "live-views" / (key + ".json")).read_bytes())["id"] == key
    assert (data / "boards/products.json").is_file()
    assert index["sources"]["groups"] == []


@pytest.mark.parametrize("bad", ["missing", "extra", "private", "wrong_count", "workspace"])
def test_fail_closed(tmp_path, bad):
    rows = fixture()
    if bad == "missing":
        rows.pop(0)
    if bad == "extra":
        rows.append(rows[0])
    if bad == "private":
        rows[0][1]["view"]["access_token"] = "fixture"
    if bad == "wrong_count":
        rows[-1][1] = 2
    if bad == "workspace":
        (tmp_path / "bundle.js").write_text('fetch("/api/account")')
    with pytest.raises(ValueError):
        write(rows, tmp_path)


@pytest.mark.parametrize("leak", [
    "https://Feed.EXAMPLE.net/path", "feed%252Eexample%252Enet", "feed&#46;example.net", "fixture-key",
    "https://localhost:8080/", "https://example.org/?access_token=abcdefghi",
])
def test_check_public_text(leak):
    with pytest.raises(ValueError):
        inspect(leak, "feed.example.net", "fixture-key")


def test_download_requires_https():
    with pytest.raises(ValueError):
        fetch("http://example.net/", "fixture-key")
