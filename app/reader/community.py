"""Project stored Firebase submissions and UDA notes into the two native readers."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from .article_media import safe_url

_HN_FOOTER = re.compile(
    r"(?:\n\n)?Hacker News discussion:\s*"
    r"(https://news\.ycombinator\.com/item\?id=\d+)\.\s*"
    r"Points:\s*(\d+)\.\s*Comments:\s*(\d+)\.\s*"
    r"Author:\s*([^\n]*?)\.\s*\Z",
)


def _count(value: Any) -> str:
    text = str(value).strip()
    return text if re.fullmatch(r"[0-9]{1,20}", text) else ""


def _hn_body(text: str, *, legacy: bool) -> list[str]:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not legacy or len(paragraphs) != 1 or len(text) <= 540:
        return paragraphs
    # The old collector flattened HTML paragraph breaks into spaces. Keep
    # sentences intact and leave a long URL or a single sentence alone.
    groups = []
    start = 0
    for boundary in re.finditer(r'(?<=[.!?])\s+(?=[A-Z0-9"“])', text):
        if boundary.start() - start < 200 or len(text) - boundary.end() < 100:
            continue
        if re.search(r"\b(?:Mr|Ms|Dr|Mrs|Prof|[A-Z])\.$", text[start:boundary.start()]):
            continue
        groups.append(text[start:boundary.start()].strip())
        start = boundary.end()
    groups.append(text[start:].strip())
    return groups


def hacker_news(item: dict, text: str, media: dict) -> dict:
    footer = _HN_FOOTER.search(text)
    discussion = footer[1] if footer else ""
    if footer:
        text = text[:footer.start()].strip()
    page = safe_url(item["url"])
    if not discussion and page.startswith("https://news.ycombinator.com/item?id="):
        discussion = page
    hn = media.get("hn") if isinstance(media.get("hn"), dict) else {}
    if not re.fullmatch(r"https://news\.ycombinator\.com/item\?id=[0-9]+", discussion):
        discussion = ""
    if story_id := _count(hn.get("hn_id")):
        discussion = f"https://news.ycombinator.com/item?id={story_id}"
    points = _count(hn.get("score")) or (footer[2] if footer else "")
    comments = _count(hn.get("comments")) or (footer[3] if footer else "")
    picks = hn.get("picks")
    return {
        "ask": item["title"],
        "titleZh": item["cn"] if item["cn"] != item["title"] else "",
        "by": str(hn.get("by") or hn.get("author") or (footer[4] if footer else "")),
        "points": f"{points} 分" if points else "",
        "comments": f"{comments} 条评论" if comments else "",
        "link": page if page != discussion else "",
        "discussionUrl": discussion,
        "body": _hn_body(text, legacy="submission" not in hn),
        "picks": [
            {key: str(p.get(key) or "") for key in ("who", "ago", "text")}
            for p in picks[:3] if isinstance(p, dict) and p.get("text") and p.get("who")
        ] if isinstance(picks, list) else [],
    }


def note_asset(value: Any) -> str:
    """Keep public media only. Signed batch addresses stay server-side."""
    if isinstance(value, dict):
        value = value.get("url") or value.get("urlDefault") or value.get("url_default")
    url = safe_url(value)
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host.endswith(".myhuaweicloud.com") or re.search(
        r"(?:^|&)(?:[\w-]*signature|token|access_token|api_key|x-amz-credential|x-goog-credential)=",
        parts.query, re.I,
    ):
        return ""
    if host.endswith(".xhscdn.com") and parts.scheme == "http":
        return parts._replace(scheme="https").geturl()
    return url


def _video(media: dict, poster: str, note_type: str) -> dict | None:
    videos = media.get("videos")
    entries = videos if isinstance(videos, list) else []
    for entry in entries:
        video = entry if isinstance(entry, dict) else {"url": entry}
        poster = note_asset(video.get("thumbnailUrl") or video.get("coverUrl")) or poster
        for key in ("playbackUrl", "url"):
            url = note_asset(video.get(key))
            host = urlsplit(url).hostname or ""
            # UDA sometimes supplies the note itself as the only video URL.
            if (not url or host in {"xiaohongshu.com", "xhslink.com"}
                    or host.endswith((".xiaohongshu.com", ".xhslink.com"))):
                continue
            duration = int(_count(video.get("durationSec") or video.get("duration_seconds")) or 0)
            return {"src": url, "poster": poster, "duration": round(duration / 1000) if duration > 86400 else duration}
    if entries or note_type in ("video", "视频"):
        return {"poster": poster, "duration": 0}
    return None


def xiaohongshu(item: dict, text: str, metrics: Any, media: dict) -> dict:
    metrics = metrics if isinstance(metrics, dict) else {}
    images = media.get("images")
    urls = []
    for image in images if isinstance(images, list) else []:
        url = note_asset(image)
        if url and url not in urls:
            urls.append(url)
    cover = note_asset(item.get("cover"))
    if not urls and cover:
        urls.append(cover)
    video = _video(media, cover or next(iter(urls), ""), metrics.get("note_type"))
    title = item["title"]
    caption = text.strip()
    if caption.split("\n", 1)[0].strip() == title:
        caption = caption.partition("\n")[2].strip()
    tags = metrics.get("tags")
    raw_tags = [t.strip() for t in tags if isinstance(t, str) and t.strip()] if isinstance(tags, list) else []
    if line := re.search(r"(?:^|\n)话题：([^\n]+)$", caption):
        raw_tags.extend(re.split("[、，,]", line.group(1)))
        caption = caption[:line.start()].rstrip()
    return {
        "author": str(metrics.get("author") or item["source"].removeprefix("小红书 · ")),
        "avatarSrc": note_asset(metrics.get("author_avatar")),
        "titleZh": item["cn"] or title,
        "images": urls,
        **({"video": video} if video else {}),
        "caption": caption,
        "tags": list(dict.fromkeys(t.strip("# ") for t in raw_tags if t.strip("# "))),
        "likes": _count(metrics.get("likes")),
        "saves": _count(metrics.get("collects")),
        "comments": _count(metrics.get("comments")),
        "shares": _count(metrics.get("shares")),
    }
