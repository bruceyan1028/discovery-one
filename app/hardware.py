"""A rolling hardware market feed, independent of the store catalog."""

from __future__ import annotations

import errno
import json
import logging
import re
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event, Thread

from . import hardware_sources as sources
from .hardware_media import HardwareMedia
from .hardware_sources import CN, DAYS, PROVIDERS, Fetch, Row

log = logging.getLogger(__name__)
PACK = Path(__file__).with_name("board_snapshots")
FILENAME = "hardware-market.json"
REFRESH_SECONDS = 1800
RETRY_SECONDS = 300
RANKING = (
    f"近 {DAYS} 天的产品按各平台的投票和评论数排名，互动权重每 7 天减半。"
    "在筹项目按支持人数排名。只计有互动的产品，同款在各平台的名次取倒数后相加，得分高的排在前面。"
)


@lru_cache(maxsize=1)
def _profiles() -> dict[str, Row]:
    return json.loads((PACK / "hardware-profiles.json").read_bytes())


def _current(row: Row, now: datetime) -> bool:
    try:
        if row.get("expiresAt"):
            return datetime.fromisoformat(row["expiresAt"]) > now
        return now - timedelta(days=DAYS) <= datetime.fromisoformat(row["publishedAt"]) <= now
    except (ValueError, TypeError, KeyError):
        return False


def _aware(stamp: str) -> bool:
    try:
        return datetime.fromisoformat(stamp).tzinfo is not None
    except (ValueError, TypeError):
        return False


def _valid_item(key: str, row: Row) -> bool:
    if not isinstance(row, dict):
        return False
    required = ("id", "name", "category", "url", "event", "headline")
    if not all(isinstance(row.get(field), str) and row[field] for field in required):
        return False
    if not re.fullmatch(key + r"-[0-9]{1,12}", row["id"]):
        return False
    root = {"it": "www.ithome.com", "ph": "www.producthunt.com", "gf": "greenfunding.jp"}[key]
    if not row["url"].startswith("https://" + root + "/"):
        return False
    if not _aware(row.get("verifiedAt")) or not _aware(row.get("expiresAt" if key == "gf" else "publishedAt")):
        return False
    if "publishedAt" in row and not _aware(row["publishedAt"]):
        return False
    if key == "gf" and not row.get("backers"):
        return False
    for metric in ("votes", "comments", "backers", "pledgedJpy"):
        if metric in row and (type(row[metric]) is not int or not 0 <= row[metric] < 10**13):
            return False
    gallery = row.get("gallery", [])
    if not isinstance(gallery, list) or len(gallery) > 8:
        return False
    return all(isinstance(url, str) and sources._image(url) == url for url in [*gallery, row.get("image", "")])


def _load(path: Path) -> Row:
    try:
        if path.stat().st_size > 4 * 1024 * 1024:
            return {}
        data = json.loads(path.read_bytes())
        if isinstance(data, dict):
            return {
                key: block for key, block in data.items()
                if key in PROVIDERS and isinstance(block, dict) and _aware(block.get("updatedAt"))
                and isinstance(block.get("items"), list)
                and all(_valid_item(key, row) for row in block["items"])
            }
    except (OSError, ValueError):
        pass
    return {}


def load_market(cache: Path | None = None) -> Row:
    saved = _load(PACK / FILENAME)
    if cache:
        for key, group in _load(cache).items():
            if key not in saved or datetime.fromisoformat(group["updatedAt"]) > datetime.fromisoformat(
                saved[key]["updatedAt"]
            ):
                saved[key] = group
    return saved


def save_market(path: Path, market: Row) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(json.dumps(market, ensure_ascii=False, indent=2).encode() + b"\n")
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _summaries(rows: list[Row]) -> None:
    # Only public headlines from new devices go to the existing translation service.
    pending = [row for row in rows if not row.get("summary") and row["id"] not in _profiles()]
    if not pending:
        return
    from .gtranslate import translate_texts

    try:
        translations = translate_texts([row["headline"] for row in pending], target="zh-CN", preserve_terms=True)
        for row, text in zip(pending, translations, strict=False):
            if text and re.search("[一-鿿]", text):
                row["summary"] = text[:320]
    except Exception as exc:
        log.warning("Hardware translation unavailable (%s)", type(exc).__name__)


