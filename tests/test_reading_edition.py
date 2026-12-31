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


@pytest.mark.parametrize("bad", [
    "missing", "extra", "private", "wrong_count", "workspace",
    "daily_date", "daily_duplicate", "daily_unresolved",
])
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
    if bad == "daily_date":
        rows.insert(len(rows) - 1, ["daily", {"date": "../2026-01-31", "top": []}])
    if bad == "daily_duplicate":
        rows.insert(len(rows) - 1, ["daily", {"date": "2026-01-31", "top": []}])
        rows.insert(len(rows) - 1, ["daily", {"date": "2026-01-31", "top": []}])
    if bad == "daily_unresolved":
        rows.insert(len(rows) - 1, ["daily", {"date": "2026-01-31", "top": [{"id": "gone"}]}])
    with pytest.raises(ValueError):
        write(rows, tmp_path)


def test_daily_history_remaps_ids_and_keeps_unresolved_urls(tmp_path):
    rows = fixture()
    rows.insert(len(rows) - 1, ["daily", {
        "date": "2026-01-31", "count": 2, "source": "brief", "title": "t", "intro": "i",
        "top": [
            {"id": "original", "title": "A", "url": "https://example.org/post"},
            {"id": "gone-record", "title": "B", "url": "https://example.org/gone"},
        ],
    }])
    write(rows, tmp_path)
    index = json.loads((tmp_path / "data" / "discovery-one.json").read_bytes())
    key = index["articles"][0]["id"]
    day = json.loads((tmp_path / "data" / "daily" / "2026-01-31.json").read_bytes())
    assert day["date"] == "2026-01-31" and day["count"] == 2 and day["intro"] == "i"
    assert day["top"][0]["id"] == key
    assert day["top"][1]["id"] == "" and day["top"][1]["url"] == "https://example.org/gone"


@pytest.mark.parametrize("leak", [
    "https://Feed.EXAMPLE.net/path", "feed%252Eexample%252Enet", "feed&#46;example.net", "fixture-key",
    "https://localhost:8080/", "https://example.org/?access_token=abcdefghi",
])
def test_check_public_text(leak):
    with pytest.raises(ValueError):
        inspect(leak, "feed.example.net", "fixture-key")


def test_check_public_text_allows_prose_local_port():
    inspect("打开 localhost:8000，选择“打开摄像头”", "feed.example.net", "fixture-key")


def test_download_requires_https():
    with pytest.raises(ValueError):
        fetch("http://example.net/", "fixture-key")


def test_download_retries_transient_dns_failure(monkeypatch):
    import http.client

    from scripts import reading_edition

    hosts = []

    class Response:
        status = 200

        def getheader(self, name, default=""):
            return "application/gzip"

        def read(self, size):
            return b"edition"

    class Connection:
        def __init__(self, host, port, timeout):
            hosts.append(host)

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            if len(hosts) < 3:
                raise OSError("temporary failure in name resolution")
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
    monkeypatch.setattr(reading_edition.time, "sleep", lambda seconds: None)
    assert fetch("https://feed.example.net/edition", "fixture-key") == b"edition"
    assert len(hosts) == 3
