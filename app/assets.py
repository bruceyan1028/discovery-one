"""Same-origin, bounded cache for the board's logo and product imagery."""

from __future__ import annotations

import hashlib
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .config import Settings

MAX_ASSET_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_HOSTS = frozenset(
    {
        "www.google.com",
        "t0.gstatic.com",
        "t1.gstatic.com",
        "t2.gstatic.com",
        "t3.gstatic.com",
        "github.com",
        "avatars.githubusercontent.com",
        "huggingface.co",
        "cdn-avatars.huggingface.co",
        "ph-files.imgix.net",
        "lookaside.fbsbx.com",
        "cdn.sanity.io",
        "cdn.shopify.com",
        "ourahealth.imgix.net",
        "res.insta360.com",
        "se-cdn.djiits.com",
        "www.rabbit.tech",
    }
)
MEDIA_SUFFIX = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/avif": ".avif",
    "image/gif": ".gif",
    "image/svg+xml": ".svg",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
}
DOMAIN_RE = re.compile(
    r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)


class AssetError(RuntimeError):
    """An asset is invalid or could not be fetched."""


def normalize_domain(value: str) -> str:
    domain = value.strip().lower().rstrip(".")
    if not DOMAIN_RE.fullmatch(domain) or ".." in domain:
        raise AssetError("invalid logo domain")
    return domain


def _media_type(value: str | None) -> str:
    media = (value or "").split(";", 1)[0].strip().lower()
    return media if media in MEDIA_SUFFIX else ""


def _download(url: str, *, timeout: int = 8) -> tuple[bytes, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise AssetError("asset URL must use HTTPS")
    if parsed.hostname not in ALLOWED_IMAGE_HOSTS:
        raise AssetError("asset host is not allowed")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "DiscoveryOneAsset/0.1",
            "Accept": "image/avif,image/webp,image/png,image/svg+xml,image/*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final = urllib.parse.urlparse(response.geturl())
            if final.scheme != "https" or final.hostname not in ALLOWED_IMAGE_HOSTS:
                raise AssetError("asset redirected to an unapproved host")
            media = _media_type(response.headers.get("content-type"))
            if not media:
                raise AssetError("remote resource is not a supported image")
            length = response.headers.get("content-length")
            if length and int(length) > MAX_ASSET_BYTES:
                raise AssetError("remote image is too large")
            payload = response.read(MAX_ASSET_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise AssetError(f"asset download failed: {exc}") from exc
    if not payload:
        raise AssetError("remote image is empty")
    if len(payload) > MAX_ASSET_BYTES:
        raise AssetError("remote image is too large")
    return payload, media


def _cached(path: Path, fetcher) -> tuple[bytes, str]:
    if path.is_file():
        media = _media_type(path.with_suffix(".type").read_text().strip()) if path.with_suffix(".type").is_file() else ""
        if media:
            return path.read_bytes(), media
    payload, media = fetcher()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    path.with_suffix(".type").write_text(media, encoding="ascii")
    return payload, media


def get_logo(domain: str, settings: Settings) -> tuple[bytes, str]:
    domain = normalize_domain(domain)
    digest = hashlib.sha256(domain.encode("utf-8")).hexdigest()
    cache = settings.data_dir / "assets" / "logos" / f"{digest}.img"
    url = f"https://www.google.com/s2/favicons?sz=128&domain={urllib.parse.quote(domain)}"
    return _cached(cache, lambda: _download(url))


def get_image(url: str, settings: Settings) -> tuple[bytes, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_IMAGE_HOSTS:
        raise AssetError("image host is not allowed")
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    cache = settings.data_dir / "assets" / "images" / f"{digest}.img"
    return _cached(cache, lambda: _download(url))
