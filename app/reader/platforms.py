"""Per-platform text rules: feed cleanup and reader-body policy.

Every rule here sits on the path new items take (collection → view build), so
fixing a platform's parsing fixes all future items of that platform, not just
the current data. Rules stay per-platform and can be iterated independently.
"""

from __future__ import annotations

import html
import re
from typing import Any

_TAG = re.compile(r"<[^>]+>")
_ARXIV = re.compile(r"^\s*arXiv:\S+\s*(?:Announce\s+Type[:：]\s*\S+|公告类型[:：]\s*\S+)?\s*(?:Abstract|摘要)?[:：]?\s*", re.IGNORECASE)
_APPEARED = re.compile(r"\s*The post .{0,200}? appeared first on .{0,80}?\.?\s*$", re.IGNORECASE)
_CONTINUE = re.compile(r"\s*(?:Continue reading|Read more|Read the full story)(?:\s+on|\s+at|:)?\s*.{0,120}$", re.IGNORECASE)
_BYLINE = re.compile(r"^\s*(?:作者|编辑)\s*[丨|｜:：].{0,60}$", re.MULTILINE)


def clean_summary(text: str) -> str:
    """Strip feed chrome that leaks into summaries (arXiv announces, HTML,
    \"The post … appeared first on …\", read-more tails)."""
    if not text:
        return ""
    value = html.unescape(_TAG.sub(" ", str(text)))
    value = _ARXIV.sub("", value)
    value = _APPEARED.sub("", value)
    value = _CONTINUE.sub("", value)
    value = "\n".join(line for line in value.splitlines() if not _BYLINE.match(line))
    return " ".join(value.split())


def platform_of(cat: str) -> str:
    return cat if cat in {"paper", "video", "podcast", "x", "hn", "xhs", "wechat"} else "article"


def body_policy(cat: str, abstract: str, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop a body that only repeats the abstract (papers from feed summaries)."""
    if cat != "paper" or not blocks:
        return blocks
    # A paper can repeat its abstract immediately before the first results.
    # Counting paragraphs alone would discard a following table or list.
    if any(b.get("t") in ("table", "eq", "list") for b in blocks):
        return blocks
    text = " ".join(str(b.get("text") or "") for b in blocks if b.get("t") == "p")
    if not text.strip():
        return blocks
    ref = " ".join((abstract or "").split())
    got = " ".join(text.split())
    # only when the body really is just the abstract, not a full paper that
    # happens to open with it
    if ref and len(got) <= len(ref) * 1.4 and (got[:120] == ref[:120] or ref.startswith(got[:120])):
        return []
    return blocks
