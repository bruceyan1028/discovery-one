"""Real board snapshots and their optional production upstream.

The collectors publish four independent payloads.  This module keeps those
payload shapes intact, decorates them with same-origin asset URLs for the web
app, and falls back to the packaged snapshot whenever the optional upstream is
not configured or unavailable.
"""

from __future__ import annotations

import copy
import json
import logging
import math
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from .board_profiles import describe, retain_translations
from .config import Settings
from .json_codec import from_json

log = logging.getLogger("boards")

BOARD_KINDS = ("dashboard", "industry", "software", "hardware")
SNAPSHOT_FILES = {
    "dashboard": "dashboard-latest.json",
    "industry": "industry-board-latest.json",
    "software": "ai-products-latest.json",
    "hardware": "ai-hardware-latest.json",
}
UPSTREAM_PATHS = {
    "dashboard": "/api/boards/dashboard",
    "industry": "/api/boards/industry",
    "software": "/api/products",
    "hardware": "/api/hardware",
}
PACKAGED_SNAPSHOTS = Path(__file__).with_name("board_snapshots")
FUNDING_LOGOS = Path(__file__).with_name("board_funding_logos.json")
MAX_UPSTREAM_BYTES = 8 * 1024 * 1024


class BoardError(RuntimeError):
    """A board cannot be loaded from any configured source."""


COLLECTION_KEYS = ("rows", "models", "items", "products")

# Prefer the brand to the platform mark, then the publisher's own avatar.
BENCHMARK_ORG_DOMAINS = {
    "baidu": "baidu.com",
    "ifm": "ifm.ai",
    "zai-org": "z.ai",
    "qwen": "qwen.ai",
    "nvidia": "nvidia.com",
    "openai": "openai.com",
    "moonshotai": "moonshot.cn",
    "minimaxai": "minimaxi.com",
    "thinkingmachines": "thinkingmachines.ai",
    "deepseek-ai": "deepseek.com",
    "tencent": "tencent.com",
    "inclusionai": "inclusionai.org",
    "redhatai": "redhat.com",
    "xiaomimimo": "xiaomi.com",
    "meta-models": "meta.com",
    "poolside": "poolside.ai",
    "stepfun-ai": "stepfun.com",
    "upstage": "upstage.ai",
    "openpangu": "huawei.com",
    "allenai": "allenai.org",
    "skt": "sktelecom.com",
    "mistralai": "mistral.ai",
    "aleph-alpha": "aleph-alpha.com",
    "coherelabs": "cohere.com",
    "microsoft": "microsoft.com",
    "facebook": "meta.com",
    "openbmb": "openbmb.cn",
    "lgai-exaone": "lg.com",
    "google": "google.com",
}
DEFAULT_BOARD_LOGO = "huggingface.co"
TRENDING_AVATARS = {
    "atomicchat": "https://cdn-avatars.huggingface.co/v1/production/uploads/69cf8fa5b7bee3980535206f/_wFUtjc_L4WrMgAdpDwKn.png",
    "commoncrawl": "https://cdn-avatars.huggingface.co/v1/production/uploads/656fbeae7734a829bbd16252/RANGDo_aKsWYL2nKwkISh.png",
    "harness-hub": "https://cdn-avatars.huggingface.co/v1/production/uploads/62441d1d9fdefb55a0b7d12c/3hnC9tP4j8BlGQVXabNG4.png",
    "ista-daslab": "https://cdn-avatars.huggingface.co/v1/production/uploads/628e0ce4e53bbd334577fcb0/TRPtgtSavYjDJOK3S1I8M.png",
    "r3nzsec": "https://cdn-avatars.huggingface.co/v1/production/uploads/6a9170f7b8b3ac7c70f87035/lVJQixU6fhOC9OHJkWS27.png",
    "unsloth": "https://cdn-avatars.huggingface.co/v1/production/uploads/62ecdc18b72a69615d6bd857/E4lkPz1TZNLzIFr_dR273.png",
    "vyber07": "https://cdn-avatars.huggingface.co/v1/production/uploads/no-auth/T7Wf3qRNpzVRspcOZ7IiT.png"
}
CREATOR_DOMAINS = {
    "Thinking Machines": "thinkingmachines.ai", "Institute of Foundation Models": "ifm.ai",
    "Anthropic": "anthropic.com", "OpenAI": "openai.com", "Google": "google.com",
    "Meta": "meta.com", "Kimi": "moonshot.cn", "MiniMax": "minimaxi.com", "Alibaba": "qwen.ai",
}


