"""Google Translate fallback (the free ``gtx`` endpoint) for the daily build.

The model budget is bounded and a stateless Pages run starts from a fresh
database, so titles, summaries and article paragraphs regularly outnumber what
the LLM can translate. This module fills that gap without a key: text is
batched through ``translate.googleapis.com/translate_a/t`` (the same endpoint
browser widgets use), failures leave the original text untouched, and nothing
here is on a path where a wrong answer would be worse than no answer.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from .util import map_concurrent

log = logging.getLogger("gtranslate")

ENDPOINT = "https://translate.googleapis.com/translate_a/t"
USER_AGENT = "Mozilla/5.0 (compatible; DiscoveryOne/1.0; +https://github.com/bruceyan1028/discovery-one)"
MAX_BATCH_ITEMS = 20
MAX_BATCH_CHARS = 1800
MAX_ITEM_CHARS = 4000
TIMEOUT = 15


def _request(texts: list[str], target: str) -> list[str] | None:
    """One batched call; None when the endpoint failed or answered oddly."""
    params: list[tuple[str, str]] = [("client", "gtx"), ("sl", "auto"), ("tl", target), ("dt", "t")]
    params.extend(("q", text) for text in texts)
    url = f"{ENDPOINT}?{urllib.parse.urlencode(params)}"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            data = json.loads(response.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    if not isinstance(data, list) or len(data) != len(texts):
        return None
    out: list[str] = []
    for item in data:
        if isinstance(item, list) and item and isinstance(item[0], str):
            out.append(item[0])
        else:
            out.append("")
    return out


def translate_texts(
    texts: list[str],
    *,
    target: str = "zh-CN",
    workers: int = 3,
) -> list[str]:
    """Translate ``texts`` in order; failed entries come back as empty strings."""
    items = [str(text or "").strip()[:MAX_ITEM_CHARS] for text in texts]
    if not items:
        return []

    batches: list[list[int]] = []
    current: list[int] = []
    size = 0
    for index, text in enumerate(items):
        if not text:
            continue
        if current and (size + len(text) > MAX_BATCH_CHARS or len(current) >= MAX_BATCH_ITEMS):
            batches.append(current)
            current, size = [], 0
        current.append(index)
        size += len(text)
    if current:
        batches.append(current)

    results = [""] * len(items)

    def _run(batch: list[int]) -> tuple[list[int], list[str] | None]:
        payload = [items[index] for index in batch]
        got = _request(payload, target)
        if got is None:
            got = _request(payload, target)  # one retry: the endpoint rate-limits bursts
        return batch, got

    for batch, got in map_concurrent(_run, batches, workers):
        if not got:
            continue
        for index, translated in zip(batch, got, strict=False):
            value = str(translated or "").strip()
            if value:
                results[index] = value
    return results
