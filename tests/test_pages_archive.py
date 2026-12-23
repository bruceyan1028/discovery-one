import json
from copy import deepcopy
from io import BytesIO

import pytest

from scripts.pages_archive import PLATFORMS, can_deploy, preserves_archive, split_feeds, validate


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
