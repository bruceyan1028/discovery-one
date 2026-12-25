"""Build X reader cards from existing social records, without another network request."""
from __future__ import annotations

from typing import Any

from .article_media import safe_url


def _assets(media: dict) -> dict[str, dict]:
    assets = {}
    for kind in ("images", "videos"):
        for item in media.get(kind) or []:
            if not isinstance(item, dict):
                continue
            key = str(item.get("id") or f"{kind}-{len(assets)}")
            url = safe_url(item.get("url"))
            alt = str(item.get("alt") or "帖子配图")
            video = safe_url(item.get("playbackUrl")) if kind == "videos" else ""
            if video:
                seconds = item.get("durationSec")
                assets[key] = {
                    "kind": "video", "url": video, "poster": safe_url(item.get("thumbnailUrl")) or url,
                    "duration": seconds if isinstance(seconds, (int, float)) else 0, "alt": "帖子视频",
                }
            elif url:
                assets[key] = {"kind": "image", "url": url, "alt": alt}
    return assets


def thread_content(source: str, text: str, metrics: Any, media: dict) -> dict:
    metrics = metrics if isinstance(metrics, dict) else {}
    handle = str(metrics.get("account") or source.removeprefix("X · ")).lstrip("@")
    assets = _assets(media)
    quoted = metrics.get("quoted")
    parts = [s for s in metrics.get("thread_segments") or [] if isinstance(s, dict)]
    tweets = []
    for part in parts or [{"text": text, "media_keys": list(assets), "stats": metrics}]:
        stats = part.get("stats") or {}
        tweet = {
            "text": str(part.get("text") or ""),
            "media": [assets[k] for k in part.get("media_keys") or [] if isinstance(k, str) and k in assets],
            "stats": {k: str(stats.get("impressions" if k == "views" else k, ""))
                      for k in ("replies", "reposts", "likes", "views")},
        }
        # Historical thread records don't say which post cited the original.
        if isinstance(quoted, dict) and quoted.get("text") and (
            not parts or (quoted.get("post_id") and part.get("quoted_post_id") == quoted["post_id"])
        ):
            account = str(quoted.get("account") or "").lstrip("@")
            tweet["quote"] = {
                "name": str(quoted.get("account_name") or account or "引用原帖"),
                "handle": f"@{account}" if account else "",
                "ago": str(quoted.get("created_at") or "")[:10],
                "text": str(quoted["text"]),
            }
        if tweet["text"] or tweet["media"] or "quote" in tweet:
            tweets.append(tweet)
    return {
        "name": str(metrics.get("account_name") or handle or source),
        "handle": f"@{handle}",
        "verified": metrics.get("account_verified") is True,
        "tweets": tweets or [{"text": text, "stats": dict.fromkeys(("replies", "reposts", "likes", "views"), "")}],
    }