def refresh_market(previous: Row, now: datetime, get: Fetch = sources.fetch) -> Row:
    """Replace active campaigns, retain launches until expiry even after they leave a short feed."""
    market = dict(previous)
    stamp = now.astimezone(CN).isoformat(timespec="seconds")
    for key, fetch in (("it", sources.ithome), ("gf", sources.green_funding), ("ph", sources.product_hunt)):
        try:
            old = {r["id"]: r for r in previous.get(key, {}).get("items", []) if _current(r, now)}
            rows = fetch(get, now, old) if key in ("it", "gf") else fetch(get, now)
            items = {} if key == "gf" else dict(old)
            for row in rows:
                if not _current(row, now) or _profiles().get(row["id"], {}).get("exclude"):
                    continue
                saved = old.get(row["id"], {})
                # Product Hunt's feed switches between a product and its
                # launch URL for the same post ID. Keep the more precise link.
                if (
                    key == "ph" and saved and saved["name"] == row["name"]
                    and "/launches/" in saved["url"] and "/launches/" not in row["url"]
                    and saved["publishedAt"] == row["publishedAt"]
                    and saved["url"].partition("/launches/")[0].rstrip("/")
                    == row["url"].partition("/launches/")[0].rstrip("/")
                ):
                    row["url"] = saved["url"]
                if saved.get("url") == row["url"] and saved.get("name") == row["name"]:
                    if saved.get("headline") == row.get("headline") and saved.get("summary") and not row.get("summary"):
                        row["summary"] = saved["summary"]
                    if not row.get("image") and saved.get("image"):
                        row["image"] = saved["image"]
                    # Preserve the verified gallery for this exact edition. Campaign pages
                    # can prepend a discount banner or progress graphic at any time.
                    if saved.get("gallery") and saved.get("image") == row.get("image"):
                        row["gallery"] = saved["gallery"]
                    if key == "it" and "comments" not in row and "comments" in saved:
                        row["comments"] = saved["comments"]
                        row["verifiedAt"] = saved["verifiedAt"]
                    if key == "gf" and saved.get("publishedAt") and not row.get("publishedAt"):
                        for field in ("publishedAt", "metricsUrl", "event"):
                            row[field] = saved[field]
                row.setdefault("verifiedAt", stamp)
                if not _valid_item(key, row):
                    raise ValueError("invalid hardware source item")
                items[row["id"]] = row
            current = sorted(items.values(), key=_published, reverse=True)[:150]
            _summaries(current)
            market[key] = {"updatedAt": stamp, "items": current}
            log.info("Hardware %s: %d events, %d retained", key, len(rows), len(items))
        except Exception as exc:
            # A provider outage must neither clear other feeds nor advance its observation time.
            log.warning("Hardware provider %s unavailable (%s)", key, type(exc).__name__)
    return market


def _identity(row: Row) -> str:
    return re.sub(r"[\s_-]+", "", unicodedata.normalize("NFKC", row["name"]).casefold())


def _heat(row: Row, now: datetime) -> float:
    if "backers" in row:
        return row["backers"]
    age = (now - datetime.fromisoformat(row["publishedAt"])).total_seconds() / 86400
    return (row.get("votes", 0) + row.get("comments", 0)) * 2 ** (-age / 7)


def _published(row: Row) -> float:
    return datetime.fromisoformat(row["publishedAt"]).timestamp() if row.get("publishedAt") else 0