@lru_cache(maxsize=1)
def _model_metrics() -> dict[str, Any]:
    """Public Artificial Analysis model pages. Match exact variants, never a model family."""
    with (PACKAGED_SNAPSHOTS / "model-metrics.json").open(encoding="utf-8") as handle:
        return json.load(handle)


@lru_cache(maxsize=1)
def _product_marks() -> dict[str, str]:
    """Known Product Hunt profiles, including weekly cards delivered without thumbnails."""
    with (PACKAGED_SNAPSHOTS / "product-marks.json").open(encoding="utf-8") as handle:
        return json.load(handle)


def _fill_metrics(model: dict[str, Any]) -> None:
    # The public leaderboard can omit performance and individual coding tests.
    # Keep any collector-provided values, including a legitimate zero.
    snapshot = _model_metrics()
    record = snapshot["models"].get(model.get("id"))
    if not record or record["url"] != model.get("url"):
        return
    metrics = {
        "coding": round((record["frontiercode20"] + record["terminalBench41"]) / 2, 1),
        "speed": record["speed"],
        "latency": record["latency"],
    }
    captured = record.get("capturedAt", snapshot["capturedAt"])
    for key, value in metrics.items():
        previous_date = (model.get("metricDates") or {}).get(key)
        if model.get(key) is None or (isinstance(previous_date, str) and previous_date < captured):
            model[key] = value
            model.setdefault("metricDates", {})[key] = captured


def _retain_measurements(previous: dict[str, Any], models: list[Any]) -> None:
    """A new ranking can include scores but no timings. Keep the original date per value."""
    saved = {
        row["id"]: row for row in previous.get("models") or []
        if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"] and row.get("url")
    }
    for model in models:
        if not isinstance(model, dict) or not isinstance(model.get("id"), str):
            continue
        old = saved.get(model["id"])
        if not old or old["url"] != model.get("url"):
            continue
        dates = old.get("metricDates") or {}
        for key in ("intelligence", "coding", "price", "speed", "latency"):
            value = old.get(key)
            if model.get(key) is not None or type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                continue
            try:
                observed = datetime.fromisoformat(dates.get(key) or previous.get("updatedAt")).date()
            except (TypeError, ValueError, AttributeError):
                continue
            model[key] = value
            model.setdefault("metricDates", {})[key] = observed.isoformat()


