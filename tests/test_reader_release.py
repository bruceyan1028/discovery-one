"""Offline checks for the read-only release probe. No external hosts are contacted."""

import io
import json
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts import check_reader_release as release

SHELL = b"""<html><head><meta content="5" name="d1-reader-rev" />
<script type="module" crossorigin src="./assets/index-j_1.js"></script>
<link rel="stylesheet" crossorigin href="/app/assets/index-c-1.css">
</head></html>"""
ASSETS = {
    "index-j_1.js": b'const refs=["./Reader-J2.js","./Reader-C2.css","./SettingsBoard-K.js"];',
    "index-c-1.css": b"body{}",
    "Reader-J2.js": b"export default {}",
    "Reader-C2.css": b".reader{}",
}
BASE = "https://dev.example"
CARD = {"cat": "article", "id": "private-id", "title": "private title"}


def _view(rid="private-id", **fields):
    view = {
        "kind": "essay",
        "toc": [],
        "readerRev": 5,
        "blocks": [{"t": "p", "text": "private text"}],
        **fields,
    }
    return json.dumps({"id": rid, "view": view}).encode()


def _probe(cards, details, *args, shell=SHELL, assets=ASSETS, html_asset=None):
    requested = []

    def fake_open(request, timeout):
        assert request.get_method() == "GET" and timeout > 0
        url = request.full_url
        if url == BASE + "/app/index.html":
            return io.BytesIO(shell)
        if url == BASE + "/app/data/discovery-one.json":
            return io.BytesIO(json.dumps({"articles": cards}).encode())
        if url.startswith(BASE + "/app/assets/"):
            name = url.rsplit("/", 1)[-1]
            assert name in ASSETS
            if name not in assets:
                raise FileNotFoundError
            response = io.BytesIO(assets[name])
            response.headers = {"Content-Type": "text/html"} if name == html_asset else {}
            return response
        assert url.startswith(BASE + "/data/live-view/")
        rid = url.rsplit("/", 1)[-1]
        requested.append(rid)
        if rid not in details:
            raise TimeoutError("private server error")
        return io.BytesIO(details[rid])

    output = io.StringIO()
    with patch.object(release._OPENER, "open", fake_open), redirect_stdout(output):
        status = release.main(["--base", BASE + "/", *args])
    report = output.getvalue()
    assert "private" not in report and BASE not in report
    return status, report, sorted(requested)


def test_checks_all_origins_including_old_inline_views_and_reports_limited_sources():
    cards = [
        CARD,
        {**CARD, "id": "old", "readerOrigin": "snapshot", "view": {"kind": "essay"}},
        {**CARD, "id": "older", "readerOrigin": "snapshot", "cat": "wechat"},
        {**CARD, "id": "ignore", "cat": "paper"},
    ]
    details = {
        "private-id": _view(readerRev=6, blocks=[{"t": "video"}, {"t": "table"}, {"t": "table"}]),
        "old": _view("old", note="当前为采集到的文字版。"),
        "older": _view("older", blocks=[], note="仅获取到摘要，请打开原文。"),
    }
    status, report, ids = _probe(cards, details)
    assert status == 0 and ids == ["old", "older", "private-id"]
    assert "article realtime total=1 checked=1 current=1" in report
    assert "structured=1" in report and "table=2" in report and "video=1" in report
    assert "article snapshot-inline" in report and "fallback=1" in report
    assert "wechat snapshot-missing" in report and "limited=1" in report


def test_sample_and_all_checks_are_distinct_without_guessing_old_site_origins():
    cards = [{**CARD, "id": rid} for rid in ("a", "b", "c")]
    details = {rid: _view(rid) for rid in ("a", "b")}
    status, report, ids = _probe(cards, details)
    assert status == 0 and ids == ["a", "b"]
    assert "grouping by origin unavailable" in report and "ungrouped total=3 checked=2" in report
    status, report, ids = _probe(cards, details, "--all")
    assert status != 0 and ids == ["a", "b", "c"] and "missing=1" in report


