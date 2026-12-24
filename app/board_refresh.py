"""Read-through refresh for installations without a current industry collector.

Only fixed public sources are contacted. The workbench can immediately serve the
last complete view while independent lists are being checked in the background.
"""

from __future__ import annotations

import http.client
import json
import logging
import math
import re
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, SoupStrainer

from . import databoard
from .databoard import funding_history

Board = dict[str, Any]
MODEL_SOURCE = "https://artificialanalysis.ai/leaderboards/models"


def _number(value: Any) -> bool:
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def _leaderboard_data(page: bytes) -> str:
    # A single non-BMP character in the HTML can turn the whole page into a
    # four-byte Python string. Only decode the data pushes, one script at a time.
    decoder = json.JSONDecoder()
    chunks = bytearray()
    for match in re.finditer(rb"self\.__next_f\.push\(", page):
        end = page.find(b"</script>", match.end())
        try:
            part = page[match.end():end if end >= 0 else None]
            chunk, _ = decoder.raw_decode(part.decode("utf-8"))
        except ValueError:
            continue
        if isinstance(chunk, list) and len(chunk) == 2 and chunk[0] == 1 and isinstance(chunk[1], str):
            chunks.extend(chunk[1].encode("utf-8"))
    marker = b'"initialModels":'
    start = chunks.find(marker)
    if start < 0:
        return ""
    return chunks[start + len(marker):].decode("utf-8").lstrip()


def parse_leaderboard(page: bytes | str) -> list[Board]:
    """Read the publisher's public comparison table, one best effort per release."""
    data = _leaderboard_data(page if isinstance(page, bytes) else page.encode("utf-8"))
    if not data.startswith("["):
        return []
    items, _ = json.JSONDecoder().raw_decode(data)
    del data
    ranked = [
        item
        for item in items
        if isinstance(item, dict) and not item.get("deprecated") and _number(item.get("intelligenceIndex"))
    ]
    best: dict[str, Board] = {}
    for item in sorted(ranked, key=lambda row: -row["intelligenceIndex"]):
        release = item.get("release") or {}
        slug = release.get("slug") or ""
        if not re.fullmatch(r"[a-z0-9-]+", slug) or slug in best or not release.get("name"):
            continue
        scores = item.get("scores") or {}
        first, second = scores.get("frontiercode-2-0"), scores.get("terminalbench-4-1")
        input_price, output_price = item.get("price1mInputTokens"), item.get("price1mOutputTokens")
        speed, latency = item.get("outputSpeed"), item.get("timeToFirstToken")
        best[slug] = {
            "id": item.get("id"),
            "name": release["name"],
            "variant": item.get("name"),
            "creator": item.get("modelCreatorName"),
            "url": f"https://artificialanalysis.ai/models/{slug}",
            "intelligence": round(item["intelligenceIndex"], 1),
            "coding": round(50 * (first + second), 1) if _number(first) and _number(second) else None,
            "price": round((3 * input_price + output_price) / 4, 3)
            if _number(input_price) and _number(output_price)
            else None,
            "speed": round(speed, 1) if _number(speed) else None,
            "latency": round(latency, 2) if _number(latency) else None,
        }
        if len(best) == 12:
            break
    return list(best.values())


def fetch_leaderboard() -> Board:
    try:
        raw = databoard._get(MODEL_SOURCE, timeout=10)
        models = parse_leaderboard(raw)
    except (OSError, ValueError, TypeError, AttributeError):
        return {}
    # A partial response or a changed publisher schema should never erase a complete list.
    if len(models) != 12 or not all(
        any(m[key] is not None for m in models) for key in ("speed", "price", "coding", "latency")
    ):
        return {}
    return {"models": models, "sourceUrl": MODEL_SOURCE, "updatedAt": databoard.now_iso()}


