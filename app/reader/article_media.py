"""Normalize untrusted article links. Reader payloads never contain iframe HTML."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

from ..fetch import BLOCKED_HOSTNAMES, _is_public_ip

_YOUTUBE = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
    "youtube-nocookie.com", "www.youtube-nocookie.com",
}
_BILIBILI = {"bilibili.com", "www.bilibili.com", "m.bilibili.com", "player.bilibili.com"}
_VIDEO_IDS = {
    "youtube": re.compile(r"[a-zA-Z0-9_-]{11}"),
    "bilibili": re.compile(r"BV[a-zA-Z0-9]{10}|av[0-9]{1,16}"),
}


def safe_url(value: str, base: str = "") -> str:
    """Allow HTTP(S) browser links only. Outbound fetches still require safe_get."""
    if not isinstance(value, str) or not value or re.search(r"[\\\x00-\x1f\x7f]", value):
        return ""
    raw = value.strip()
    if not raw or raw.startswith("///"):
        return ""
    try:
        url = urljoin(base, raw) if base else raw
        parts = urlsplit(url)
        if not parts.hostname or parts.scheme not in {"http", "https"} or parts.username is not None:
            return ""
        if parts.port not in (None, 80, 443) or re.search(r"[\s%]", parts.netloc):
            return ""
        host = parts.hostname.rstrip(".").encode("idna").decode().lower()
    except (ValueError, UnicodeError):
        return ""
    if not host or host in BLOCKED_HOSTNAMES or host.endswith((".local", ".localhost")):
        return ""
    if ":" in host or re.fullmatch(r"(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+))*", host):
        if not _is_public_ip(host):
            return ""
    return parts.geturl()


def valid_video_id(provider: str, video_id: str) -> bool:
    pattern = _VIDEO_IDS.get(provider)
    return bool(pattern and isinstance(video_id, str) and pattern.fullmatch(video_id))


def is_video_file(url: str) -> bool:
    return bool(safe_url(url) and urlsplit(url).path.lower().endswith((".mp4", ".webm")))


def _embed(url: str) -> dict[str, Any] | None:
    """Extract the provider and ID, dropping all other player parameters."""
    parts = urlsplit(url)
    path = parts.path.strip("/")
    query = parse_qs(parts.query)
    if parts.hostname in _YOUTUBE:
        if parts.hostname == "youtu.be":
            video_id = path
        elif path == "watch":
            video_id = query.get("v", [""])[0]
        else:
            match = re.fullmatch(r"(?:embed|shorts|live)/([^/]+)", path)
            video_id = match[1] if match else ""
        if valid_video_id("youtube", video_id):
            return {"t": "video", "provider": "youtube", "videoId": video_id}
    if parts.hostname in _BILIBILI:
        if parts.hostname == "player.bilibili.com" and path == "player.html":
            video_id = query.get("bvid", [""])[0] or "av" + query.get("aid", [""])[0]
        elif path.startswith("video/"):
            video_id = path.removeprefix("video/")
        else:
            return None
        if valid_video_id("bilibili", video_id):
            page = query.get("page", query.get("p", ["1"]))[0]
            return {
                "t": "video",
                "provider": "bilibili",
                "videoId": video_id,
                "page": int(page) if re.fullmatch(r"[1-9][0-9]{0,3}", page) else 1,
            }
    return None


def video_block(url: str, base: str = "") -> dict[str, Any] | None:
    """Produce a raw video block from a media or provider URL."""
    url = safe_url(url, base)
    if not url:
        return None
    if is_video_file(url):
        return {"t": "video", "provider": "file", "src": url}
    return _embed(url)


def video_element(el: Any, base: str) -> dict[str, Any] | None:
    """Resolve one playable source, including lazy embeds and Google Blog media."""
    sources = [el]
    if el.name == "video":
        sources.extend(el.find_all("source"))
    for source in sources:
        for attr in ("data-src", "data-lazy-src", "data-original", "data-video-src", "or-mp4-video-url", "src"):
            block = video_block(source.get(attr), base)
            if block and not (el.name == "iframe" and block["provider"] == "file"):
                poster = safe_url(el.get("data-poster") or el.get("poster"), base)
                if poster:
                    block["poster"] = poster
                return block
    return None
