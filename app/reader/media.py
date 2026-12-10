"""Bake 小红书 note images into the site so a static mirror can serve them.

XHS CDN links are signed and expire, and hotlinking is fragile, so the
snapshot build downloads each note's images once, downscales them to WebP,
writes them under ``site/app/media/xhs/<signal_id>/`` and rewrites the view to
local paths. Files that are already cached are reused; media for notes no
longer on the board is removed so the Pages artifact stays small.

The download happens on ``build_snapshot`` rather than when a view is built:
that covers views cached before this pass existed, needs no schema revision,
and runs on the same machine that writes the snapshot (the dev host and the
Pages runner both reach the CDN).
"""

from __future__ import annotations

import io
import logging
import shutil
from pathlib import Path
from typing import Any

from ..config import Settings
from ..fetch import FetchError, safe_get

log = logging.getLogger("reader.media")

MAX_PER_NOTE = 12
MAX_BYTES = 12 * 1024 * 1024
MAX_WIDTH = 1080
QUALITY = 80
# keep the baked site under the GitHub Pages 1 GB published limit
MEDIA_BUDGET = 300 * 1024 * 1024

_REMOTE = ("http://", "https://")


def _remote(value: Any) -> bool:
    return str(value or "").startswith(_REMOTE)


def _download(url: str, settings: Settings) -> bytes | None:
    try:
        result = safe_get(
            url,
            settings=settings,
            timeout=25,
            max_bytes=MAX_BYTES,
            accept="image/*",
        )
    except (FetchError, ValueError) as exc:
        log.info("xhs media skip %s: %s", url[:90], exc)
        return None
    return result.body or None


def _write_webp(data: bytes, dest: Path) -> int:
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as image:
            image = ImageOps.exif_transpose(image)
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGB")
            if image.width > MAX_WIDTH:
                height = round(image.height * MAX_WIDTH / image.width)
                image = image.resize((MAX_WIDTH, height), Image.LANCZOS)
            dest.parent.mkdir(parents=True, exist_ok=True)
            image.save(dest, "WEBP", quality=QUALITY, method=4)
            return dest.stat().st_size
    except Exception as exc:  # a broken image must not fail the snapshot
        log.info("xhs media convert failed for %s: %s", dest, exc)
        dest.unlink(missing_ok=True)
        return 0


def _dir_size(root: Path) -> int:
    total = 0
    for path in root.rglob("*"):
        try:
            if path.is_file():
                total += path.stat().st_size
        except OSError:
            continue
    return total


def _clean_stale(root: Path, keep: set[str]) -> None:
    if not root.is_dir():
        return
    for entry in root.iterdir():
        try:
            if entry.is_dir():
                if entry.name not in keep:
                    shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
        except OSError as exc:  # a read-only site dir must not fail the build
            log.info("xhs media cleanup skipped for %s: %s", entry, exc)
            return


def _cache_images(
    urls: list[Any],
    folder: Path,
    prefix: str,
    settings: Settings,
    budget: list[int],
) -> list[str]:
    """Local paths for the note's images, keeping remote URLs for anything unfetchable."""
    out: list[str] = []
    for index, url in enumerate(urls[:MAX_PER_NOTE]):
        value = str(url or "")
        if not _remote(value):
            out.append(value)
            continue
        dest = folder / f"{prefix}{index + 1}.webp"
        cached = dest.is_file() and dest.stat().st_size > 0
        if cached:
            size = dest.stat().st_size
        else:
            data = _download(value, settings)
            size = _write_webp(data, dest) if data else 0
        if not size:
            out.append(value)
            continue
        if not cached:
            if size > budget[0]:
                dest.unlink(missing_ok=True)
                out.append(value)
                continue
            budget[0] -= size
        out.append(dest.relative_to(settings.site_dir / "app").as_posix())
    return out


def cache_note_media(articles: list[dict[str, Any]], settings: Settings) -> dict[str, int]:
    """Rewrite note image URLs to baked local files in place."""
    app_dir = settings.site_dir / "app"
    if not app_dir.is_dir():
        return {"notes": 0, "bytes": 0}

    root = app_dir / "media" / "xhs"
    referenced = {
        str(article.get("id"))
        for article in articles
        if isinstance(article.get("view"), dict)
        and article["view"].get("kind") == "note"
        and article.get("id")
    }
    _clean_stale(root, referenced)
    budget = [max(0, MEDIA_BUDGET - _dir_size(root))]

    notes = 0
    for article in articles:
        view = article.get("view")
        if not isinstance(view, dict) or view.get("kind") != "note":
            continue
        signal_id = str(article.get("id") or "")
        if not signal_id:
            continue
        folder = root / signal_id
        images = view.get("images")
        if isinstance(images, list) and images:
            view["images"] = _cache_images(images, folder, "", settings, budget)
            notes += 1
        video = view.get("video")
        if isinstance(video, dict) and _remote(video.get("poster")):
            poster = _cache_images([video["poster"]], folder, "poster-", settings, budget)
            if poster and poster[0] != video["poster"]:
                video["poster"] = poster[0]

    total = _dir_size(root)
    if notes:
        log.info("baked media for %s notes (%s bytes on disk)", notes, total)
    return {"notes": notes, "bytes": total}
