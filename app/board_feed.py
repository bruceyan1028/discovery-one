"""Read-only, public workbench projection of the four collector snapshots."""

from __future__ import annotations

import hashlib
import logging
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import assets
from .board_profiles import product_detail
from .boards import (
    BOARD_KINDS,
    MAX_UPSTREAM_BYTES,
    BoardError,
    _product_marks,
    _read_snapshot,
    _read_upstream,
    decorate_board,
    merge_board_snapshot,
)
from .config import Settings
from .hardware import CN, HardwareMarket, market_board
from .json_codec import from_json, to_json

log = logging.getLogger(__name__)
CACHE_SECONDS = 30
REFRESH_CHECK_SECONDS = 60
PUBLIC_KEYS = {
    "dashboard": ("leaderboard", "hfTrending"),
    "industry": ("benchmarks", "github", "hfNew", "funding"),
    "software": ("products", "sourceWeek", "primarySource", "methodology"),
    "hardware": ("products", "sourceWeek", "primarySource", "methodology", "coverage"),
}
# The collector may return a timestamp or an error in place of a group of rows.
# Only advance groups that actually contain displayable records.
ROW_PATHS = {
    "leaderboard": ("models", "name"),
    "hfTrending": ("sections", "items", "name"),
    "benchmarks": ("rows", "name"),
    "github": ("periods", "rows", "name"),
    "hfNew": ("periods", "periods", "items", "name"),
    "funding": ("items", "company"),
    "products": ("name",),
}
# Only fields consumed by the workbench. Never publish full collector records,
# raw provider errors, debug data, or the unused multi-megabyte market history.
FIELDS = frozenset(
    """
    updatedAt generatedAt sourceUrl key label name note models buckets sections periods items rows
    id url intelligence coding speed price latency metricDates params creator avatarSrc logoSrc imageSrc
    repo owner likes downloads trending task createdAt emoji metric modelId value paramsB
    description descriptionCn language stars forks periodStars company date round amountUsd
    amountDisplay investors sector industry category summary tags status priceLabel availability
    verifiedAt sources typeLabel week ranking ordering count
""".split()
)


def _object(value: Any) -> dict[str, Any]:
    if isinstance(value, (bytes, str)) and len(value) <= MAX_UPSTREAM_BYTES * 2:
        value = from_json(value)
    return value if isinstance(value, dict) else {}


def _has_rows(value: Any, path: tuple[str, ...]) -> bool:
    if isinstance(value, list):
        return bool(value) and all(_has_rows(row, path) for row in value)
    if not isinstance(value, dict) or value.get("error"):
        return False
    field = value.get(path[0])
    if len(path) == 1:
        return isinstance(field, str) and bool(field.strip())
    return isinstance(field, list) and _has_rows(field, path[1:])


def _valid_periods(group: dict[str, Any], path: tuple[str, ...]) -> dict[str, Any]:
    """Merge independently fetched periods by key, keeping failed periods at their own date."""
    field = path[0]
    if field not in ("sections", "periods") or not isinstance(group.get(field), list):
        return group
    periods = []
    for item in group[field]:
        if not isinstance(item, dict) or not item.get("key"):
            continue
        item = {"updatedAt": group.get("updatedAt", ""), **item}
        item = _valid_periods(item, path[1:])
        if _has_rows(item, path[1:]):
            periods.append(item)
    return {**group, field: periods}


def _usable(kind: str, payload: dict[str, Any] | None) -> dict[str, Any] | None:
    if not payload or payload.get("error"):
        return None
    data = _sections(kind, payload)
    for key in PUBLIC_KEYS[kind]:
        if key not in ROW_PATHS:
            continue
        value = data.get(key)
        if isinstance(value, dict) and key in ("github", "hfNew", "hfTrending"):
            value = data[key] = _valid_periods(value, ROW_PATHS[key])
        if key == "benchmarks" and isinstance(value, list):
            value = data[key] = [group for group in value if _has_rows(group, ROW_PATHS[key])]
        if (isinstance(value, list) != (key in ("benchmarks", "products"))) or not _has_rows(
            value, ROW_PATHS[key]
        ):
            data.pop(key, None)
    return data if any(key in data for key in PUBLIC_KEYS[kind] if key in ROW_PATHS) else None


def _keys(kind: str) -> tuple[str, ...]:
    return (*PUBLIC_KEYS[kind], "generatedAt", "hfAvatars")


