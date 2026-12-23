#!/usr/bin/env python3
"""Snapshot the dev API's live boards and mirror their image assets."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

BOARD_ENDPOINTS: tuple[tuple[str, str], ...] = (
    ("dashboard", "/api/boards/dashboard"),
    ("industry", "/api/boards/industry"),
    ("products", "/api/products"),
    ("hardware", "/api/hardware"),
)
FIXED_LOGO_DOMAINS = ("artificialanalysis.ai", "github.com", "huggingface.co")
PUBLIC_MEDIA = "./data/boards/media/"
DOMAIN_RE = re.compile(
    r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)
MEDIA_SUFFIX = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/avif": ".avif",
    "image/gif": ".gif",
    "image/svg+xml": ".svg",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
}
MAX_ASSET_BYTES = 5 * 1024 * 1024
REPO_ROOT = Path(__file__).resolve().parents[1]
LOCAL_LOGOS = REPO_ROOT / "app" / "board_logos"
LOCAL_MEDIA = REPO_ROOT / "app" / "board_media"
PUBLIC_DATA_CACHE = Path.home() / ".cache" / "discovery-one" / "pages"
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


class SnapshotError(RuntimeError):
    """A dev board or board asset could not be snapshotted."""


def _media_type(value: str | None) -> str:
    media = (value or "").split(";", 1)[0].strip().lower()
    if media not in MEDIA_SUFFIX:
        raise SnapshotError(f"unsupported board asset type: {media or 'unknown'}")
    return media


def _logo_ref(domain: str) -> str:
    return f"/api/assets/logo?domain={urllib.parse.quote(domain, safe='')}"


def _query_value(ref: str, key: str) -> str:
    parsed = urllib.parse.urlsplit(ref)
    values = urllib.parse.parse_qs(parsed.query, keep_blank_values=True).get(key, [])
    if len(values) != 1 or not values[0]:
        raise SnapshotError(f"invalid board asset reference: {ref}")
    return values[0]


def normalize_asset_ref(value: str) -> str:
    if value.startswith(PUBLIC_MEDIA):
        name = value.removeprefix(PUBLIC_MEDIA)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,253}", name) or ".." in name:
            raise SnapshotError("invalid public board media path")
        if Path(name).suffix not in LOGO_SUFFIX_MEDIA:
            raise SnapshotError("invalid public board media type")
        return value
    if value.startswith("/api/assets/logo?"):
        domain = _query_value(value, "domain").strip().lower().rstrip(".")
        if not DOMAIN_RE.fullmatch(domain) or ".." in domain:
            raise SnapshotError(f"invalid logo domain: {domain}")
        return _logo_ref(domain)
    if value.startswith("/api/assets/image?"):
        source = _query_value(value, "url")
        if not source:
            raise SnapshotError("empty image source")
        return f"/api/assets/image?url={urllib.parse.quote(source, safe='')}"
    raise SnapshotError(f"unsupported board asset reference: {value}")


def collect_asset_refs(value: Any) -> set[str]:
    refs: set[str] = set()
    if isinstance(value, dict):
        for child in value.values():
            refs.update(collect_asset_refs(child))
    elif isinstance(value, list):
        for child in value:
            refs.update(collect_asset_refs(child))
    elif isinstance(value, str) and value.startswith(("/api/assets/", PUBLIC_MEDIA)):
        refs.add(normalize_asset_ref(value))
    return refs


def rewrite_assets(value: Any, paths: dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: rewrite_assets(child, paths) for key, child in value.items()}
    if isinstance(value, list):
        return [rewrite_assets(child, paths) for child in value]
    if isinstance(value, str) and value.startswith(("/api/assets/", PUBLIC_MEDIA)):
        return paths[normalize_asset_ref(value)]
    return value


def _request_headers(*, accept: str, token: str = "") -> dict[str, str]:
    headers = {"Accept": accept, "User-Agent": "DiscoveryOnePagesSnapshot/0.1"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_json(base: str, path: str, timeout: int, *, token: str = "") -> dict[str, Any]:
    request = urllib.request.Request(
        base + path,
        headers=_request_headers(accept="application/json", token=token),
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"failed to fetch board {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SnapshotError(f"board payload is not an object: {path}")
    return payload


def fetch_bytes(url: str, timeout: int) -> tuple[bytes, str]:
    request = urllib.request.Request(
        url,
        headers={"Accept": "image/*", "User-Agent": "DiscoveryOnePagesSnapshot/0.1"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            media = _media_type(response.headers.get("Content-Type"))
            payload = response.read(MAX_ASSET_BYTES + 1)
    except (OSError, SnapshotError) as exc:
        raise SnapshotError(f"failed to fetch board asset {url}: {exc}") from exc
    if not payload or len(payload) > MAX_ASSET_BYTES:
        raise SnapshotError(f"invalid board asset size: {url}")
    return payload, media


def _local_asset(ref: str) -> tuple[bytes, str] | None:
    if ref.startswith("/api/assets/logo?"):
        domain = _query_value(ref, "domain")
        for suffix, media in LOGO_SUFFIX_MEDIA.items():
            path = LOCAL_LOGOS / f"{domain}{suffix}"
            if path.is_file():
                return path.read_bytes(), media
        return None

    source = _query_value(ref, "url")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    image = LOCAL_MEDIA / f"{digest}.img"
    media_file = LOCAL_MEDIA / f"{digest}.type"
    if not image.is_file() or not media_file.is_file():
        return None
    return image.read_bytes(), _media_type(media_file.read_text(encoding="ascii").strip())


def mirror_asset(ref: str, base: str, site: Path, timeout: int) -> tuple[str, str]:
    if ref.startswith(PUBLIC_MEDIA):
        # The public route serves just the files shipped with the workbench.
        # Reuse this checkout's pack and only fetch marks added by a newer dev.
        relative = Path(normalize_asset_ref(ref))
        name = relative.name
        hashed = bool(re.fullmatch(r"[a-f0-9]{64}", relative.stem))
        local = LOCAL_MEDIA / f"{relative.stem}.img" if hashed else LOCAL_LOGOS / name
        if local.is_file() and not local.is_symlink():
            payload = local.read_bytes()
        elif not base:
            raise SnapshotError(f"missing packaged board image: {name}")
        else:
            payload, _ = fetch_bytes(f"{base}/app/{relative.as_posix()}", timeout)
        destination = site / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        return relative.as_posix(), "image" if hashed else "logo"
    try:
        payload, media = fetch_bytes(base + ref, timeout)
    except SnapshotError:
        local = _local_asset(ref)
        if local is None:
            raise
        payload, media = local
    suffix = MEDIA_SUFFIX[media]
    if ref.startswith("/api/assets/logo?"):
        domain = _query_value(ref, "domain")
        relative = Path("assets") / "board-logos" / f"{domain}{suffix}"
    else:
        source = _query_value(ref, "url")
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        relative = Path("assets") / "board-media" / f"{digest}{suffix}"
    destination = site / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    return relative.as_posix(), "logo" if ref.startswith("/api/assets/logo?") else "image"


def patch_bundled_board_assets(site: Path, paths: dict[str, str]) -> tuple[int, int]:
    """Replace literal dev API asset URLs in the downloaded JavaScript bundles."""

    patched_files = 0
    replacements = 0
    for path in site.rglob("*.js"):
        if not path.is_file():
            continue
        try:
            source = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        patched = source
        # Longest references first so a prefixed URL cannot match a shorter one.
        for ref, relative in sorted(paths.items(), key=lambda item: len(item[0]), reverse=True):
            count = patched.count(ref)
            if count:
                patched = patched.replace(ref, relative)
                replacements += count
        if patched != source:
            path.write_text(patched, encoding="utf-8")
            patched_files += 1
    return patched_files, replacements


def _fallback_board(site: Path, name: str) -> dict[str, Any] | None:
    """Keep the last checked-in board when dev requires a browser-only login.

    The source data snapshot is still fetched from dev. Boards are an optional
    enhancement and an old board must not make the Pages deployment fail.
    """
    for relative in (Path("app/data/boards") / f"{name}.json", Path("data/boards") / f"{name}.json"):
        path = site / relative
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if isinstance(payload, dict):
            return payload
    return None


def snapshot_boards(base: str, site: Path, *, workers: int = 12, timeout: int = 180, token: str = "") -> None:
    base = base.rstrip("/")
    payloads: dict[str, dict[str, Any]] = {}
    fallback_names: list[str] = []
    for name, path in BOARD_ENDPOINTS:
        kind = "software" if name == "products" else name
        try:
            # The public workbench and the authenticated API can be different
            # components. Never pass the account token to the public route.
            payloads[name] = fetch_json(base, f"/data/live-boards/{kind}.json", timeout)
            continue
        except SnapshotError:
            pass
        try:
            payloads[name] = fetch_json(base, path, timeout, token=token)
        except SnapshotError as exc:
            fallback = _fallback_board(site, name)
            if fallback is None:
                raise
            payloads[name] = fallback
            fallback_names.append(name)
            print(f"dev board {name} unavailable ({exc}); kept checked-in snapshot")
    refs = {ref for payload in payloads.values() for ref in collect_asset_refs(payload)}
    refs.update(_logo_ref(domain) for domain in FIXED_LOGO_DOMAINS)

    paths: dict[str, str] = {}
    counts: Counter[str] = Counter()
    total_bytes = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(mirror_asset, ref, base, site, timeout): ref
            for ref in sorted(refs)
        }
        for future in concurrent.futures.as_completed(futures):
            ref = futures[future]
            try:
                relative, kind = future.result()
            except Exception as exc:
                raise SnapshotError(f"failed to mirror {ref}: {exc}") from exc
            paths[ref] = relative
            counts[kind] += 1
            total_bytes += (site / relative).stat().st_size

    legacy = {ref: path for ref, path in paths.items() if ref.startswith("/api/assets/")}
    patched_files, patched_refs = patch_bundled_board_assets(site, legacy)

    board_dir = site / "data" / "boards"
    board_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in payloads.items():
        destination = board_dir / f"{name}.json"
        destination.write_text(
            json.dumps(rewrite_assets(payload, paths), ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    print(
        f"snapshotted {len(payloads)} boards; mirrored "
        f"{counts['logo']} logos and {counts['image']} images ({total_bytes} bytes); "
        f"patched {patched_files} bundles ({patched_refs} asset refs)"
        + (f"; fallbacks: {','.join(fallback_names)}" if fallback_names else "")
    )


def restore_public_data(digest: str, site: Path) -> None:
    """Stage a previously reviewed dev export on an offline, manual Pages run.

    The runner accepts a content digest only. The bundle is a JSON object with
    the full card snapshot (including views) under discovery-one and four
    public boards under their output names. No executable files or arbitrary
    paths come from the bundle. The frontend and artwork come from checkout.
    """
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise SnapshotError("invalid public data digest")
    source = PUBLIC_DATA_CACHE / f"{digest}.json"
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 100 * 1024 * 1024:
        raise SnapshotError("missing or invalid public data file")
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise SnapshotError("public data failed integrity check")
    bundle = json.loads(raw)
    names = ["discovery-one", *(name for name, _ in BOARD_ENDPOINTS)]
    if not isinstance(bundle, dict) or set(bundle) != set(names) or not all(
        isinstance(bundle[name], dict) and bundle[name] for name in names
    ):
        raise SnapshotError("expected a full snapshot and four public boards")
    cards = bundle["discovery-one"]
    if cards.get("partial") or not isinstance(cards.get("articles"), list) or not cards["articles"]:
        raise SnapshotError("incomplete card snapshot")
    refs = collect_asset_refs([bundle[name] for name in names[1:]])
    if not refs or any(not ref.startswith(PUBLIC_MEDIA) for ref in refs):
        raise SnapshotError("expected public board image paths")
    for ref in sorted(refs):
        mirror_asset(ref, "", site, 0)
    for name in names:
        folder = site / "data"
        if name != "discovery-one":
            folder /= "boards"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.json").write_text(
            json.dumps(bundle[name], ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
    print(f"restored {len(cards['articles'])} cards, four boards and {len(refs)} packaged images")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="dev site origin")
    parser.add_argument("--site", default="site", help="static site output directory")
    parser.add_argument("--cached-data-sha256", default="", help="reviewed public JSON on the Pages runner")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument(
        "--token",
        default=os.environ.get("DEV_API_TOKEN", "").strip(),
        help="optional Bearer token for protected dev board endpoints",
    )
    args = parser.parse_args()
    try:
        if args.cached_data_sha256:
            restore_public_data(args.cached_data_sha256, Path(args.site))
            return 0
        snapshot_boards(
            args.base.rstrip("/"),
            Path(args.site),
            workers=max(1, args.workers),
            timeout=max(1, args.timeout),
            token=args.token,
        )
    except SnapshotError as exc:
        print(f"error: {exc}", file=__import__("sys").stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
