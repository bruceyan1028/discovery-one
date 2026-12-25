"""Read bounded publisher transcripts while preparing a podcast detail view."""
from __future__ import annotations

import html
import json
import re
from typing import Any

from ..config import Settings
from ..fetch import FetchError, safe_get
from ..robots import is_allowed_url

_TAG_RE = re.compile(r"<[^>]+>")

def format_timestamp(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _clean_text(value: Any) -> str:
    text = html.unescape(_TAG_RE.sub(" ", str(value or "")))
    return re.sub(r"[ \t]+", " ", re.sub(r"\r\n?", "\n", text)).strip()


def _clock(value: str) -> float | None:
    match = re.fullmatch(r"(?:(\d{1,3}):)?(\d{1,2}):([0-5]\d(?:[.,]\d+)?)", value)
    if not match or (match[1] and int(match[2]) >= 60):
        return None
    return int(match[1] or 0) * 3600 + int(match[2]) * 60 + float(match[3].replace(",", "."))


def _segment_rows(segments: Any, offset: float = 0, *, time_scale: float = 1) -> list[dict[str, Any]]:
    rows = []
    for seg in segments if isinstance(segments, list) else []:
        if not isinstance(seg, dict):
            continue
        text = _clean_text(seg.get("body") or seg.get("text"))
        if not text:
            continue
        row = {"text": text, "who": _clean_text(seg.get("speaker"))[:100]}
        for field, key in (("start", "at"), ("end", "end")):
            try:
                key_time = field + "Time"
                t = (float(seg[key_time]) / time_scale if key_time in seg
                     else float(seg.get(field, seg.get(field + "_time"))))
                if 0 <= t < 86400:
                    row[key] = offset + t
            except (TypeError, ValueError, OverflowError):
                pass
        rows.append(row)
    return rows


def _timed_rows(content: str) -> list[dict[str, Any]]:
    rows = []
    for block in re.split(r"\n[ \t]*\n+", content.replace("\r\n", "\n").strip("\ufeff \n")):
        lines = block.splitlines()
        if not lines or lines[0].startswith(("NOTE", "STYLE", "REGION", "WEBVTT")):
            continue
        # A VTT cue identifier or SRT sequence number may precede the times.
        index = 0 if "-->" in lines[0] else 1
        if index >= len(lines):
            continue
        stamp = re.match(r"^\s*(\S+)\s+-->\s+(\S+)", lines[index])
        if not stamp:
            continue
        at, end = _clock(stamp[1]), _clock(stamp[2])
        body = " ".join(lines[index + 1:])
        speaker = re.match(r"\s*<v(?:\.[^\s>]+)?\s+([^>]+)>", body)
        text = _clean_text(body)
        if text and at is not None and end is not None and end > at:
            rows.append({"at": at, "end": end, "text": text, "who": speaker[1][:100] if speaker else ""})
    return rows


def _transcript_text(rows: list[dict[str, Any]], cues: list | None) -> str:
    """Keep the summary input compact, retaining exact timing separately for playback."""
    if cues is not None:
        cues.extend(rows)
    return "\n".join(f"[{format_timestamp(row['at'])}] {row['text']}" if "at" in row else row["text"]
                     for row in rows)


def parse_transcript(content: str, media_type: str = "text/plain", *, cues: list | None = None) -> str:
    media_type = (media_type or "").lower()
    if "json" in media_type:
        try:
            data = json.loads(content)
        except ValueError:
            return ""
        # Podcast Namespace v1 uses seconds. Legacy unversioned feeds in this pipeline
        # used integer milliseconds. Keep the decision consistent across a whole track.
        metadata = data if isinstance(data, dict) else {}
        segments = metadata.get("segments", data)
        if not isinstance(segments, list):
            return ""
        unit = str(metadata.get("timeUnit") or "").lower()
        fractional = any(isinstance(seg, dict) and any("." in str(seg.get(k, "")) for k in ("startTime", "endTime"))
                         for seg in segments)
        seconds = unit in {"s", "seconds"} or (not unit and (metadata.get("version") or fractional))
        return _transcript_text(_segment_rows(segments, time_scale=1 if seconds else 1000), cues)
    if "vtt" in media_type or "subrip" in media_type or "srt" in media_type or "-->" in content[:500]:
        return _transcript_text(_timed_rows(content), cues)
    # Plain transcripts are readable, but no artificial timestamps should drive the player.
    return _clean_text(content)


def _track_rank(track: dict[str, str]) -> tuple[int, bool]:
    mime = str(track.get("type") or "").lower()
    path = str(track.get("url") or "").partition("?")[0].lower()
    rank = next((i for i, tokens in enumerate((("vtt",), ("srt", "subrip"), ("json",)))
                 if any(t in mime or path.endswith("." + t) for t in tokens)), 3)
    return rank, track.get("language", "") not in {"", "en", "zh", "zh-CN", "zh-Hans"}


def from_feed(analysis: dict, settings: Settings) -> dict:
    tracks = analysis.get("podcast_tracks")
    if settings.demo_mode or not isinstance(tracks, list) or analysis.get("transcript") or analysis.get("text"):
        return analysis
    for track in sorted((t for t in tracks if isinstance(t, dict)), key=_track_rank)[:2]:
        url = str(track.get("url") or "")
        if not url.startswith(("https://", "http://")):
            continue
        try:
            if not is_allowed_url(url, settings):
                continue
            result = safe_get(url, settings=settings, timeout=min(settings.fetch_timeout, 10),
                              max_bytes=min(settings.fetch_max_bytes, 2_000_000))
            if result.status != 200 or "html" in result.content_type:
                continue
            rank, _ = _track_rank(track)
            kind = ("text/vtt", "application/x-subrip", "application/json", result.content_type)[rank]
            rows: list = []
            text = parse_transcript(result.text, kind, cues=rows)
        except (FetchError, ValueError, RecursionError, UnicodeError):
            continue
        if not text:
            continue
        data = {**analysis, "transcript_source": "rss_transcript"}
        if rows and all("at" in r for r in rows):
            kept, remaining = [], 300_000
            for row in rows[:6000]:
                if remaining <= 0:
                    break
                kept.append({**row, "text": row["text"][:remaining]})
                remaining -= len(row["text"])
            data.update(transcript=kept, truncated=len(rows) > len(kept) or remaining < 0)
        else:
            data.update(text=text[:300_000], truncated=len(text) > 300_000)
        return data
    return analysis
