"""YouTube collector using the official YouTube Data API v3.

Uses the channel's uploads playlist (1 quota unit per page) rather than search
(100 units). It stores video title, description and watch link only; no video
or audio is downloaded and no transcript is fetched.

`YOUTUBE_API_KEY` is required. Transcript extraction, when desired, remains a
separate yt-dlp/ASR step outside this collector.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode, urlsplit

from ..config import Settings
from ..util import truncate
from . import CollectorError, RawItem, clean_items
from .platform_http import get_json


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
            )
        )
    return clean_items(items, max_items)