def product_thumbnail(product: Board) -> str:
    """A title may be truncated in page metadata. Validate the full product heading."""
    profile = re.fullmatch(
        r"https://(?:www\.)?producthunt\.com/products/([a-z0-9-]{1,100})/?", str(product.get("url") or "")
    )
    name = str(product.get("name") or "").casefold().strip()
    if not profile or not name:
        return ""
    soup = None
    try:
        page = databoard._get(f"https://www.hunted.space/dashboard/{profile[1]}", timeout=5)
        soup = BeautifulSoup(page[:2_000_000], "html.parser", parse_only=SoupStrainer(["h1", "img"]))
        heading = soup.find("h1")
        label = heading.get_text(" ", strip=True).casefold() if heading else ""
        image = soup.select_one('img[alt="Product Thumbnail"][src]')
        if not image or not (label == name or label.startswith(name + " ")):
            return ""
        src = str(image["src"])
        parsed = urlsplit(src)
        return src if parsed.scheme == "https" and parsed.netloc == "ph-files.imgix.net" else ""
    except (OSError, ValueError):
        return ""
    finally:
        if soup is not None:
            soup.clear(decompose=True)


def _due(group: Board, seconds: int) -> bool:
    try:
        stamp = datetime.fromisoformat(group.get("updatedAt", ""))
        return (datetime.now(timezone.utc) - stamp).total_seconds() >= seconds
    except (ValueError, TypeError):
        return True


def benchmark_rows(previous: list[Board], fresh: Board) -> Board:
    # The fast leaderboard request does not return parameter counts. Reuse only
    # matching model IDs instead of requesting metadata for 200 models per poll.
    sizes = {
        row["modelId"]: row["paramsB"]
        for group in previous
        for row in group.get("rows", [])
        if row.get("modelId") and row.get("paramsB") is not None
    }
    for row in fresh.get("rows", []):
        if row.get("modelId") in sizes:
            row.setdefault("paramsB", sizes[row["modelId"]])
    return fresh


def _fetch(fetch: Callable[..., Board], *args: Any) -> Board:
    """A malformed response or dropped connection must not abort unrelated sources."""
    try:
        return fetch(*args)
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError) as exc:
        logging.getLogger(__name__).warning(
            "Board source %s failed (%s)", getattr(fetch, "__name__", "unknown"), type(exc).__name__
        )
        return {}


def updates(kind: str, previous: Board) -> Iterator[Board]:
    if kind == "dashboard":
        if _due(previous.get("leaderboard", {}), 3600):
            if leaderboard := _fetch(fetch_leaderboard):
                yield {"leaderboard": leaderboard}
        trending = previous.get("hfTrending", {})
        sections = {s["key"]: s for s in trending.get("sections", [])}
        avatars = {
            item["owner"].lower(): item["avatarUrl"]
            for section in sections.values()
            for item in section.get("items", [])
            if item.get("avatarUrl") and item.get("owner")
        }
        for key in ("models", "spaces", "datasets"):
            section = sections.get(key, {})
            if section and not _due(section if section.get("updatedAt") else trending, 3600):
                continue
            group = _fetch(databoard.fetch_hf_trending, 5, key)
            if group.get("rows"):
                for item in group["rows"]:
                    if url := avatars.get(str(item.get("owner", "")).lower()):
                        item["avatarUrl"] = url
                section = {"key": key, "label": key.title(), "items": group["rows"]}
                yield {"hfTrending": {"updatedAt": group["updatedAt"], "sections": [section]}}
        return
    if kind != "industry":
        return
    if _due(previous.get("github", {}), 900):
        yield {"github": _fetch(databoard.fetch_github)}
    funding = previous.get("funding", {})
    if _due(funding, 3600):
        latest = funding_history(funding, _fetch(databoard.fetch_funding, 80))
        if latest is not funding:
            yield {"funding": latest}
    if _due(previous.get("hfNew", {}), 900):
        yield {"hfNew": _fetch(databoard.fetch_hf_new)}
    benchmarks = previous.get("benchmarks", [])
    for spec in databoard.HF_BENCHMARKS:
        old = next((b for b in benchmarks if b["key"] == spec[0]), {})
        if _due(old, 3600):
            fresh = _fetch(databoard.fetch_benchmark, *spec)
            if fresh.get("rows"):
                yield {"benchmarks": [benchmark_rows(benchmarks, fresh)]}
