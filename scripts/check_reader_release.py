#!/usr/bin/env python3
"""Check the deployed reader shell and sample live article details. Print aggregate counts only."""

from __future__ import annotations

import argparse
import http.client
import json
import re
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

MIN_REV = 5
CATEGORIES = ("article", "wechat")
STRUCTURE = ("img", "video", "list", "quote", "table", "code", "eq")
SOURCES = ("source", "stored", "html", "text", "snapshot")
FETCH_ERRORS = (OSError, ValueError, http.client.HTTPException)


def _revision(value: object) -> int:
    text = str(value)
    return int(text) if len(text) <= 9 and text.isascii() and text.isdigit() else 0


class _Shell(HTMLParser):
    revision = 0

    def __init__(self):
        super().__init__()
        self.entries = set()

    def handle_starttag(self, tag, attrs):
        meta = dict(attrs)
        if tag == "meta" and meta.get("name") == "d1-reader-rev":
            self.revision = _revision(meta.get("content"))
        if tag == "script" and meta.get("src"):
            self.entries.add(meta["src"])
        if tag == "link" and meta.get("rel") == "stylesheet" and meta.get("href"):
            self.entries.add(meta["href"])


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A redirect to a login service or CDN is not a successful local bundle response.
    def redirect_request(self, *args):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _read(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
    with _OPENER.open(request, timeout=30) as response:
        if (
            urlsplit(url).path.endswith((".js", ".css"))
            and "html" in response.headers.get("Content-Type", "").lower()
        ):
            raise ValueError("HTML asset response")
        return response.read()


def _assets(index: str, entries: set[str]) -> bool:
    """Resolve Vite's two entry files and its Reader dependencies relative to the importing file."""

    def files(parent: str, paths, name: str) -> dict[str, str]:
        result = {}
        for path in paths:
            url = urljoin(parent, path)
            parsed = urlsplit(url)
            if parsed[:2] != urlsplit(index)[:2]:
                continue
            match = re.fullmatch(rf"/app/assets/{name}-[\w-]+\.(js|css)", parsed.path)
            if match and result.setdefault(match[1], url) != url:
                raise ValueError("conflicting asset hashes")
        return result

    def load(url: str) -> str:
        body = _read(url).decode("utf-8-sig").lstrip()
        if not body or body.startswith("<"):
            raise ValueError("empty or HTML asset response")
        return body

    try:
        main = files(index, entries, "index")
        if len(main) != 2:
            return False
        load(main["css"])
        script = load(main["js"])
        refs = re.findall(r"""["'\x60]([^"'\x60\s]*Reader-[\w-]+\.(?:js|css))["'\x60]""", script)
        chunks = files(main["js"], refs, "Reader")
        if len(chunks) != 2:
            return False
        for url in chunks.values():
            load(url)
    except FETCH_ERRORS:
        return False
    return True


def _needs_source(origin: str, stats: Counter[str]) -> bool:
    if origin == "snapshot-missing":
        return True
    if origin == "snapshot-inline":
        return bool(stats["cover_only"] or stats["limited"])
    return bool(stats["text"])


def _detail(base: str, rid: str) -> Counter[str]:
    """Validate the response used by Reader, even if the snapshot already supplied an old view."""
    missing = Counter(missing=1)
    if not isinstance(rid, str) or not rid.strip() or rid in (".", ".."):
        return missing
    try:
        payload = json.loads(_read(f"{base}/data/live-view/{quote(rid, safe='')}"))
    except FETCH_ERRORS:
        return missing
    if not isinstance(payload, dict) or payload.get("id") != rid:
        return missing
    view = payload.get("view")
    if not isinstance(view, dict) or view.get("kind") != "essay" or not isinstance(view.get("toc"), list):
        return missing
    blocks = view.get("blocks")
    if not isinstance(blocks, list) or not all(isinstance(b, dict) for b in blocks):
        return missing
    current = _revision(view.get("readerRev", payload.get("readerRev"))) >= MIN_REV
    stats = Counter(current=1) if current else Counter(outdated=1)
    via = view.get("readerSource")
    stats[via if via in SOURCES else "unknown"] += 1
    # A generated AI section or a table of contents alone is not a source article.
    if blocks and blocks[0].get("id") == "analysis":
        start = next(
            (i for i, b in enumerate(blocks) if b.get("t") == "h" and str(b.get("id")).startswith("body-")),
            len(blocks),
        )
        blocks = blocks[start:]
    content = [
        b
        for b in blocks
        if b.get("t") in STRUCTURE or (b.get("t") == "p" and str(b.get("text") or "").strip())
    ]
    note = str(view.get("note") or "").strip()
    if len(content) == 1 and content[0]["t"] == "img":
        stats["cover_only"] += 1
    if "摘要" in note:
        stats["summary_only"] += 1
    if any(word in note for word in ("摘要", "未获取", "受限", "仅有中文", "无法获取")):
        stats["limited"] += 1
    elif not content:
        stats["missing"] += 1
    elif note:
        stats["fallback"] += 1
    for block in blocks:
        if block.get("t") in STRUCTURE:
            stats[block["t"]] += 1
        if block.get("inlines"):
            stats["inline"] += 1
    if any(stats[k] for k in (*STRUCTURE, "inline")):
        stats["structured"] += 1
    return stats


def check(base: str, *, full: bool = False, require_source: bool = False) -> bool:
    base = base.rstrip("/")
    index = f"{base}/app/index.html"
    shell = _Shell()
    try:
        shell.feed(_read(index).decode())
        shell.close()
    except FETCH_ERRORS:
        shell.revision = 0
    assets = _assets(index, shell.entries)
    print(
        f"frontend readerRev={shell.revision or 'missing'} required>={MIN_REV} assets={'ok' if assets else 'failed'}"
    )
    try:
        snapshot = json.loads(_read(f"{base}/app/data/discovery-one.json"))
    except FETCH_ERRORS:
        snapshot = None
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("articles"), list):
        print("snapshot unavailable")
        return False
    cards = [a for a in snapshot["articles"] if isinstance(a, dict) and a.get("cat") in CATEGORIES]
    marked = any(card.get("readerOrigin") == "snapshot" for card in cards)
    if not marked:
        print("readerOrigin markers absent; grouping by origin unavailable")
    groups = defaultdict(list)
    for card in cards:
        origin = "realtime" if marked else "ungrouped"
        if card.get("readerOrigin") == "snapshot":
            origin = "snapshot-inline" if card.get("view") else "snapshot-missing"
        groups[card["cat"], origin].append(card.get("id"))

    ok = assets and shell.revision >= MIN_REV and bool(cards)
    opportunities = sources = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        for (cat, origin), ids in sorted(groups.items()):
            sample = ids if full else ids[:2]
            totals: Counter[str] = Counter()
            for result in pool.map(lambda rid: _detail(base, rid), sample):
                totals.update(result)
                opportunities += _needs_source(origin, result)
            sources += totals["source"]
            ok = ok and not totals["outdated"] and not totals["missing"]
            labels = (
                "current",
                "outdated",
                "missing",
                "limited",
                "fallback",
                "cover_only",
                "summary_only",
                *SOURCES,
                "unknown",
                "structured",
                *STRUCTURE,
                "inline",
            )
            counts = " ".join(f"{key}={totals[key]}" for key in labels)
            print(f"{cat} {origin} total={len(ids)} checked={len(sample)} {counts}", flush=True)
    if not cards:
        print("no article or wechat cards")
    if require_source and opportunities and not sources:
        print(f"no readerSource=source across the sample despite {opportunities} upgrade candidates")
        return False
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="HTTP(S) origin of the dev workbench")
    parser.add_argument(
        "--all",
        action="store_true",
        help="check every card instead of two per group. This can trigger many requests to source websites.",
    )
    parser.add_argument(
        "--require-source",
        action="store_true",
        help="require at least one readerSource=source when sampled stories include text-only or missing bodies",
    )
    args = parser.parse_args(argv)
    parsed = urlsplit(args.base)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        parser.error("--base must be an HTTP(S) origin without credentials, query or fragment")
    return 0 if check(args.base, full=args.all, require_source=args.require_source) else 1


if __name__ == "__main__":
    raise SystemExit(main())
