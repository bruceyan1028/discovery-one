#!/usr/bin/env python3
"""Wait until the dev workbench has published today's daily brief."""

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
    """The dev workbench did not publish today's update before the deadline."""


def _print(message: str) -> None:
    print(message, flush=True)


def _get_json(url: str, timeout: int) -> Any:
    request = urllib.request.Request(url, headers=POLL_HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def _top_signature(items: Any) -> list[tuple[str, Any]]:
    if not isinstance(items, list):
        return []
    signature: list[tuple[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        story_id = item.get("id")
        if not isinstance(story_id, (str, int)) or not story_id:
            continue
        signature.append((str(story_id), item.get("score")))
    return signature


def check_dev_ready(
    base: str,
    day: str,
    *,
    timeout: int = 60,
    fetch: JsonFetcher = _get_json,
) -> tuple[bool, str]:
    """Return whether ``day``'s public brief and static snapshot are both current."""
    base = base.rstrip("/")
    board = fetch(f"{base}/api/board", timeout)
    if not isinstance(board, dict):
        return False, "dev /api/board returned an invalid payload"
    if board.get("date") != day:
        return False, f"dev board is on {board.get('date') or 'unknown'}, waiting for {day}"
    if board.get("source") != "brief":
        return False, "dev daily brief is not published yet"
    board_top = _top_signature(board.get("top"))
    if not board_top:
        return False, "dev daily brief has no ranked stories yet"

    # The static endpoint caches its payload for five minutes. Wait until that
    # cache serves the same brief as /api/board so the downloaded site is current.
    snapshot = fetch(f"{base}/app/data/discovery-one.json?static=1", timeout)
    if not isinstance(snapshot, dict):
        return False, "dev snapshot endpoint returned an invalid payload"
    if snapshot.get("snapshot_date") != day:
        return False, f"dev snapshot is on {snapshot.get('snapshot_date') or 'unknown'}, waiting for {day}"
    daily = snapshot.get("daily") if isinstance(snapshot.get("daily"), dict) else {}
    if daily.get("date") != day:
        return False, f"dev snapshot daily is on {daily.get('date') or 'unknown'}, waiting for {day}"
    if _top_signature(daily.get("top")) != board_top:
        return False, "dev snapshot cache still holds an older brief"
    return True, f"dev update ready for {day}: daily brief published and snapshot current"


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