@lru_cache(maxsize=1)
def _funding_logos() -> dict[str, str]:
    try:
        payload = json.loads(FUNDING_LOGOS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    logos = payload.get("logos")
    if not isinstance(logos, dict):
        return {}
    return {
        str(key): str(value)
        for key, value in logos.items()
        if isinstance(value, str) and value
    }


def _older(old: dict[str, Any], incoming: dict[str, Any]) -> bool:
    key = "generatedAt" if "products" in incoming or "generatedAt" in incoming else "updatedAt"
    if not old.get(key) or not incoming.get(key):
        return False

    def stamp(value: str) -> datetime:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

    try:
        return stamp(incoming[key]) < stamp(old[key])
    except (ValueError, TypeError, AttributeError):
        return False


def merge_board_snapshot(previous: Any, incoming: Any) -> Any:
    """Keep the last good block while allowing fresh successful blocks through."""
    if isinstance(incoming, list):
        if not incoming and previous:
            return copy.deepcopy(previous)
        if incoming and all(isinstance(item, dict) and "key" in item for item in incoming):
            old_items = previous if isinstance(previous, list) else []
            merged_items: list[Any] = []
            for item in incoming:
                old_item = next(
                    (candidate for candidate in old_items if isinstance(candidate, dict)
                     and candidate.get("key") == item.get("key")),
                    {},
                )
                merged_items.append(merge_board_snapshot(old_item, item))
            present = {item.get("key") for item in incoming}
            merged_items.extend(
                copy.deepcopy(item)
                for item in old_items
                if isinstance(item, dict) and item.get("key") not in present
            )
            return merged_items
        return copy.deepcopy(incoming)
    if not isinstance(incoming, dict):
        return copy.deepcopy(incoming)
    old = previous if isinstance(previous, dict) else {}
    older = _older(old, incoming)
    if older and ("generatedAt" not in incoming or "products" in incoming):
        return copy.deepcopy(old)
    # Keep the timestamp of the actual rows when an update is empty or failed.
    if incoming.get("error") or any(
        old.get(key) and key in incoming and not incoming[key]
        for key in (*COLLECTION_KEYS, "sections", "periods")
    ):
        return copy.deepcopy(old or incoming)
    result = copy.deepcopy(old)
    for key, value in incoming.items():
        # A collector can publish a new section alongside an older overall stamp.
        if key == "generatedAt" and older:
            continue
        if value is None and isinstance(old.get(key), (dict, list)):
            continue
        result[key] = merge_board_snapshot(old.get(key), value)
        if key == "models" and isinstance(value, list) and old.get("models"):
            _retain_measurements(old, result[key])
        if key in ("github", "hfNew", "hfTrending") and isinstance(value, dict) and isinstance(old.get(key), dict):
            retain_translations(key, old[key], result[key])
    return result


def _asset_logo(domain: Any) -> str:
    value = str(domain or "").strip().lower()
    return f"/api/assets/logo?domain={quote(value, safe='')}" if value else ""


def _asset_image(url: Any) -> str:
    value = str(url or "").strip()
    return f"/api/assets/image?url={quote(value, safe='')}" if value else ""


@lru_cache(maxsize=8)
def _read_cached(path: str, modified_ns: int, keys: tuple[str, ...] = ()) -> dict[str, Any]:
    del modified_ns
    payload = from_json(Path(path).read_bytes())
    if not isinstance(payload, dict):
        raise BoardError(f"board snapshot is not an object: {path}")
    if keys:
        return {key: payload[key] for key in keys if key in payload}
    return payload


def _snapshot_candidates(kind: str, settings: Settings) -> list[Path]:
    filename = SNAPSHOT_FILES[kind]
    paths: list[Path] = []
    override = os.getenv("BOARD_SNAPSHOT_DIR", "").strip()
    if override:
        paths.append(Path(override) / filename)
    paths.extend((settings.data_dir / "boards" / filename, PACKAGED_SNAPSHOTS / filename))
    return paths


def _read_snapshot(kind: str, settings: Settings, *, keys: tuple[str, ...] = ()) -> dict[str, Any]:
    tried: list[str] = []
    for path in _snapshot_candidates(kind, settings):
        tried.append(str(path))
        try:
            stat = path.stat()
        except OSError:
            continue
        data = _read_cached(str(path), stat.st_mtime_ns, keys)
        return copy.deepcopy(data)
    raise BoardError(f"no snapshot for {kind}: {', '.join(tried)}")


def _read_upstream(kind: str) -> dict[str, Any] | None:
    base = os.getenv("BOARD_API_BASE", "").strip().rstrip("/")
    if not base:
        return None
    url = base + UPSTREAM_PATHS[kind]
    headers = {
        "Accept": "application/json",
        "User-Agent": "DiscoveryOneBoard/0.1",
        "Cache-Control": "no-cache",
    }
    token = os.getenv("BOARD_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    timeout = max(1, min(int(os.getenv("BOARD_API_TIMEOUT", "8")), 30))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read(MAX_UPSTREAM_BYTES + 1)
            if len(payload) > MAX_UPSTREAM_BYTES:
                raise BoardError(f"upstream board exceeds {MAX_UPSTREAM_BYTES} bytes")
        value = from_json(payload)
        if not isinstance(value, dict):
            raise BoardError("upstream board is not an object")
        return value
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, BoardError) as exc:
        log.warning("board upstream failed for %s: %s", kind, exc)
        return None


def _decorate_dashboard(payload: dict[str, Any], settings: Settings) -> None:
    leaderboard = payload.get("leaderboard") or {}
    groups = [leaderboard, *(leaderboard.get("buckets") or [])]
    for group in groups:
        for model in group.get("models") or []:
            if not isinstance(model, dict):
                continue
            creator = model.get("creator")
            domain = model.get("logoDomain") or CREATOR_DOMAINS.get(creator) or BENCHMARK_ORG_DOMAINS.get(
                str(creator or "").lower()
            )
            if domain:
                model["logoSrc"] = _asset_logo(domain)
            _fill_metrics(model)

    sections = (payload.get("hfTrending") or {}).get("sections") or []
    for section in sections:
        for item in section.get("items") or []:
            if not isinstance(item, dict):
                continue
            describe(section.get("key", "models"), item)
            org = str(item.get("owner") or "").lower()
            domain = item.get("logoDomain") or BENCHMARK_ORG_DOMAINS.get(org)
            avatar = item.get("avatarUrl") or TRENDING_AVATARS.get(org)
            if not domain and avatar:
                item["avatarSrc"] = _asset_image(avatar)
            item["logoSrc"] = _asset_logo(domain or DEFAULT_BOARD_LOGO)


def _decorate_industry(payload: dict[str, Any]) -> None:
    avatars = {key.lower(): url for key, url in (payload.get("hfAvatars") or {}).items()}
    github = payload.get("github") or {}
    for period in github.get("periods") or []:
        for repo in period.get("rows") or []:
            if not isinstance(repo, dict):
                continue
            describe("github", repo)
            if repo.get("avatarUrl"):
                repo["avatarSrc"] = _asset_image(repo["avatarUrl"])
            else:
                repo["logoSrc"] = _asset_logo("github.com")

    for benchmark in payload.get("benchmarks") or []:
        for row in benchmark.get("rows") or []:
            if not isinstance(row, dict):
                continue
            org = str(row.get("modelId") or "").split("/")[0].lower()
            domain = BENCHMARK_ORG_DOMAINS.get(org)
            if domain:
                row["logoSrc"] = _asset_logo(domain)
            elif avatars.get(org):
                row["avatarSrc"] = _asset_image(avatars[org])

    for section in (payload.get("hfNew") or {}).get("periods") or []:
        for period in section.get("periods") or []:
            for item in period.get("items") or []:
                if not isinstance(item, dict):
                    continue
                describe(section.get("key", "models"), item)
                org = str(item.get("owner") or item.get("repo", "").split("/")[0]).lower()
                domain = item.get("logoDomain") or BENCHMARK_ORG_DOMAINS.get(org)
                item["logoSrc"] = _asset_logo(domain or DEFAULT_BOARD_LOGO)
                if not domain and avatars.get(org):
                    item["avatarSrc"] = _asset_image(avatars[org])

    funding_logos = _funding_logos()
    for item in (payload.get("funding") or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        describe("funding", item)
        source = funding_logos.get(str(item.get("profileUrl") or "").rstrip("/")) or item.get(
            "logoUrl"
        )
        if source:
            item["logoSrc"] = _asset_image(source)
        elif item.get("website"):
            host = urlparse(str(item["website"])).hostname
            if host:
                item["logoSrc"] = _asset_logo(host)


def decorate_board(kind: str, payload: dict[str, Any], settings: Settings) -> dict[str, Any]:
    if kind not in BOARD_KINDS:
        raise BoardError(f"unknown board: {kind}")
    value = copy.deepcopy(payload)
    if kind == "dashboard":
        _decorate_dashboard(value, settings)
    elif kind == "industry":
        _decorate_industry(value)
    elif kind == "software":
        for product in value.get("products") or []:
            if isinstance(product, dict):
                source = (product.get("logo") or (product.get("productHunt") or {}).get("logo")
                          or _product_marks().get(str(product.get("url") or "").rstrip("/")))
                if source:
                    product["imageSrc"] = _asset_image(source)
    elif kind == "hardware":
        for product in value.get("products") or []:
            if isinstance(product, dict) and product.get("image"):
                product["imageSrc"] = _asset_image(product["image"])
    return value


def get_board(kind: str, settings: Settings) -> dict[str, Any]:
    if kind not in BOARD_KINDS:
        raise BoardError(f"unknown board: {kind}")
    snapshot = _read_snapshot(kind, settings)
    upstream = _read_upstream(kind)
    payload = merge_board_snapshot(snapshot, upstream) if upstream is not None else snapshot
    if kind == "hardware":
        from .hardware import CN, FILENAME, load_market, market_board

        payload = market_board(payload, load_market(settings.data_dir / FILENAME), datetime.now(CN))
    return decorate_board(kind, payload, settings)
