"""Capture delayed quotes on the feed runner, without feed credentials."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.stocks import SYMBOLS, market_quotes


def capture(path):
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    with ThreadPoolExecutor(max_workers=3) as pool:
        markets = dict(zip(SYMBOLS, pool.map(market_quotes, SYMBOLS), strict=True))
    for market, board in markets.items():
        if not board["stocks"] or not board["updated_at"]:
            raise ValueError(f"No dated quotes for {market}, retaining previous publication")
        board["snapshot"] = True
        print(market, len(board["stocks"]), board["updated_at"])
    snapshot["stocks"] = markets
    path.write_text(
        json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    capture(Path(sys.argv[1]) / "data/discovery-one.json")
