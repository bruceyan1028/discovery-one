"""Bounded local mirror of new product photos for the workbench and static export."""

from __future__ import annotations

import hashlib
import logging
import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import assets
from .hardware_sources import Row, _image

log = logging.getLogger(__name__)
MAX_DISK = 96 * 1024 * 1024
MAX_DOWNLOADS = 24
PHOTO = re.compile(r"[0-9a-f]{64}\.(?:jpg|webp|png|gif|avif)")


def _images(market: Row) -> Iterator[str]:
    # Fill missing list thumbnails before taking care of additional gallery images.
    rows = [item for block in market.values() for item in block.get("items", [])]
    for field in ("image", "gallery"):
        for row in rows:
            urls = row.get(field) if field == "gallery" else [row.get(field)]
            for url in urls or []:
                if url and _image(url) == url:
                    yield url


class HardwareMedia:
    def __init__(self, folder: Path):
        self.folder = folder
        self.files: dict[str, tuple[Path, str]] = {}
        self.urls: dict[str, str] = {}

    def warm(self, market: Row, *, online: bool = True) -> None:
        """Serve only URLs discovered in a valid feed, never a path supplied by a browser."""
        wanted = {hashlib.sha256(url.encode()).hexdigest(): url for url in _images(market)}
        available: dict[str, tuple[Path, str]] = {}
        urls: dict[str, str] = {}
        size = 0
        for path in self.folder.glob("*"):
            if not PHOTO.fullmatch(path.name) or path.is_symlink() or not path.is_file():
                continue
            stat = path.stat()
            if online and path.stem not in wanted and stat.st_mtime < time.time() - 86400:
                path.unlink(missing_ok=True)
                continue
            available[path.name] = (path, assets.LOGO_SUFFIX_MEDIA[path.suffix])
            size += stat.st_size
            if path.stem in wanted:
                urls[wanted[path.stem]] = path.name
        budget = MAX_DOWNLOADS if online else 0
        for digest, url in wanted.items():
            if budget <= 0 or size >= MAX_DISK:
                break
            if url in urls or (assets.LOCAL_MEDIA / (digest + ".type")).is_file():
                continue
            budget -= 1
            try:
                data, media = assets._download(url, timeout=5)
                name = digest + assets.MEDIA_SUFFIX[media]
                if not PHOTO.fullmatch(name) or size + len(data) > MAX_DISK:
                    continue
                self.folder.mkdir(parents=True, exist_ok=True)
                path = self.folder / name
                with NamedTemporaryFile(dir=self.folder, delete=False) as f:
                    temp = Path(f.name)
                    f.write(data)
                try:
                    temp.replace(path)
                finally:
                    temp.unlink(missing_ok=True)
                size += len(data)
                available[name] = (path, media)
                urls[url] = name
            except (OSError, assets.AssetError, ValueError):
                log.info("Hardware image temporarily unavailable: %s", digest[:12])
        self.files = available
        self.urls = urls

    def localize(self, board: Row, local: Callable[[str], str]) -> None:
        urls = self.urls

        def resolve(src: str) -> str:
            return local(urls[src]) if src in urls else src

        for row in board.get("products", []):
            if row.get("marketEvent"):
                if row.get("imageSrc"):
                    row["imageSrc"] = resolve(row["imageSrc"])
                if row.get("gallery"):
                    row["gallery"] = [resolve(url) for url in row["gallery"]]
