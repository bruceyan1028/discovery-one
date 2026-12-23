from __future__ import annotations

import datetime as dt
import urllib.error
from typing import Any

import pytest

from scripts.wait_for_dev_update import CN_TZ, WaitError, check_dev_ready, wait_for_dev_update


def _payloads(
    *,
    day: str = "2026-12-17",
    board_date: str | None = None,
    source: str = "brief",
    snapshot_day: str | None = None,
    board_scores: list[int] | None = None,
    snapshot_scores: list[int] | None = None,
    snapshot_ids: list[str] | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    top_ids = ["story-1", "story-2", "story-3"]
    scores = board_scores or [70, 60, 50]
    snapshot_scores = snapshot_scores or scores
    ids = snapshot_ids or top_ids
    timestamp = generated_at or dt.datetime.now(CN_TZ).isoformat()
    return {
        "/api/board": {
            "live": True,
            "date": board_date or day,
            "source": source,
            "top": [{"id": story_id, "score": score} for story_id, score in zip(top_ids, scores, strict=True)],
        },
        "/app/data/discovery-one.json?static=1": {
            "generated_at": timestamp,
            "snapshot_date": snapshot_day or day,
            "daily": {
                "date": snapshot_day or day,
                "top": [
                    {"id": story_id, "score": score}
                    for story_id, score in zip(ids, snapshot_scores, strict=True)
                ],
            },
        },
    }


def _fetcher(payloads: dict[str, Any]):
    def fetch(url: str, _timeout: int) -> Any:
        for path, payload in payloads.items():
            if url.endswith(path):
                return payload
        raise AssertionError(f"unexpected URL: {url}")

    return fetch


def test_check_dev_ready_accepts_filtered_snapshot_with_matching_entries() -> None:
    payloads = _payloads(snapshot_ids=["story-1", "story-3"], snapshot_scores=[70, 50])
    ready, message = check_dev_ready(
        "https://dev.example/",
        "2026-12-17",
        fetch=_fetcher(payloads),
    )
    assert ready is True
    assert "2026-12-17" in message


@pytest.mark.parametrize("status", [401, 403, 404])
def test_scheduled_sync_can_verify_a_public_brief_when_the_api_is_unavailable(status):
    now = dt.datetime(2026, 12, 17, 12, 0, tzinfo=CN_TZ)
    payloads = _payloads(generated_at=now.isoformat())
    export = payloads["/app/data/discovery-one.json?static=1"]
    live = {**export, "daily": payloads["/api/board"]}

    def fetch(url, timeout):
        if url.endswith("/api/board"):
            raise urllib.error.HTTPError(url, status, "Unavailable", {}, None)
        if url.endswith("/app/data/discovery-one.json"):
            return live
        return _fetcher(payloads)(url, timeout)

    def ready():
        return check_dev_ready("https://dev.example", "2026-12-17", fetch=fetch, now=now)[0]

    assert not ready()
    export["daily"]["source"] = "brief"
    assert ready()
    live["daily"]["source"] = "records"
    assert not ready()
    live["daily"]["source"] = "brief"
    live["generated_at"] = "2026-12-17T11:30:00+08:00"
    assert not ready()
    live["generated_at"] = now.isoformat()
    export["daily"]["top"].reverse()
    assert not ready()
    export["daily"]["top"].reverse()
    export.pop("generated_at")
    assert not ready()


def test_check_dev_ready_requires_published_brief_and_current_cache() -> None:
    day = "2026-12-17"
    ready, message = check_dev_ready(
        "https://dev.example",
        day,
        fetch=_fetcher(_payloads(day=day, source="records")),
    )
    assert ready is False
    assert "brief" in message

    ready, message = check_dev_ready(
        "https://dev.example",
        day,
        fetch=_fetcher(_payloads(day=day, snapshot_ids=["story-1", "story-4"], snapshot_scores=[70, 50])),
    )
    assert ready is False
    assert "cache" in message

    ready, message = check_dev_ready(
        "https://dev.example",
        day,
        fetch=_fetcher(_payloads(day=day, snapshot_scores=[70, 59, 50])),
    )
    assert ready is False
    assert "cache" in message


def test_check_dev_ready_rejects_stale_board_or_snapshot_date() -> None:
    day = "2026-12-17"
    ready, message = check_dev_ready(
        "https://dev.example",
        day,
        fetch=_fetcher(_payloads(day=day, board_date="2026-12-16")),
    )
    assert ready is False
    assert "2026-12-16" in message

    ready, message = check_dev_ready(
        "https://dev.example",
        day,
        fetch=_fetcher(_payloads(day=day, snapshot_day="2026-12-16")),
    )
    assert ready is False
    assert "snapshot" in message


def test_check_dev_ready_rejects_old_snapshot_cache() -> None:
    now = dt.datetime(2026, 12, 17, 12, 0, tzinfo=CN_TZ)
    ready, message = check_dev_ready(
        "https://dev.example",
        "2026-12-17",
        now=now,
        fetch=_fetcher(_payloads(generated_at="2026-12-17T11:45:00+08:00")),
    )
    assert ready is False
    assert "old" in message


def test_check_dev_ready_requires_ranked_stories() -> None:
    payloads = _payloads()
    payloads["/api/board"]["top"] = []
    ready, message = check_dev_ready("https://dev.example", "2026-12-17", fetch=_fetcher(payloads))
    assert ready is False
    assert "no ranked stories" in message


def test_wait_for_dev_update_retries_transient_errors() -> None:
    day = "2026-12-17"
    ready_payloads = _payloads(day=day)
    attempts = 0

    def fetch(url: str, timeout: int) -> Any:
        nonlocal attempts
        if url.endswith("/api/board"):
            attempts += 1
            if attempts == 1:
                raise TimeoutError("temporary outage")
        return _fetcher(ready_payloads)(url, timeout)

    now = [0.0]
    delays: list[float] = []
    messages: list[str] = []

    def fake_clock() -> float:
        return now[0]

    def fake_sleep(seconds: float) -> None:
        delays.append(seconds)
        now[0] += seconds

    result = wait_for_dev_update(
        "https://dev.example",
        day,
        timeout_seconds=120,
        poll_seconds=30,
        fetch=fetch,
        clock=fake_clock,
        sleep=fake_sleep,
        log=messages.append,
    )

    assert "ready" in result
    assert delays == [30.0]
    assert any("request failed" in message for message in messages)


def test_wait_for_dev_update_times_out() -> None:
    now = [0.0]

    def fake_sleep(seconds: float) -> None:
        now[0] += seconds

    with pytest.raises(WaitError, match="not ready"):
        wait_for_dev_update(
            "https://dev.example",
            "2026-12-17",
            timeout_seconds=90,
            poll_seconds=30,
            fetch=_fetcher(_payloads(source="records")),
            clock=lambda: now[0],
            sleep=fake_sleep,
            log=lambda _message: None,
        )
