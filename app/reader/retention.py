"""Reader quality checks shared by the live workbench and the public export."""

from __future__ import annotations

from collections import Counter
from typing import Any


def lost_layout(previous: dict[str, Any], fresh: dict[str, Any]) -> bool:
    """Only a known fallback can lose to an older layout of the same article.

    A newly fetched source is authoritative, including when the publisher
    has removed a figure. Never merge old images into different paragraphs.
    """
    if previous.get("kind") != "essay" or fresh.get("kind") != "essay":
        return False
    if previous.get("readerSource") not in ("source", "stored", "html") or previous.get("note"):
        return False
    if fresh.get("readerSource") not in ("text", "snapshot"):
        return False
    if any(word in str(fresh.get("note") or "") for word in ("受限", "付费", "登录")):
        return False
    if previous.get("readerRev") != fresh.get("readerRev"):
        return False

    def figures(view):
        return Counter(
            b["t"] for b in (view.get("blocks") or [])
            if isinstance(b, dict) and b.get("t") in ("img", "table", "video", "eq")
        )

    return bool(figures(previous) - figures(fresh))
