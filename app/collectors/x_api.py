"""X (Twitter) collector using the official X API v2.

The collector resolves the account, then reads its recent posts. It stores the
post text (title = first line, summary = post text) and the outbound link only;
self-replies already in the same batch can be grouped without another request.

`X_BEARER_TOKEN` is required. If the deployment cannot reach api.x.com, point
`X_API_BASE` at an official-API-compatible gateway/proxy; do not scrape the
HTML timeline.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlencode, urlsplit

from ..config import Settings
from ..util import truncate
from . import CollectorError, RawItem, clean_items
from .platform_http import get_json


def _handle(source: dict[str, Any]) -> str:
    config = source.get("config") or {}
    handle = str(config.get("handle") or "").strip().lstrip("@")
    if not handle:
        parts = urlsplit(str(source.get("url") or ""))
        segments = [part for part in parts.path.split("/") if part]
        handle = segments[0].lstrip("@") if segments else ""
    if not handle or not handle.replace("_", "").isalnum():
        raise CollectorError("x_api_source: cannot determine X handle from source url/config")
    return handle


def collect_x_api(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    if not settings.x_bearer_token:
        raise CollectorError("x_api_auth: set X_BEARER_TOKEN to use official X API v2")
    handle = _handle(source)
    config = source.get("config") or {}
    max_items = max(1, min(int(config.get("max_items", 20) or 20), 100))
    headers = {
        "Authorization": f"Bearer {settings.x_bearer_token}",
        "User-Agent": settings.fetch_user_agent,
        "Accept": "application/json",
    }
    base = settings.x_api_base.rstrip("/")

    user = get_json(
        f"{base}/users/by/username/{quote(handle)}?user.fields=id,username,name",
        headers=headers,
        timeout=settings.x_timeout,
    )
    user_id = str((user.get("data") or {}).get("id") or "")
    if not user_id:
        raise CollectorError(f"x_api_user: account @{handle} was not found")

    params: dict[str, Any] = {
        "max_results": max(5, max_items),
        "tweet.fields": "created_at,lang,public_metrics,attachments,referenced_tweets",
        "expansions": "attachments.media_keys",
        "media.fields": "type,url,preview_image_url,variants,duration_ms,alt_text",
    }
    if not config.get("include_replies"):
        params["exclude"] = "retweets,replies"
    tweets = get_json(
        f"{base}/users/{user_id}/tweets?{urlencode(params)}",
        headers=headers,
        timeout=settings.x_timeout,
    )
    rows = tweets.get("data") or []
    if not isinstance(rows, list):
        rows = []
    media_by_key = {
        str(item.get("media_key")): item
        for item in ((tweets.get("includes") or {}).get("media") or [])
        if item.get("media_key")
    }

    items: list[RawItem] = []
    parents = {}
    for tweet in rows:
        text = str(tweet.get("text") or "").strip()
        tweet_id = str(tweet.get("id") or "")
        if not text or not tweet_id:
            continue
        title = truncate(text.splitlines()[0], 200)
        media_items: list[dict[str, Any]] = []
        for key in (tweet.get("attachments") or {}).get("media_keys") or []:
            media = media_by_key.get(str(key)) or {}
            kind = str(media.get("type") or "")
            if kind == "photo" and media.get("url"):
                media_items.append(
                    {"kind": "image", "url": str(media["url"]), "alt": truncate(str(media.get("alt_text") or ""), 200)}
                )
            elif kind in ("video", "animated_gif"):
                variants = [v for v in media.get("variants") or [] if str(v.get("content_type") or "") == "video/mp4" and v.get("url")]
                best = max(variants, key=lambda v: int(v.get("bit_rate") or 0), default=None)
                url = str((best or {}).get("url") or media.get("preview_image_url") or "")
                if url:
                    media_items.append(
                        {
                            "kind": "video",
                            "url": url,
                            "poster": str(media.get("preview_image_url") or ""),
                            "duration": round(int(media.get("duration_ms") or 0) / 1000, 1),
                            "alt": truncate(str(media.get("alt_text") or ""), 200),
                        }
                    )
        metrics = tweet.get("public_metrics") or {}
        stats = {key: str(metrics.get(field, "")) for key, field in (
            ("replies", "reply_count"), ("reposts", "retweet_count"),
            ("likes", "like_count"), ("views", "impression_count"),
        )}
        for ref in tweet.get("referenced_tweets") or []:
            if ref.get("type") == "replied_to":
                parents[tweet_id] = str(ref.get("id") or "")
        part = {"text": truncate(text, 1600), "media": media_items, "stats": stats}
        items.append(
            RawItem(
                title=title,
                url=f"https://x.com/{handle}/status/{tweet_id}",
                summary=truncate(text, 600),
                published=tweet.get("created_at"),
                content_type="social",
                guid=tweet_id,
                extra={"media": media_items, "posts": [part]},
            )
        )
    # X timelines are newest first. Only fold replies whose parent was
    # returned on this same account timeline, keeping orphaned posts readable.
    by_id = {item.guid: item for item in items}
    folded = set()
    for item in reversed(items):
        root, seen = item.guid, set()
        while parents.get(root) in by_id and root not in seen:
            seen.add(root)
            root = parents[root]
        if root != item.guid and root not in seen:
            by_id[root].extra["posts"].extend(item.extra["posts"])
            folded.add(item.guid)
    return clean_items([item for item in items if item.guid not in folded], max_items)