def _product(records: list[Row], rank: int | None, now: datetime) -> Row:
    newest = max(records, key=_published)
    profile = _profiles().get(newest["id"], {})
    evidence = []
    for row in records:
        provider = row["id"].split("-")[0]
        evidence.append({
            "name": PROVIDERS[provider],
            "typeLabel": row["event"],
            **{k: row[k] for k in (
                "url", "headline", "publishedAt", "verifiedAt", "gallery", "metricsUrl",
                "votes", "comments", "backers", "pledgedJpy",
            ) if k in row},
        })
    # Campaign covers often show the actual device, even when the launch post
    # only contains screenshots of a companion app.
    covers = [r["image"] for r in records if "backers" in r and r.get("image")]
    if covers and len(records) > 1:
        evidence[0]["gallery"] = covers + evidence[0].get("gallery", [])
    result = {
        "id": newest["id"], "name": newest["name"], "category": newest["category"],
        "summary": newest.get("summary") or newest["headline"],
        "url": newest["url"], "image": newest.get("image", ""),
        "verifiedAt": max(row["verifiedAt"] for row in records), "sources": evidence,
        "marketEvent": True, "heatRank": rank,
    }
    if profile.get("website"):
        result["website"] = profile["website"]
    if newest.get("company"):
        result["company"] = newest["company"]
    if newest.get("publishedAt") and datetime.fromisoformat(newest["publishedAt"]) >= now - timedelta(days=DAYS):
        result["publishedAt"] = newest["publishedAt"]
        result["releaseStatus"] = newest["event"]
    return result


def market_board(catalog: Row, market: Row, now: datetime) -> Row:
    """Fuse source-local ranks, counting each device at most once per source."""
    grouped: dict[str, list[Row]] = {}
    scores: dict[str, float] = {}
    coverage = []
    for key, source in PROVIDERS.items():
        block = market.get(key, {})
        rows = []
        for raw in block.get("items", []):
            extra = _profiles().get(raw["id"], {})
            if not _current(raw, now) or extra.get("exclude"):
                continue
            rows.append({**raw, **extra})
        coverage.append({"name": source, "updatedAt": block.get("updatedAt", ""), "count": len(rows)})
        rows.sort(key=lambda r: (_heat(r, now), _published(r), r["id"]), reverse=True)
        counted: set[str] = set()
        for row in rows:
            name = _identity(row)
            grouped.setdefault(name, []).append(row)
            if _heat(row, now) <= 0 or name in counted:
                continue
            counted.add(name)
            scores[name] = scores.get(name, 0.0) + 1 / len(counted)
    hot = sorted(scores, key=lambda name: (-scores[name], -max(map(_published, grouped[name])), name))
    products = [_product(grouped[name], position, now) for position, name in enumerate(hot, 1)]
    products.extend(_product(records, None, now) for name, records in grouped.items() if name not in scores)
    # The price/availability records remain accessible even for devices that reappear in the news.
    archive = [r for r in catalog.get("products", []) if not r.get("marketEvent")]
    return {
        **catalog, "products": products + archive, "coverage": coverage,
        "generatedAt": max(group["updatedAt"] for group in coverage),
        "methodology": {"ranking": RANKING},
    }


class HardwareMarket:
    """Use one non-blocking reader snapshot and one sequential worker per workbench."""

    def __init__(self, data_dir: Path):
        self.path = data_dir / FILENAME
        self.data = load_market(self.path)
        self.live = False
        self._read_only = False
        self.media = HardwareMedia(data_dir / "hardware-media")
        self._photos(self.data, online=False)

    def _photos(self, market: Row, *, online: bool) -> None:
        try:
            self.media.warm(market, online=online)
        except OSError as exc:
            log.warning("Could not cache device photos (%s)", type(exc).__name__)

    def refresh(self) -> bool:
        now = datetime.now(CN)
        updated = refresh_market(self.data, now)
        if updated != self.data:
            self._photos(updated, online=True)
            self.data = updated
            self.live = True
            if not self._read_only:
                try:
                    save_market(self.path, updated)
                except OSError as exc:
                    self._read_only = exc.errno == errno.EROFS
                    log.warning("Keeping hardware market in memory (storage errno %s)", exc.errno)
        return all(updated.get(k, {}).get("updatedAt") == now.isoformat(timespec="seconds") for k in PROVIDERS)

    @contextmanager
    def running(self, enabled: bool) -> Iterator[None]:
        if not enabled:
            yield
            return
        stop = Event()

        def loop() -> None:
            while not stop.is_set():
                try:
                    ok = self.refresh()
                except Exception:
                    log.exception("Hardware refresh failed")
                    ok = False
                stop.wait(REFRESH_SECONDS if ok else RETRY_SECONDS)

        thread = Thread(target=loop, name="hardware-market", daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
