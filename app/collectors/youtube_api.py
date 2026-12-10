"""YouTube collector using the official YouTube Data API v3.

Uses the channel's uploads playlist (1 quota unit per page) rather than search
(100 units). It stores video title, description and watch link; duration and
the thumbnail URL come from one ``videos.list`` call per 50 uploads. No video
or audio is downloaded and no transcript is fetched.

`YOUTUBE_API_KEY` is required. Transcript extraction, when desired, remains a
separate yt-dlp/ASR step outside this collector.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlencode, urlsplit

from ..config import Settings
from ..util import truncate
from . import CollectorError, RawItem, clean_items
from .platform_http import get_json

_ISO_DURATION = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def _duration_seconds(value: Any) -> int:
    """ISO 8601 duration from the API (``PT1H2M3S``) → seconds."""
    match = _ISO_DURATION.match(str(value or ""))
    if not match:
        return 0
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _durations(base: str, key: str, ids: list[str], timeout: int) -> dict[str, int]:
    """Durations by video id; a failed lookup leaves the video playable, just untimed."""
    out: dict[str, int] = {}
    for start in range(0, len(ids), 50):
        chunk = ids[start : start + 50]
        try:
            data = get_json(
                f"{base}/videos?{urlencode({'part': 'contentDetails', 'id': ','.join(chunk), 'key': key})}",
                timeout=timeout,
            )
        except CollectorError:
            continue
        for row in data.get("items") or []:
            video_id = str(row.get("id") or "")
            seconds = _duration_seconds((row.get("contentDetails") or {}).get("duration"))
            if video_id and seconds:
                out[video_id] = seconds
    return out


def _channel_id(source: dict[str, Any]) -> str:
    config = source.get("config") or {}
    channel_id = str(config.get("channel_id") or "").strip()
    if not channel_id:
        parts = urlsplit(str(source.get("url") or ""))
        segments = [part for part in parts.path.split("/") if part]
        if len(segments) >= 2 and segments[0] == "channel":
            channel_id = segments[1]
    if not channel_id.startswith("UC") or len(channel_id) < 20:
        raise CollectorError("youtube_api_source: channel_id is required")
    return channel_id


def collect_youtube_api(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    if not settings.youtube_api_key:
        raise CollectorError("youtube_api_auth: set YOUTUBE_API_KEY to use official YouTube Data API")
    channel_id = _channel_id(source)
    config = source.get("config") or {}
    max_items = max(1, min(int(config.get("max_items", 20) or 20), 50))
    base = settings.youtube_api_base.rstrip("/")
    key = settings.youtube_api_key

    channel = get_json(
        f"{base}/channels?{urlencode({'part': 'contentDetails', 'id': channel_id, 'key': key})}",
        timeout=settings.youtube_timeout,
    )
    rows = channel.get("items") or []
    uploads = (
        rows[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")
        if rows
        else ""
    )
    if not uploads:
        raise CollectorError(f"youtube_api_channel: channel {channel_id} not found")

    playlist = get_json(
        f"{base}/playlistItems?"
        f"{urlencode({'part': 'snippet,contentDetails', 'playlistId': uploads, 'maxResults': max_items, 'key': key})}",
        timeout=settings.youtube_timeout,
    )
    items: list[RawItem] = []
    for row in playlist.get("items") or []:
        snippet = row.get("snippet") or {}
        video_id = str((row.get("contentDetails") or {}).get("videoId") or snippet.get("resourceId", {}).get("videoId") or "")
        title = str(snippet.get("title") or "").strip()
        if not video_id or not title or title == "Private video":
            continue
        items.append(
            RawItem(
                title=truncate(title, 200),
                url=f"https://www.youtube.com/watch?v={video_id}",
                summary=truncate(str(snippet.get("description") or ""), 600),
                published=snippet.get("publishedAt"),
                content_type="video",
                guid=video_id,
                extra={"video_id": video_id},
            )
        )
    # the reader embeds the official player, so no media is stored; the poster
    # and duration are what the page needs to draw its own chrome first
    durations = _durations(base, key, [item.extra["video_id"] for item in items], settings.youtube_timeout)
    for item in items:
        video_id = item.extra["video_id"]
        item.extra.update(
            {
                "poster": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                "duration": durations.get(video_id, 0),
            }
        )
    return clean_items(items, max_items)
