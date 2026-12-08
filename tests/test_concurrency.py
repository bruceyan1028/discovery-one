from __future__ import annotations

import threading
import time

from app.util import map_concurrent


def test_map_concurrent_preserves_order():
    assert map_concurrent(lambda n: n * 2, range(10), 4) == [n * 2 for n in range(10)]


def test_map_concurrent_runs_in_parallel():
    active = 0
    peak = 0
    lock = threading.Lock()

    def work(_: int) -> int:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return 1

    assert map_concurrent(work, range(8), 4) == [1] * 8
    assert peak > 1, "calls should overlap when workers > 1"


def test_map_concurrent_handles_empty_and_single():
    assert map_concurrent(lambda n: n, [], 4) == []
    assert map_concurrent(lambda n: n + 1, [1], 4) == [2]
