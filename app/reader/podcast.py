"""Podcast details, for both the live reader and stored snapshots."""
from __future__ import annotations

import re
from typing import Any

_STAMP = re.compile(
    r"(?m)^[ \t>*•\-]*[\[【(（]?(?P<clock>(?:\d{1,2}:)?\d{1,2}:[0-5]\d)"
    r"(?:[\]】)）]|[ \t\-–—|：])[ \t:：\-–—|]*(?P<body>[^\n]+)"
)


def _markers(text: str, duration: int) -> list[dict[str, Any]]:
    points: dict[int, dict] = {}
    for match in _STAMP.finditer(text):
        parts = list(map(int, match["clock"].split(":")))
        if len(parts) == 3 and parts[1] > 59:
            continue
        at = sum(value * 60**i for i, value in enumerate(reversed(parts)))
        body = match["body"].strip()
        if not body or (duration and at >= duration) or at > 86400:
            continue
        points.setdefault(at, {"at": at, "label": match["clock"], "title": body, "body": ""})
    return [points[at] for at in sorted(points)[:150]]


def _seconds(value: Any) -> float | None:
    try:
        number = float(value)
        return number if 0 <= number <= 86400 else None
    except (TypeError, ValueError, OverflowError):
        return None


def reading(data: Any, *, duration: int, source: str, raw: str = "") -> dict[str, Any]:
    """An old 原文 can be an AI evidence digest or a description, never assume verbatim speech."""
    data = data if isinstance(data, dict) else {}
    notes = str(data.get("notes") or (raw if source == "official_description" else "")).strip()
    rows = data.get("transcript")
    cues = []
    for row in rows[:6000] if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("text"), str):
            continue
        at, end = _seconds(row.get("at")), _seconds(row.get("end"))
        if at is None or not row["text"].strip():
            continue
        cue = {"at": at, "who": str(row.get("who") or "")[:100], "text": row["text"].strip()}
        if end is not None and end > at:
            cue["end"] = end
        cues.append(cue)
    cues.sort(key=lambda cue: cue["at"])
    return {
        "notes": notes[:15000],
        "chapters": _markers(notes, duration),
        "analysis": _markers(raw, duration) if source and source != "official_description" and not data.get("text") else [],
        "transcript": cues,
        "transcriptSource": source,
        "transcriptText": str(data.get("text") or "")[:300000] if not cues else "",
        "transcriptTruncated": bool(data.get("truncated")),
    }