def test_fails_on_missing_versions_or_wrong_and_missing_details():
    for shell in (SHELL.replace(b"d1-reader-rev", b"other"), SHELL.replace(b'content="5"', b'content="4"')):
        assert _probe([CARD], {"private-id": _view()}, shell=shell)[0] != 0
    for detail in (
        _view(readerRev=None),
        _view(readerRev=4),
        _view("different-id"),
        _view(blocks=[]),
        _view(blocks=[{"t": "h", "id": "analysis"}, {"t": "p", "text": "AI only"}]),
        _view(kind="paper"),
        _view(toc=None),
        b"<html></html>",
        b"null",
    ):
        assert _probe([CARD], {"private-id": detail})[0] != 0
    assert _probe([], {})[0] != 0


def test_checks_built_entry_and_lazy_reader_files_and_rejects_html_fallback():
    details = {"private-id": _view()}
    assert "assets=ok" in _probe([CARD], details)[1]
    for name in ASSETS:
        assert _probe([CARD], details, html_asset=name)[0] != 0
        for value in (None, b"", b"\xef\xbb\xbf  <!doctype html><html>fallback</html>"):
            assets = dict(ASSETS)
            if value is None:
                del assets[name]
            else:
                assets[name] = value
            status, report, _ = _probe([CARD], details, assets=assets)
            assert status != 0 and "assets=failed" in report
    for shell in (SHELL.replace(b"index-j_1.js", b"other.js"), SHELL.replace(b"stylesheet", b"icon")):
        assert _probe([CARD], details, shell=shell)[0] != 0
    for ref in (b"Reader-J2.js", b"Reader-C2.css"):
        assets = {**ASSETS, "index-j_1.js": ASSETS["index-j_1.js"].replace(ref, b"unrelated.js")}
        assert _probe([CARD], details, assets=assets)[0] != 0


def test_never_follows_external_or_unrelated_build_links():
    details = {"private-id": _view()}
    foreign = b"//cdn.example/app/assets/"
    shell = SHELL.replace(b"./assets/", foreign)
    assert _probe([CARD], details, shell=shell)[0] != 0
    for prefix in (foreign, b"https://dev.example:9999/app/assets/", b"/other/", b"/api/"):
        script = ASSETS["index-j_1.js"].replace(b"./Reader-", prefix + b"Reader-")
        assert _probe([CARD], details, assets={**ASSETS, "index-j_1.js": script})[0] != 0
    assert release._NoRedirect().redirect_request(None, None, 302, "", {}, "https://cdn.example/") is None


def test_reports_source_types_and_distinguishes_cover_or_summary_from_body():
    cards = [{**CARD, "id": rid} for rid in ("a", "b", "c", "d", "e", "f")]
    details = {
        "a": _view("a", readerSource="source"),
        "b": _view("b", readerSource="html"),
        "c": _view("c", readerSource="stored"),
        "d": _view("d", readerSource="text", note="仅获取到摘要。"),
        "e": _view(
            "e",
            readerSource="snapshot",
            blocks=[
                {"t": "h", "id": "analysis"},
                {"t": "p", "text": "private commentary"},
                {"t": "h", "id": "body-1"},
                {"t": "img", "src": "private.jpg"},
            ],
        ),
        "f": _view("f", readerSource="private value"),
    }
    status, report, _ = _probe(cards, details, "--all", "--require-source")
    assert status == 0
    assert "source=1 stored=1 html=1 text=1 snapshot=1 unknown=1" in report
    assert "cover_only=1 summary_only=1" in report
    assert "limited=1" in report and "missing=0" in report


def test_require_source_is_optional_and_applies_to_the_whole_sample():
    old = {**CARD, "id": "old", "readerOrigin": "snapshot", "cat": "wechat"}
    blocked = _view("old", blocks=[], readerSource="text", note="未获取到正文。")
    details = {"old": blocked, "private-id": _view(readerSource="text", note="当前为采集到的文字版。")}
    assert _probe([CARD, old], details)[0] == 0
    for cards in ([CARD], [old], [{**old, "view": {"kind": "essay"}}], [CARD, old]):
        status, report, _ = _probe(cards, details, "--require-source")
        assert status != 0 and "no readerSource=source" in report
    details["private-id"] = _view(readerSource="source")
    assert _probe([CARD, old], details, "--require-source")[0] == 0


def test_require_source_does_not_penalize_complete_stored_views():
    inline = {**CARD, "readerOrigin": "snapshot", "view": {"kind": "essay"}}
    for source in ("stored", "html", "snapshot"):
        assert _probe([inline], {"private-id": _view(readerSource=source)}, "--require-source")[0] == 0
