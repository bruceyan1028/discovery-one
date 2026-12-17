#!/usr/bin/env python3
"""Wait until the dev workbench has published today's finished daily update."""

from __future__ import annotations

import argparse
import datetime as dt
import http.client
import json
import sys
import time
import urllib.request
from typing import Any, Callable

CN_TZ = dt.timezone(dt.timedelta(hours=8))
POLL_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "DiscoveryOnePagesSnapshot/0.1",
}
JsonFetcher = Callable[[str, int], Any]


class WaitError(RuntimeError):
    """The dev workbench did not finish updating before the deadline."""


def _print(message: str) -> None:
    print(message, flush=True)


def _get_json(url: str, timeout: int) -> Any:
    request = urllib.request.Request(url, headers=POLL_HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def _top_ids(items: Any) -> list[str]:
    if not isinstance(items, list):
        return []
    return [
        str(item["id"])
        for item in items
        if isinstance(item, dict) and item.get("id") and isinstance(item.get("id"), (str, int))
    ]


def _running_jobs(live: dict[str, Any]) -> list[str]:
    running: list[str] = []
    for job in live.get("jobs") or []:
        if not isinstance(job, dict) or job.get("status") != "running":
            continue
        name = str(job.get("job") or "pipeline")
        stage = str(job.get("stage") or job.get("status") or "")
        running.append(f"{name}:{stage}" if stage else name)
    return running


def check_dev_ready(
    base: str,
    day: str,
    *,
    timeout: int = 60,
    fetch: JsonFetcher = _get_json,
) -> tuple[bool, str]:
    """Return whether ``day``'s dev data is published and no pipeline job is running."""
    base = base.rstrip("/")
    board = fetch(f"{base}/api/board", timeout)
    if not isinstance(board, dict):
        return False, "dev /api/board returned an invalid payload"
    if board.get("date") != day:
        return False, f"dev board is on {board.get('date') or 'unknown'}, waiting for {day}"
    if board.get("source") != "brief":
        return False, "dev daily brief is not published yet"
    board_top = _top_ids(board.get("top"))
    if not board_top:
        return False, "dev daily brief has no ranked stories yet"

    live = fetch(f"{base}/api/pipeline/live", timeout)
    if not isinstance(live, dict):
        return False, "dev /api/pipeline/live returned an invalid payload"
    if live.get("live"):
        running = _running_jobs(live)
        if live.get("running") or running:
            detail = ", ".join(running) if running else "unknown job"
            return False, f"dev pipeline is still running: {detail}"

    # The static endpoint caches its payload for five minutes. Wait until that
    # cache holds the same brief as /api/board so the downloaded site is final.
    snapshot = fetch(f"{base}/app/data/discovery-one.json?static=1", timeout)
    if not isinstance(snapshot, dict):
        return False, "dev snapshot endpoint returned an invalid payload"
    if snapshot.get("snapshot_date") != day:
        return False, f"dev snapshot is on {snapshot.get('snapshot_date') or 'unknown'}, waiting for {day}"
    daily = snapshot.get("daily") if isinstance(snapshot.get("daily"), dict) else {}
    if daily.get("date") != day:
        return False, f"dev snapshot daily is on {daily.get('date') or 'unknown'}, waiting for {day}"
    if _top_ids(daily.get("top")) != board_top:
        return False, "dev snapshot cache still holds an older brief"
    return True, f"dev update ready for {day}: brief published, pipeline idle, snapshot current"


def wait_for_dev_update(
    base: str,
    day: str,
    *,
    timeout_seconds: int,
    poll_seconds: int = 60,
    request_timeout: int = 60,
    fetch: JsonFetcher = _get_json,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = _print,
) -> str:
    """Poll until the dev update is ready or raise ``WaitError`` at the deadline."""
    deadline = clock() + max(0, timeout_seconds)
    last_status: str | None = None
    while True:
        try:
            ready, status = check_dev_ready(base, day, timeout=request_timeout, fetch=fetch)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            ready, status = False, f"dev API request failed: {exc}"
        if ready:
            log(status)
            return status
        if status != last_status:
            log(status)
            last_status = status
        remaining = deadline - clock()
        if remaining <= 0:
            raise WaitError(f"dev update was not ready within {timeout_seconds}s: {status}")
        sleep(min(max(1, poll_seconds), remaining))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="dev site origin")
    parser.add_argument(
        "--day",
        help="expected daily date (YYYY-MM-DD); defaults to today in Asia/Shanghai",
    )
    parser.add_argument("--timeout-seconds", type=int, default=7200)
    parser.add_argument("--poll-seconds", type=int, default=60)
    parser.add_argument("--request-timeout", type=int, default=60)
    args = parser.parse_args(argv)
    if args.day:
        try:
            dt.datetime.strptime(args.day, "%Y-%m-%d")
        except ValueError:
            parser.error("--day must be YYYY-MM-DD")
        day = args.day
    else:
        day = dt.datetime.now(CN_TZ).date().isoformat()
    try:
        wait_for_dev_update(
            args.base,
            day,
            timeout_seconds=max(0, args.timeout_seconds),
            poll_seconds=max(1, args.poll_seconds),
            request_timeout=max(1, args.request_timeout),
        )
    except WaitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
