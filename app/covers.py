"""Choose a story's cover image: a real one from the page or payload when possible.

The collector and the extractor already meet real images (RSS media, tweet photos, article
`og:image`, in-body figures). This module keeps the selection rules in one place so the reader
payload and the workbench snapshot agree on which image represents a story, and so a site's
logo, avatar or placeholder never becomes a card cover.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

# logos and furniture: never a story's cover
_SKIP = re.compile(
    r"(?:logo|favicon|sprite|avatar|placeholder|spacer|pixel|gravatar|loading|spinner|"
    r"/icon[./]|default[-_]?(?:image|thumb)|blank\.(?:gif|png|jpe?g))",
    re.IGNORECASE,
)


def image_url(value: Any) -> str | None:
    """Normalise an http(s) image URL, or None when it is missing or looks like chrome."""
    if not isinstance(value, str):
        return None
    url = value.strip()
    if url.startswith("//"):
        url = f"https:{url}"
    if not url.lower().startswith(("http://", "https://")):
        return None
    if _SKIP.search(url):
        return None
    return url[:1500]


def block_image(blocks: Any) -> str | None:
    """The first content image in an extractor body or a reader view's block list."""
    if not isinstance(blocks, list):
        return None
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("t") == "img":
            url = image_url(block.get("src"))
        elif block.get("kind") == "image":
            url = image_url(block.get("url"))
        else:
            url = None
        if url:
            return url
    return None


def view_cover(view: Any) -> str | None:
    """The cover carried by a reader payload, by kind, falling back to its first image block."""
    if not isinstance(view, dict):
        return None
    direct = image_url(view.get("cover")) or image_url(view.get("image"))
    if direct:
        return direct
    kind = view.get("kind")
    if kind == "thread":
        for tweet in view.get("tweets") or []:
            if not isinstance(tweet, dict):
                continue
            for media in tweet.get("media") or []:
                if not isinstance(media, dict):
                    continue
                if media.get("kind") == "image":
                    url = image_url(media.get("url"))
                elif media.get("kind") == "video":
                    url = image_url(media.get("poster"))
                else:
                    url = None
                if url:
                    return url
    if kind == "note":
        for item in view.get("images") or []:
            url = image_url(item.get("src") if isinstance(item, dict) else item)
            if url:
                return url
    if kind == "video":
        poster = image_url(view.get("poster"))
        if poster:
            return poster
    return block_image(view.get("body") or view.get("blocks"))


def youtube_cover(url: str) -> str | None:
    """YouTube's own still for the video, derived from the watch URL (no page fetch)."""
    match = re.search(
        r"(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|embed/)|youtu\.be/)([A-Za-z0-9_-]{6,})",
        url or "",
    )
    if not match:
        return None
    return f"https://i.ytimg.com/vi/{match.group(1)}/hqdefault.jpg"


def meta_cover(html: str, base: str) -> str | None:
    """`og:image` / `twitter:image` / `image_src` from a page, resolved against its URL."""
    try:
        from bs4 import BeautifulSoup
    except Exception:  # pragma: no cover - bs4 is a hard dependency of extraction
        return None
    soup = BeautifulSoup(html, "html.parser")
    selectors = (
        'meta[property="og:image"]',
        'meta[property="og:image:url"]',
        'meta[name="og:image"]',
        'meta[name="twitter:image"]',
        'meta[property="twitter:image"]',
        'link[rel="image_src"]',
    )
    for selector in selectors:
        for element in soup.select(selector):
            raw = element.get("content") or element.get("href") or ""
            url = image_url(urljoin(base, str(raw).strip()))
            if url:
                return url
    return None


def _srcset(value: str) -> str:
    best, best_width = "", -1
    for part in (value or "").split(","):
        bits = part.strip().split()
        if not bits:
            continue
        width = 0
        if len(bits) > 1 and bits[1].endswith("w"):
            try:
                width = int(bits[1][:-1])
            except ValueError:
                width = 0
        if width >= best_width:
            best, best_width = bits[0], width
    return best


def html_image(html: str, base: str) -> str | None:
    """The first plausible content image in a page, for bodies whose main root drops figures.

    arXiv's LaTeXML puts figures outside the prose root, so the block extractor never sees them;
    the first figure is still the story's best cover.
    """
    try:
        from bs4 import BeautifulSoup
    except Exception:  # pragma: no cover
        return None
    soup = BeautifulSoup(html, "html.parser")
    for element in soup.find_all("img"):
        src = (
            element.get("src")
            or element.get("data-src")
            or element.get("data-original")
            or _srcset(str(element.get("srcset") or element.get("data-srcset") or ""))
        )
        url = image_url(urljoin(base, str(src or "").strip()))
        if not url:
            continue
        width = str(element.get("width") or "").strip().rstrip("px")
        height = str(element.get("height") or "").strip().rstrip("px")
        if width.isdigit() and int(width) < 160:
            continue
        if height.isdigit() and int(height) < 100:
            continue
        return url
    return None
