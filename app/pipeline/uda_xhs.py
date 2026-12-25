"""Ingest Xiaohongshu subscription batches delivered by UDA.

This is the production collection chain for 小红书 ported onto the OSS
pipeline. 小红书 has no anonymous public listing, so the production system does
not scrape it: UDA crawls the subscribed accounts
daily and publishes one ``records.jsonl`` batch per run into OBS. Discovery One
lists pending batches, downloads and verifies them, writes the notes through
the normal collection/dedupe path, and only then acknowledges the batch (an
unacknowledged batch is delivered again, and the dedupe key ``xhs:<note_id>``
absorbs the repeat).

Only collection changes here. The note text becomes the signal summary; body
extraction and view building stay in ``app.reader``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from ..collectors import RawItem
from ..config import Settings
from ..db import Database
from ..util import now_ms
from .collect import store_item

log = logging.getLogger("pipeline.uda_xhs")

PLATFORM = "xiaohongshu"
PENDING_STATES = {"produced", "replay_pending"}
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
NOTE_URL_RE = re.compile(r"xiaohongshu\.com/(?:explore|discovery/item)/([0-9a-f]{24})", re.I)
_DEFAULT_LOGO = "logos/sources/xiaohongshu.png"


class UdaError(RuntimeError):
    """A UDA API or batch-verification problem that is safe to report."""


# --- HTTP ----------------------------------------------------------------


def _opener() -> urllib.request.OpenerDirector:
    # Internal services: do not let HTTP(S)_PROXY reroute the request.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api_request(
    settings: Settings,
    method: str,
    path: str,
    *,
    payload: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> Any:
    token = settings.uda_api_token.strip()
    if not token:
        raise UdaError("缺少 UDA_API_TOKEN（UDA 订阅源批次消费未配置）")
    if not settings.uda_api_base.startswith("https://"):
        raise UdaError("请配置 HTTPS 地址 UDA_API_BASE")
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        f"{settings.uda_api_base.rstrip('/')}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with _opener().open(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:400].decode("utf-8", errors="replace")
        raise UdaError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc
    except OSError as exc:
        raise UdaError(f"{method} {path} 请求失败: {exc}") from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise UdaError(f"{method} {path} 返回非 JSON: {body[:200]!r}") from exc


def list_sources(settings: Settings) -> list[dict[str, Any]]:
    data = api_request(settings, "GET", "/api/subscription-sources")
    items = data.get("items") if isinstance(data, dict) else None
    out: list[dict[str, Any]] = []
    prefix = settings.uda_subscription_prefix
    for source in items or []:
        if source.get("platform") != PLATFORM:
            continue
        if prefix and not str(source.get("source_id") or "").startswith(prefix):
            continue
        out.append(source)
    return out


def list_batches(settings: Settings, source_id: str) -> list[dict[str, Any]]:
    """All batches for a source (the service paginates at 50 by default)."""
    page, offset, out = 200, 0, []
    base = f"/api/subscription-sources/{quote(source_id, safe='')}/batches"
    while True:
        data = api_request(settings, "GET", f"{base}?limit={page}&offset={offset}")
        items = (data.get("items") if isinstance(data, dict) else None) or []
        out.extend(items)
        if len(items) < page or offset >= 2000:
            return out
        offset += page


def ack_batch(settings: Settings, source_id: str, batch: dict[str, Any]) -> dict[str, Any]:
    return api_request(
        settings,
        "POST",
        f"/api/subscription-sources/{quote(source_id, safe='')}/batches/"
        f"{quote(str(batch['batch_id']), safe='')}/ack",
        payload={"record_count": int(batch["record_count"]), "checksum": str(batch["checksum"])},
    )


def replay_batch(settings: Settings, source_id: str, batch_id: str, reason: str) -> None:
    api_request(
        settings,
        "POST",
        f"/api/subscription-sources/{quote(source_id, safe='')}/batches/"
        f"{quote(batch_id, safe='')}/replay",
        payload={"reason": reason[:512]},
    )


def discard_batch(settings: Settings, source_id: str, batch_id: str, reason: str) -> None:
    api_request(
        settings,
        "POST",
        f"/api/subscription-sources/{quote(source_id, safe='')}/batches/"
        f"{quote(batch_id, safe='')}/discard",
        payload={"reason": reason[:512]},
    )


# --- OBS (S3 SigV4 GET) ---------------------------------------------------


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def sigv4_headers(
    method: str,
    url: str,
    *,
    access_key: str,
    secret_key: str,
    region: str,
    service: str = "s3",
    now: datetime | None = None,
    payload_hash: str = EMPTY_SHA256,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, str]:
    parsed = urlsplit(url)
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    date = stamp[:8]
    headers = {
        "host": parsed.netloc,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": stamp,
    }
    for name, value in (extra_headers or {}).items():
        headers[name.strip().lower()] = str(value).strip()
    signed_headers = ";".join(sorted(headers))
    canonical_headers = "".join(f"{key}:{headers[key]}\n" for key in sorted(headers))
    canonical_request = "\n".join(
        [method.upper(), parsed.path or "/", parsed.query, canonical_headers, signed_headers, payload_hash]
    )
    scope = f"{date}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            stamp,
            scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    k_date = _sign(("AWS4" + secret_key).encode("utf-8"), date)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, service)
    k_signing = _sign(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    out = dict(headers)
    out["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return out


def object_url(settings: Settings, key: str) -> str:
    endpoint = settings.obs_endpoint.rstrip("/")
    if not endpoint:
        endpoint = f"https://obs.{settings.obs_region}.myhuaweicloud.com"
    return f"{endpoint}/{settings.uda_batch_bucket}/{quote(key.lstrip('/'), safe='/')}"


_POD_IDENTITY_URI_ENV = "HC_CONTAINER_CREDENTIALS_FULL_URI"
_POD_IDENTITY_TOKEN_ENV = "HC_CONTAINER_AUTHORIZATION_TOKEN_FILE"
_POD_IDENTITY_TTL_MARGIN = 300
_pod_identity_cache: dict[str, tuple[str, str, str, float]] = {}


def _parse_expiry(value: Any) -> float:
    text = str(value or "").strip()
    if not text:
        return datetime.now(timezone.utc).timestamp() + 3600
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return datetime.now(timezone.utc).timestamp() + 3600


def pod_identity_credentials() -> tuple[str, str, str] | None:
    """CCE Pod Identity temporary credentials; None when not injected."""
    import os

    uri = os.environ.get(_POD_IDENTITY_URI_ENV, "").strip()
    token_file = os.environ.get(_POD_IDENTITY_TOKEN_ENV, "").strip()
    if not uri or not token_file:
        return None
    cached = _pod_identity_cache.get("cred")
    now = datetime.now(timezone.utc).timestamp()
    if cached and cached[3] - _POD_IDENTITY_TTL_MARGIN > now:
        return cached[0], cached[1], cached[2]
    try:
        token = Path(token_file).read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise UdaError(f"读取 Pod Identity token 失败: {exc}") from exc
    request = urllib.request.Request(
        uri,
        data=b"{}",
        method="POST",
        headers={"Authorization": token, "Content-Type": "application/json"},
    )
    try:
        with _opener().open(request, timeout=10) as response:
            payload = json.loads(response.read())
    except (OSError, ValueError) as exc:
        raise UdaError(f"获取 Pod Identity 临时凭证失败: {exc}") from exc
    data = payload.get("credential") or payload.get("credentials") or payload
    if not isinstance(data, dict):
        raise UdaError("Pod Identity 返回格式无法解析")
    access = data.get("access") or data.get("accessKeyId") or data.get("access_key_id")
    secret = data.get("secret") or data.get("secretAccessKey") or data.get("secret_access_key")
    security_token = (
        data.get("securitytoken") or data.get("securityToken") or data.get("security_token")
    )
    if not access or not secret or not security_token:
        raise UdaError("Pod Identity 返回缺少 access/secret/securitytoken")
    expires = _parse_expiry(data.get("expires_at") or data.get("expiration"))
    _pod_identity_cache["cred"] = (str(access), str(secret), str(security_token), expires)
    return str(access), str(secret), str(security_token)


def object_credentials(settings: Settings) -> tuple[str, str, str | None]:
    access = settings.obs_access_key_id.strip()
    secret = settings.obs_secret_access_key.strip()
    if access and secret:
        return access, secret, settings.obs_security_token.strip() or None
    pod = pod_identity_credentials()
    if pod:
        return pod
    raise UdaError(
        "缺少 OBS 凭证：配置 OBS_ACCESS_KEY_ID/OBS_SECRET_ACCESS_KEY，"
        "或把 Pod 绑定到开通 OBS 只读权限的 ServiceAccount（注入 HC_CONTAINER_*）"
    )


def fetch_object(settings: Settings, key: str, *, timeout: float = 120.0) -> bytes:
    access, secret, security_token = object_credentials(settings)
    region = settings.obs_region.strip() or "cn-north-4"
    url = object_url(settings, key)
    extra = {"x-amz-security-token": security_token} if security_token else None
    headers = sigv4_headers(
        "GET", url, access_key=access, secret_key=secret, region=region, extra_headers=extra
    )
    request_headers = {
        "Host": headers["host"],
        "x-amz-content-sha256": headers["x-amz-content-sha256"],
        "x-amz-date": headers["x-amz-date"],
        "Authorization": headers["Authorization"],
    }
    if security_token:
        request_headers["x-amz-security-token"] = security_token
    request = urllib.request.Request(url, headers=request_headers, method="GET")
    last: Exception | None = None
    for _attempt in range(2):
        try:
            with _opener().open(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404):
                raise UdaError(f"OBS GET {key} -> HTTP {exc.code}") from exc
            last = exc
        except OSError as exc:
            last = exc
    raise UdaError(f"OBS GET {key} 失败: {last}")


def batch_object_key(batch: dict[str, Any]) -> str:
    path = str(batch.get("object_path") or "").strip().lstrip("/")
    if not path:
        raise UdaError(f"批次 {batch.get('batch_id')} 缺少 object_path")
    return path if path.lower().endswith(".jsonl") else f"{path}/records.jsonl"


def parse_jsonl(payload: bytes) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    for line in payload.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except ValueError as exc:
            raise UdaError(f"records.jsonl 第 {len(rows) + 1} 行不是 JSON: {exc}") from exc
        if isinstance(value, dict):
            rows.append(value)
    return rows, hashlib.sha256(payload).hexdigest()


# --- record mapping -------------------------------------------------------


def _first(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def _nested(row: dict[str, Any], *paths: tuple[str, ...]) -> Any:
    for path in paths:
        value: Any = row
        for key in path:
            if not isinstance(value, dict):
                value = None
                break
            value = value.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def _int(value: Any) -> int:
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value or "").strip()
    if not text:
        return 0
    match = re.match(r"^(\d+(?:\.\d+)?)\s*([万wWkK]?)$", text)
    if not match:
        digits = re.sub(r"[^\d]", "", text)
        return int(digits) if digits else 0
    number = float(match.group(1))
    unit = match.group(2).lower()
    if unit in {"万", "w"}:
        number *= 10000
    elif unit == "k":
        number *= 1000
    return int(number)


def _iso_time(value: Any) -> str:
    if isinstance(value, (int, float)):
        number = float(value)
        return datetime.fromtimestamp(number / (1000 if number > 10**11 else 1), timezone.utc).isoformat()
    return str(value or "").strip()


def note_id_of(row: dict[str, Any], url: str = "") -> str:
    raw = str(_first(row, "content_id", "note_id", "noteId", "id") or "").strip()
    if re.fullmatch(r"[0-9a-fA-F]{24}", raw):
        return raw.lower()
    match = NOTE_URL_RE.search(str(_first(row, "url", "note_url", "link") or url))
    return match.group(1).lower() if match else ""


def note_url(note_id: str) -> str:
    return f"https://www.xiaohongshu.com/explore/{note_id}"


def row_to_item(row: dict[str, Any], source: dict[str, Any]) -> RawItem | None:
    """UDA record → RawItem (field aliases tolerated, like the production mapper)."""
    url_hint = str(_first(row, "canonical_url", "url", "note_url", "link") or "")
    note_id = note_id_of(row, url_hint)
    if not note_id:
        return None
    text = str(_first(row, "body_text", "text", "desc", "content", "body") or "").strip()
    title = str(_first(row, "title", "display_title") or "").strip()
    if not title:
        title = (text.splitlines()[0] if text else "").strip()[:40]
    if not title and not text:
        return None
    published = _iso_time(
        _first(row, "published_at", "published", "create_time", "time", "created_at")
    )
    if not published:
        return None

    author = _first(row, "author", "user", "profile") or {}
    if not isinstance(author, dict):
        author = {}
    nickname = str(
        _first(row, "account_name", "author_name", "nickname")
        or _first(author, "nickname", "nickName", "name")
        or source.get("display_name")
        or ""
    ).strip()

    tags = _first(row, "tags", "topics", "tag_list", "tagList") or []
    tag_names = [
        str(tag.get("name") if isinstance(tag, dict) else tag)
        for tag in (tags if isinstance(tags, list) else [])
        if (tag.get("name") if isinstance(tag, dict) else tag)
    ]
    summary = text or title
    if tag_names:
        summary += "\n\n话题：" + "、".join(tag_names)

    metrics_raw = _first(row, "metrics", "public_metrics", "statistics", "interact_info", "interactInfo") or {}
    if not isinstance(metrics_raw, dict):
        metrics_raw = {}

    def metric(*keys: str) -> int | None:
        value = _first(metrics_raw, *keys)
        return _int(value) if value is not None and re.search(r"\d", str(value)) else None

    note_type = str(_first(row, "content_type", "note_type", "type") or "normal").lower()
    media_assets = _first(row, "media_assets", "attachments") or {}
    images = _first(row, "images", "image_list", "imageList") or _nested(media_assets, ("images",)) or []
    image_urls: list[str] = []
    for image in images if isinstance(images, list) else []:
        if isinstance(image, str):
            image_urls.append(image)
        elif isinstance(image, dict):
            url = _first(image, "url_default", "urlDefault", "url")
            if url:
                image_urls.append(str(url))
    # UDA 真实 schema：media 是 [{url, media_type: image|video, order, ...}]
    videos: list[dict[str, Any]] = []
    assets = row.get("media")
    ordered = [item for item in assets if isinstance(item, dict)] if isinstance(assets, list) else []
    for item in sorted(ordered, key=lambda asset: _int(asset.get("order"))):
        url = str(_first(item, "playbackUrl", "playback_url", "url") or "")
        if not url:
            continue
        kind = str(item.get("media_type") or "").lower()
        if kind == "video" or url.lower().split("?")[0].endswith((".mp4", ".m3u8")):
            videos.append({
                "id": note_id,
                "platform": PLATFORM,
                "url": url,
                "thumbnailUrl": _first(item, "thumbnail_url", "thumbnailUrl", "cover_url") or "",
                "durationSec": _int(_first(item, "duration_seconds", "durationSec"))
                or _int(item.get("duration_ms")) // 1000,
            })
        elif kind == "image" or not kind:
            image_urls.append(url)
    if isinstance(media_assets, dict) and isinstance(media_assets.get("videos"), list):
        videos = videos or media_assets["videos"]
    cover = str(
        _first(row, "cover_image_url", "cover_url", "image_url")
        or _nested(row, ("cover", "url_default"), ("cover", "urlDefault"), ("cover", "url"))
        or (row.get("cover") if isinstance(row.get("cover"), str) else "")
        or (image_urls[0] if image_urls else "")
    )
    if not videos and note_type in {"video", "视频"}:
        videos = [{"id": note_id, "platform": PLATFORM, "url": note_url(note_id),
                   "thumbnailUrl": cover, "durationSec": _int(_first(row, "duration"))}]

    return RawItem(
        title=title or text[:40],
        url=note_url(note_id),
        summary=summary,
        published=published,
        content_type="article",
        guid=f"xhs:{note_id}",
        extra={
            "platform": "xhs",
            "note_id": note_id,
            "author": nickname,
            "note_type": note_type,
            "caption": text or title,
            "note_media": {"images": list(dict.fromkeys(image_urls or ([cover] if cover else [])))[:18],
                           "videos": videos},
            "likes": metric("likes", "liked_count", "likedCount", "like_count"),
            "collects": metric("collects", "collected_count", "collectedCount", "favorites"),
            "comments": metric("comments", "comment_count", "commentCount"),
            "shares": metric("shares", "share_count", "shareCount"),
            "views": metric("views", "view_count", "play_count"),
            "tags": tag_names,
        },
    )


# --- ingest ---------------------------------------------------------------


def ensure_source(db: Database, uda_source: dict[str, Any]) -> dict[str, Any]:
    """Make the UDA account a normal row in ``sources`` before storing notes."""
    source_id = str(uda_source.get("source_id") or "").strip()
    if not source_id:
        raise UdaError("UDA 源缺少 source_id")
    name = str(
        uda_source.get("name")
        or uda_source.get("display_name")
        or f"小红书 · {source_id}"
    ).strip()
    profile = str(uda_source.get("profile_url") or "https://www.xiaohongshu.com/").strip()
    config = {
        "content_type": "article",
        "platform": "xhs",
        "max_items": 30,
        "cadence": "每日",
        "cadence_minutes": 1440,
        "uda_source_id": source_id,
        "logo": _DEFAULT_LOGO,
    }
    now = now_ms()
    existing = db.query_one("SELECT source_id FROM sources WHERE source_id=?", (source_id,))
    if existing:
        db.update(
            "sources",
            {"source_id": source_id},
            {
                "name": name,
                "url": profile,
                "config": json.dumps(config, ensure_ascii=False),
                "updated_at": now,
            },
        )
    else:
        db.insert(
            "sources",
            {
                "source_id": source_id,
                "name": name,
                "type": "uda_xhs",
                "url": profile,
                "tier": "community",
                "enabled": 1,
                "license": "terms-review-required",
                "notes": "UDA 订阅源批次 · 小红书；正文与视图由本机 reader 生成。",
                "config": json.dumps(config, ensure_ascii=False),
                "last_fetched_at": 0,
                "last_status": "",
                "last_error": "",
                "created_at": now,
                "updated_at": now,
            },
        )
    return {
        "source_id": source_id,
        "name": name,
        "type": "uda_xhs",
        "url": profile,
        "tier": "community",
        "config": config,
    }


def process_batch(
    db: Database,
    settings: Settings,
    source: dict[str, Any],
    batch: dict[str, Any],
) -> dict[str, Any]:
    source_id = str(source["source_id"])
    batch_id = str(batch.get("batch_id") or "")
    result: dict[str, Any] = {"batch_id": batch_id, "new": 0, "duplicate": 0, "skipped": 0}
    payload = fetch_object(settings, batch_object_key(batch))
    rows, digest = parse_jsonl(payload)
    expected_count = int(batch.get("record_count") or 0)
    expected_digest = str(batch.get("checksum") or "")
    problems: list[str] = []
    if len(rows) != expected_count:
        problems.append(f"条数 {len(rows)} != 登记 {expected_count}")
    if expected_digest and digest != expected_digest:
        problems.append(f"sha256 {digest[:12]}… != 登记 {expected_digest[:12]}…")
    fallback = False
    if problems:
        count_ok = len(rows) == expected_count
        if settings.uda_checksum_fallback and count_ok and expected_digest:
            # UDA sometimes registers a wrong checksum for an intact object.
            fallback = True
            log.warning("[%s] 批次 %s checksum 不符但条数一致，按 UDA_CHECKSUM_FALLBACK 入库后丢弃", source_id, batch_id)
        else:
            reason = "；".join(problems)
            log.error("[%s] 批次 %s 校验失败: %s", source_id, batch_id, reason)
            replay_batch(settings, source_id, batch_id, f"D1 校验失败：{reason}")
            result["status"] = "rejected"
            result["error"] = reason
            return result

    for row in rows:
        item = row_to_item(row, source)
        if item is None:
            result["skipped"] += 1
            continue
        outcome = store_item(db, source, item, settings)
        if outcome == "new":
            result["new"] += 1
        elif outcome == "duplicate":
            result["duplicate"] += 1
        else:
            result["skipped"] += 1

    if fallback:
        discard_batch(settings, source_id, batch_id, "checksum fallback: count matched, ingested")
        result["checksum_fallback"] = True
    else:
        ack = ack_batch(settings, source_id, batch)
        result["acked"] = not bool(ack.get("error")) if isinstance(ack, dict) else True
    db.update(
        "sources",
        {"source_id": source_id},
        {"last_fetched_at": now_ms(), "last_status": "ok", "last_error": "", "updated_at": now_ms()},
    )
    result["status"] = "ok"
    return result


def ingest_uda_xhs(db: Database, settings: Settings) -> dict[str, Any]:
    """Consume every pending 小红书 batch from UDA. Never raises into the pipeline."""
    if not settings.uda_api_token:
        return {"enabled": False, "reason": "UDA_API_TOKEN 未配置"}
    stats: dict[str, Any] = {
        "enabled": True,
        "sources": 0,
        "batches": 0,
        "acked": 0,
        "failed": 0,
        "new": 0,
        "duplicate": 0,
        "skipped": 0,
    }
    try:
        sources = list_sources(settings)
    except UdaError as exc:
        log.warning("UDA 源列表获取失败: %s", exc)
        stats["error"] = str(exc)
        return stats
    stats["sources"] = len(sources)
    for uda_source in sources:
        source_id = str(uda_source.get("source_id") or "")
        if str(uda_source.get("definition_status") or "active") != "active":
            log.info("[%s] 定义状态非 active，跳过其待交付批次", source_id)
            continue
        try:
            source = ensure_source(db, uda_source)
            batches = [
                batch
                for batch in list_batches(settings, source_id)
                if str(batch.get("state")) in PENDING_STATES
            ]
        except UdaError as exc:
            log.warning("[%s] 待交付批次获取失败: %s", source_id, exc)
            stats["failed"] += 1
            continue
        for batch in batches:
            stats["batches"] += 1
            try:
                result = process_batch(db, settings, source, batch)
            except (UdaError, OSError) as exc:
                log.warning("[%s] 批次 %s 处理失败: %s", source_id, batch.get("batch_id"), exc)
                db.update(
                    "sources",
                    {"source_id": source_id},
                    {"last_status": "error", "last_error": str(exc)[:1000], "updated_at": now_ms()},
                )
                stats["failed"] += 1
                continue
            if result.get("status") == "rejected":
                stats["failed"] += 1
                continue
            stats["new"] += result["new"]
            stats["duplicate"] += result["duplicate"]
            stats["skipped"] += result["skipped"]
            if result.get("acked") or result.get("checksum_fallback"):
                stats["acked"] += 1
            log.info(
                "[%s] 批次 %s: %s new, %s duplicate",
                source_id,
                result["batch_id"],
                result["new"],
                result["duplicate"],
            )
    return stats
