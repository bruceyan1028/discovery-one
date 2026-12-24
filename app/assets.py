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
        "images.greenfunding.jp",
        "img.ithome.com",
        "lookaside.fbsbx.com",
        "cdn.sanity.io",
        "cdn.shopify.com",
        "ourahealth.imgix.net",
        "res.insta360.com",
        "se-cdn.djiits.com",
        "www.rabbit.tech",
        "recentfunding.com",
        "icon.horse",
        "unavatar.io",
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
# Brand marks shipped with the app: the cluster has no egress to favicon
# providers, so a local file is the only reliable source.
LOCAL_LOGOS = Path(__file__).with_name("board_logos")
LOCAL_MEDIA = Path(__file__).with_name("board_media")
LOGO_SUFFIX_MEDIA = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
}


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


def _campaign_image_type(data: bytes) -> str:
    # GREEN FUNDING's image store serves extensionless assets without Content-Type.
    # Only recognize binary raster formats, never HTML or SVG.
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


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
            campaign = final.netloc == "images.greenfunding.jp" and final.path.startswith("/store/")
            if not media and not campaign:
                raise AssetError("remote resource is not a supported image")
            length = response.headers.get("content-length")
            if length and int(length) > MAX_ASSET_BYTES:
                raise AssetError("remote image is too large")
            payload = response.read(MAX_ASSET_BYTES + 1)
            if campaign:
                media = _campaign_image_type(payload)
                if not media:
                    raise AssetError("unrecognized campaign image")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise AssetError(f"asset download failed: {exc}") from exc
    if not payload:
        raise AssetError("remote image is empty")
    if len(payload) > MAX_ASSET_BYTES:
        raise AssetError("remote image is too large")
    return payload, media


def _read_cached(path: Path) -> tuple[bytes, str] | None:
    if path.is_file() and path.with_suffix(".type").is_file():
        media = _media_type(path.with_suffix(".type").read_text(encoding="ascii").strip())
        if media:
            return path.read_bytes(), media
    return None


def _cached(path: Path, fetcher) -> tuple[bytes, str]:
    cached = _read_cached(path)
    if cached:
        return cached
    payload, media = fetcher()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    path.with_suffix(".type").write_text(media, encoding="ascii")
    return payload, media


def _local_logo(domain: str) -> tuple[bytes, str] | None:
    if not LOCAL_LOGOS.is_dir():
        return None
    for suffix, media in LOGO_SUFFIX_MEDIA.items():
        path = LOCAL_LOGOS / f"{domain}{suffix}"
        if path.is_file():
            return path.read_bytes(), media
    return None


def _local_media(digest: str) -> tuple[bytes, str] | None:
    path = LOCAL_MEDIA / f"{digest}.img"
    type_path = LOCAL_MEDIA / f"{digest}.type"
    if not path.is_file() or not type_path.is_file():
        return None
    media = _media_type(type_path.read_text(encoding="ascii").strip())
    return (path.read_bytes(), media) if media else None


def get_logo(domain: str, settings: Settings) -> tuple[bytes, str]:
    domain = normalize_domain(domain)
    local = _local_logo(domain)
    if local:
        return local
    digest = hashlib.sha256(domain.encode("utf-8")).hexdigest()
    cache = settings.data_dir / "assets" / "logos" / f"{digest}.img"
    cached = _read_cached(cache)
    if cached:
        return cached
    providers = (
        f"https://www.google.com/s2/favicons?sz=128&domain={urllib.parse.quote(domain)}",
        f"https://icon.horse/icon/{urllib.parse.quote(domain)}",
        f"https://unavatar.io/{urllib.parse.quote(domain)}",
    )
    error: AssetError | None = None
    for url in providers:
        try:
            return _cached(cache, lambda url=url: _download(url))
        except AssetError as exc:
            error = exc
    raise error or AssetError("logo unavailable")


def get_image(url: str, settings: Settings) -> tuple[bytes, str]:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    local = _local_media(digest)
    if local:
        return local
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_IMAGE_HOSTS:
        raise AssetError("image host is not allowed")
    cache = settings.data_dir / "assets" / "images" / f"{digest}.img"
    return _cached(cache, lambda: _download(url))
