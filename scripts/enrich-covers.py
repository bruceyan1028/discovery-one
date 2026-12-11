#!/usr/bin/env python3
"""Resolve real cover images for a workbench snapshot's stories.

Uses the project's own safe fetcher and the same rules as the pipeline: first an
image the reader payload already carries, then `og:image` / `twitter:image`,
then the first content figure (arXiv HTML included). Stories whose host refuses
the request keep no image, and the frontend falls back to its generated cover.

Usage:
    python3 scripts/enrich-covers.py                 # top 12 stories, web/public snapshot
    python3 scripts/enrich-covers.py --top 0         # every article
    python3 scripts/enrich-covers.py --set ID=URL    # a cover resolved out of band

The snapshot is rewritten the same way the exporter writes it, so the diff stays small.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.covers import block_image, html_image, meta_cover, view_cover, youtube_cover  # noqa: E402
from app.reader.extract import fetch_html, html_to_blocks  # noqa: E402

ARXIV = re.compile(r"arxiv\.org/(?:abs|pdf)/([^?#]+)")


def arxiv_id(url: str) -> str | None:
    match = ARXIV.search(url or "")
    if not match:
        return None
    return match.group(1).removesuffix(".pdf").strip("/")


def resolve(article: dict, settings) -> tuple[str | None, str]:
    cover = view_cover(article.get("view"))
    if cover:
        return cover, "view"
    url = str(article.get("url") or "")
    if article.get("cat") == "video":
        cover = youtube_cover(url)
        if cover:
            return cover, "youtube"
    aid = arxiv_id(url)
    if aid:
        html_url = f"https://arxiv.org/html/{aid}"
        html = fetch_html(html_url, settings)
        if html:
            blocks = html_to_blocks(html, base=html_url, limit=160)
            cover = meta_cover(html, html_url) or block_image(blocks) or html_image(html, html_url)
            if cover:
                return cover, "arxiv-figure"
        return None, "none"
    html = fetch_html(url, settings) if url else None
    if html:
        blocks = html_to_blocks(html, base=url, limit=80)
        cover = meta_cover(html, url) or block_image(blocks) or html_image(html, url)
        if cover:
            return cover, "page"
    return None, "none"


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve cover images for a workbench snapshot")
    parser.add_argument("snapshots", nargs="*", default=["web/public/data/discovery-one.json"])
    parser.add_argument("--top", type=int, default=12, help="resolve the top N daily stories (0 = every article)")
    parser.add_argument("--set", action="append", default=[], metavar="ID=URL",
                        help="use this cover for a story (repeatable), e.g. when a host blocks fetches")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    forced = {}
    for item in args.set:
        if "=" in item:
            key, value = item.split("=", 1)
            forced[key.strip()] = value.strip()

    settings = get_settings()
    for rel in args.snapshots:
        path = (ROOT / rel).resolve() if not Path(rel).is_absolute() else Path(rel)
        data = json.loads(path.read_text(encoding="utf-8"))
        by_id = {a["id"]: a for a in data.get("articles", [])}
        ids = [t["id"] for t in data.get("daily", {}).get("top", [])]
        ids = ids[: args.top] if args.top else list(by_id)
        changed = 0
        for signal_id in ids:
            article = by_id.get(signal_id)
            if not article or article.get("image"):
                continue
            if signal_id in forced:
                cover, via = forced[signal_id], "manual"
            else:
                cover, via = resolve(article, settings)
            print(f"{signal_id[:8]}  {article.get('cat', '?'):8}  {via:12}  {cover or '—'}")
            if cover:
                article["image"] = cover
                changed += 1
            time.sleep(0.4)
        if changed and not args.dry_run:
            payload = json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/") + "\n"
            path.write_text(payload, encoding="utf-8")
            print(f"\n{path}: +{changed} covers")
        else:
            print(f"\n{path}: {changed} covers" + (" (dry run)" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
