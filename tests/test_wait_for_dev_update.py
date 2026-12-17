from __future__ import annotations

from typing import Any

import pytest

from scripts.wait_for_dev_update import WaitError, check_dev_ready, wait_for_dev_update


def _payloads(
    *,
    day: str = "2026-12-17",
    board_date: str | None = None,
    source: str = "brief",
    running: bool = False,
    snapshot_day: str | None = None,
    snapshot_ids: list[str] | None = None,
) -> dict[str, Any]:
    top_ids = ["story-1", "story-2"]
    return {
        "/api/board": {
            "live": True,
            "date": board_date or day,
            "source": source,
            "top": [{"id": story_id} for story_id in top_ids],
        },
        "/api/pipeline/live": {
            "live": True,
            "running": running,
            "jobs": [
                {
                    "job": "daily",
                    "status": "running" if running else "success",
                    "stage": "brief",
                }
            ],
        },
        "/app/data/discovery-one.json?static=1": {
            "snapshot_date": snapshot_day or day,
            "daily": {
                "date": snapshot_day or day,
                "top": [{"id": story_id} for story_id in (snapshot_ids or top_ids)],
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


def test_check_dev_ready_requires_finished_brief_and_matching_cache() -> None:
    day = "2026-12-17"
    ready, message = check_dev_ready(
        "https://dev.example/",
        day,
        fetch=_fetcher(_payloads(day=day)),
    )
    assert ready is True
    assert day in message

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
        fetch=_fetcher(_payloads(day=day, running=True)),
    )
    assert ready is False
    assert "daily:brief" in message

    ready, message = check_dev_ready(
        "https://dev.example",
        day,
        fetch=_fetcher(_payloads(day=day, snapshot_ids=["old-story"])),
    )
    assert ready is False
    assert "cache" in message


def test_check_dev_ready_rejects_stale_snapshot_date() -> None:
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
            fetch=_fetcher(_payloads(running=True)),
            clock=lambda: now[0],
            sleep=fake_sleep,
            log=lambda _message: None,
        )