def _sections(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {key: payload[key] for key in _keys(kind) if key in payload}


def _read_collection(kind: str) -> dict[str, Any] | None:
    from .livefeed import connect

    conn = connect()
    if not conn:
        return None
    try:
        with conn.cursor() as cur:
            if kind in ("software", "hardware"):
                cur.execute(
                    "SELECT payload FROM ranking_snapshots WHERE ranking_key=%s LIMIT 1", (f"ai-{kind}",)
                )
                return _object((cur.fetchone() or {}).get("payload")) or None
            table = f"看板快照-{kind}"
            # Sorting large JSON rows in MySQL can exhaust its filesort buffer.
            # Select small keys first, then read exactly one public payload.
            cur.execute(
                """SELECT record_id, CAST(JSON_UNQUOTE(JSON_EXTRACT(fields,%s)) AS CHAR(64)) AS stamp, updated_at
                   FROM records WHERE table_key=%s AND scope_type='public' AND owner_user_id=''""",
                ('$."快照时间"', table),
            )
            row = max(cur.fetchall(), key=lambda r: (r["stamp"] or "", str(r["updated_at"])), default=None)
            if not row:
                return None
            cur.execute(
                """SELECT fields FROM records WHERE table_key=%s AND scope_type='public'
                   AND owner_user_id='' AND record_id=%s LIMIT 1""",
                (table, row["record_id"]),
            )
            fields = _object((cur.fetchone() or {}).get("fields"))
            return _object(fields.get("内容")) or None
    except Exception as exc:
        log.warning("Board collection unavailable for %s (%s)", kind, type(exc).__name__)
        return None
    finally:
        conn.close()


@lru_cache(maxsize=1)
def media_files() -> dict[str, tuple[Path, str]]:
    """Map shipped filenames to content only. No user-provided URL or filesystem lookup."""
    files = {}
    for path in assets.LOCAL_LOGOS.iterdir():
        if media := assets.LOGO_SUFFIX_MEDIA.get(path.suffix):
            files[path.name] = (path, media)
    for path in assets.LOCAL_MEDIA.glob("*.type"):
        media = path.read_text(encoding="ascii").strip()
        if media in assets.MEDIA_SUFFIX and path.with_suffix(".img").is_file():
            files[path.stem + assets.MEDIA_SUFFIX[media]] = (path.with_suffix(".img"), media)
    return files


def _public_asset(src: str, local: Callable[[str], str]) -> str:
    parsed = urlsplit(src)
    query = parse_qs(parsed.query)
    if parsed.path == "/api/assets/logo":
        domain = query.get("domain", [""])[0]
        for suffix in assets.LOGO_SUFFIX_MEDIA:
            name = domain + suffix
            if name in media_files():
                return local(name)
        try:
            domain = assets.normalize_domain(domain)
        except assets.AssetError:
            return ""
        return f"https://www.google.com/s2/favicons?sz=128&domain={domain}"
    if parsed.path == "/api/assets/image":
        url = query.get("url", [""])[0]
        digest = hashlib.sha256(url.encode()).hexdigest()
        for suffix in assets.MEDIA_SUFFIX.values():
            if digest + suffix in media_files():
                return local(digest + suffix)
        # New public avatars can be shown before the next release of the pack.
        image = urlsplit(url)
        if image.scheme == "https" and image.hostname in assets.ALLOWED_IMAGE_HOSTS:
            return url
    return ""


def _product_detail(product: dict[str, Any], local: Callable[[str], str]) -> dict[str, Any]:
    """Project only the public parts of a release and its source cards.

    Keep collector diagnostics, accounts, raw reviews and unrelated fields out
    of both /data and the Pages export. Galleries use the same allowlist as marks.
    """
    from .boards import _asset_image

    def strings(row, fields):
        return {name: row[name].strip()[:600] for name in fields
                if isinstance(row.get(name), str) and row[name].strip()}

    def texts(rows):
        return [x.strip()[:180] for x in rows[:8] if isinstance(x, str) and x.strip()] if isinstance(rows, list) else []

    result = strings(product, ("publishedAt", "region", "releaseStatus"))
    if product.get("marketEvent") is True:
        result["marketEvent"] = True
        if type(product.get("heatRank")) is int:
            result["heatRank"] = product["heatRank"]
        if isinstance(product.get("website"), str) and product["website"].startswith("https://"):
            result["website"] = product["website"]
    edition = product_detail(product)
    if edition.get("useCase"):
        result["useCase"] = edition["useCase"]
    launch = product["productHunt"] if isinstance(product.get("productHunt"), dict) else {}
    result.update(strings(launch, ("tagline",)))
    sources, gallery = [], []
    entries = list(product.get("sources") or [])
    # Only an exact release match can supply the manufacturer's guide and images.
    if guide := edition.get("source"):
        if not any(isinstance(row, dict) and row.get("url") == guide["url"] for row in entries):
            entries.insert(0 if launch else len(entries), guide)
    for source in entries:
        if not isinstance(source, dict):
            continue
        public = strings(source, (
            "name", "typeLabel", "note", "headline", "excerpt", "stock", "shipping",
            "price", "verifiedAt", "verificationStatus", "version", "refreshedAt", "publishedAt",
        ))
        if isinstance(source.get("url"), str) and source["url"].startswith(("https://", "http://")):
            public["url"] = source["url"]
        if isinstance(source.get("metricsUrl"), str) and source["metricsUrl"].startswith(
            ("https://hunted.space/dashboard/", "https://greenfunding.jp/")
        ):
            public["metricsUrl"] = source["metricsUrl"]
        for key in ("votes", "backers", "pledgedJpy"):
            if type(source.get(key)) is int and 0 <= source[key] < 10**13:
                public[key] = source[key]
        if facts := texts(source.get("facts")):
            public["facts"] = facts
        for key, fields in (("specs", ("label", "value")), ("highlights", ("title", "body"))):
            if isinstance(source.get(key), list):
                public[key] = [strings(row, fields) for row in source[key][:6] if isinstance(row, dict)]
        for key in ("rating", "reviews", "points", "comments"):
            if type(source.get(key)) in (int, float) and 0 <= source[key] <= 1_000_000_000:
                public[key] = source[key]
        if public:
            sources.append(public)
        if isinstance(source.get("gallery"), list):
            gallery.extend(source["gallery"][:8])
    if sources:
        result["sources"] = sources
    if isinstance(launch.get("gallery"), list):
        gallery = launch["gallery"][:8] + gallery
    images = [local(name) for name in edition.get("images", []) if name in media_files()]
    if images:
        result["gallery"] = images
        return result
    for image in gallery:
        link = image.get("url") if isinstance(image, dict) else image
        if not isinstance(link, str) or not link.startswith("https://") or len(link) > 2000:
            continue
        try:
            src = _public_asset(_asset_image(link), local)
        except ValueError:
            continue
        if src and src not in images:
            images.append(src)
        if len(images) == 6:
            break
    if images:
        result["gallery"] = images
    return result


def public_board(
    kind: str,
    payload: dict[str, Any],
    settings: Settings,
    local: Callable[[str], str] = lambda name: f"./data/boards/media/{name}",
) -> dict[str, Any]:
    def clean(value: Any) -> Any:
        if isinstance(value, list):
            return [clean(item) for item in value]
        if not isinstance(value, dict):
            return value
        out = {}
        for key, item in value.items():
            if key not in FIELDS:
                continue
            if key in ("logoSrc", "avatarSrc", "imageSrc"):
                if isinstance(item, str) and (src := _public_asset(item, local)):
                    out[key] = src
            elif key in ("url", "sourceUrl"):
                if isinstance(item, str) and item.startswith(("https://", "http://")):
                    out[key] = item
            else:
                out[key] = clean(item)
        return out

    board = decorate_board(kind, payload, settings)
    result = {k: clean(board[k]) for k in (*PUBLIC_KEYS[kind], "generatedAt") if k in board}
    if kind in {"software", "hardware"}:
        for index, product in enumerate(board.get("products") or []):
            if isinstance(product, dict):
                result["products"][index].update(_product_detail(product, local))
    return result


class BoardFeed:
    """Per-app last good data and independent locks for each board."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.locks = {kind: Lock() for kind in BOARD_KINDS}
        self.last: dict[str, dict[str, Any]] = {}
        self.cache: dict[str, tuple[float, bytes, str, str]] = {}
        self.check_after: dict[str, float] = {}
        self.public_until: dict[str, float] = {}
        self.product_images: dict[str, str] = {}
        self.hardware = HardwareMarket(settings.data_dir)

    @contextmanager
    def running(self, enabled: bool) -> Iterator[None]:
        """Keep the collector-backed rankings current even when no browser is open."""
        with self.hardware.running(enabled):
            if not enabled:
                yield
                return
            stop = Event()

            def maintain() -> None:
                # Let startup and the hardware fetch settle first. The same per-board
                # cooldown covers background checks and refreshes triggered by a view.
                while not stop.wait(REFRESH_CHECK_SECONDS):
                    for kind in ("dashboard", "industry"):
                        if stop.is_set():
                            return
                        try:
                            if self.needs_refresh(kind):
                                self.read(kind)  # Start from the most recent collector snapshot.
                                self.refresh(kind)
                        except Exception as exc:
                            log.warning("Board check failed for %s (%s)", kind, type(exc).__name__)

            thread = Thread(target=maintain, name="board-refresh", daemon=True)
            thread.start()
            try:
                yield
            finally:
                stop.set()
                thread.join(timeout=0.2)

    def _base(self, kind: str) -> dict[str, Any]:
        if kind in self.last:
            return self.last[kind]
        raw = _read_snapshot(kind, self.settings, keys=_keys(kind))
        return _usable(kind, raw) or raw

    def needs_refresh(self, kind: str) -> bool:
        # The standalone CLI and static exports own their refresh cadence.
        if not os.getenv("MYSQL_HOST") or kind not in ("dashboard", "industry", "software"):
            return False
        with self.locks[kind]:
            if time.monotonic() < self.check_after.get(kind, 0):
                return False
            self.check_after[kind] = time.monotonic() + 900
            return True

    def refresh(self, kind: str) -> None:
        from .board_refresh import product_thumbnail, updates
        from .databoard import now_iso

        try:
            with self.locks[kind]:
                previous = self._base(kind)
            if kind == "software":
                products = previous.get("products", [])
                links = {p.get("url") for p in products}
                found = {url: src for url, src in self.product_images.items() if url in links}
                for product in products[:50]:
                    url = product.get("url", "")
                    if (
                        product.get("logo")
                        or (product.get("productHunt") or {}).get("logo")
                        or url.rstrip("/") in _product_marks()
                        or url in found
                    ):
                        continue
                    if src := product_thumbnail(product):
                        found[url] = src
                with self.locks[kind]:
                    if self.product_images != found:
                        self.product_images = found
                        self.cache.pop(kind, None)
                return
            # Never hold a request lock during an external feed request.
            for block in updates(kind, previous):
                if not (valid := _usable(kind, block)):
                    continue
                with self.locks[kind]:
                    self.last[kind] = merge_board_snapshot(
                        self._base(kind), {**valid, "generatedAt": now_iso()}
                    )
                    self.public_until[kind] = time.monotonic() + 1800
                    self.cache.pop(kind, None)
        except Exception as exc:
            log.warning("Public board refresh failed for %s (%s)", kind, type(exc).__name__)

    def _project(self, kind: str, value: dict[str, Any]) -> dict[str, Any]:
        if kind == "hardware":
            value = market_board(value, self.hardware.data, datetime.now(CN))
        board = public_board(kind, value, self.settings)
        if kind == "hardware":
            self.hardware.media.localize(board, lambda name: f"./data/boards/media/{name}")
        return board

    def read(self, kind: str) -> tuple[bytes, str, str]:
        if kind not in self.locks:
            raise BoardError("unknown board")
        with self.locks[kind]:
            cached = self.cache.get(kind)
            if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
                return cached[1:]
            previous = self.last.get(kind)
            base = self._base(kind)
            incoming = _usable(kind, _read_collection(kind)) or _usable(kind, _read_upstream(kind))
            source = "cached" if previous else "snapshot"
            if incoming:
                try:
                    merged = merge_board_snapshot(base, incoming)
                    result = self._project(kind, merged)
                except (TypeError, ValueError, AttributeError, KeyError):
                    log.warning("Malformed board snapshot for %s", kind)
                else:
                    self.last[kind] = merged
                    source = "collection"
            if source != "collection":
                result = self._project(kind, base)
                if time.monotonic() < self.public_until.get(kind, 0):
                    source = "public"
            if kind == "hardware" and self.hardware.live:
                source = "public"
            if kind == "software":
                for product in result.get("products", []):
                    if src := self.product_images.get(product.get("url", "")):
                        product.setdefault("imageSrc", src)
            data = to_json(result)
            etag = '"' + hashlib.sha256(data).hexdigest() + '"'
            self.cache[kind] = (time.monotonic(), data, etag, source)
            return data, etag, source
