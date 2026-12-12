#!/usr/bin/env python3
"""Vendor the company marks used by the funding board.

Funding events point at recentfunding.com profile pages, which render the
company's real mark through logo.dev.  The dev cluster has no egress, so the
profile -> mark mapping is stored next to the snapshot and the images are
cached under ``app/board_media`` keyed by the mark URL.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT = ROOT / "app" / "board_snapshots" / "industry-board-latest.json"
DEFAULT_MAPPING = ROOT / "app" / "board_funding_logos.json"
DEFAULT_MEDIA = ROOT / "app" / "board_media"
ORIGIN = "https://recentfunding.com"
LOGO_RE = re.compile(r'<img src="(/logo/e/[^"]+)" alt="[^"]*logo"')


def curl(url: str, *, binary: bool = False, timeout: int = 30):
    result = subprocess.run(
        ["curl", "-sSL", "--max-time", str(timeout), "-A", "Mozilla/5.0", url],
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout if binary else result.stdout.decode("utf-8", "replace")


def profile_logo(profile: str) -> tuple[str, str] | None:
    try:
        page = curl(profile)
    except RuntimeError:
        return None
    match = LOGO_RE.search(page)
    if not match:
        return None
    return profile, ORIGIN + match.group(1)


def media_path(media: Path, url: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return media / f"{digest}.img"


def cache_image(media: Path, url: str) -> bool:
    target = media_path(media, url)
    if target.is_file() and target.with_suffix(".type").is_file():
        return True
    try:
        payload = curl(url, binary=True)
    except RuntimeError:
        return False
    if not payload.startswith(b"\x89PNG") and not payload.startswith(b"RIFF"):
        if not payload:
            return False
    media.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    target.with_suffix(".type").write_text("image/webp", encoding="ascii")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--mapping", type=Path, default=DEFAULT_MAPPING)
    parser.add_argument("--media", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()

    snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
    items = (snapshot.get("funding") or {}).get("items") or []
    profiles = sorted(
        {
            str(item.get("profileUrl") or "").strip()
            for item in items
            if str(item.get("profileUrl") or "").startswith("https://")
        }
    )
    print(f"{len(items)} funding events, {len(profiles)} company profiles")

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        found = [row for row in pool.map(profile_logo, profiles) if row]
    logos = dict(found)
    print(f"resolved marks for {len(logos)}/{len(profiles)} profiles")

    args.mapping.parent.mkdir(parents=True, exist_ok=True)
    args.mapping.write_text(
        json.dumps(
            {
                "source": ORIGIN,
                "generatedAt": date.today().isoformat(),
                "logos": dict(sorted(logos.items())),
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )

    urls = sorted(set(logos.values()))
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        cached = list(pool.map(lambda url: cache_image(args.media, url), urls))
    print(f"cached {sum(cached)}/{len(urls)} marks under {args.media}")
    return 0 if cached else 1


if __name__ == "__main__":
    raise SystemExit(main())
