"""Jina Reader collector for list pages that need JS / anti-bot handling.

Jina Reader (``https://r.jina.ai/<url>``) returns a markdown rendering of the
page. We extract same-site article links from that markdown; we do not fetch or
store full article text.

The source URL is still validated as a public URL before it is handed to Jina,
so private/internal addresses cannot be smuggled through the reader.

`JINA_API_KEY` is optional. Without it Jina uses its anonymous quota, which is
rate-limited; 401/429 errors are reported with an actionable message.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

from ..config import Settings
from ..fetch import FetchError, validate_url
from ..util import strip_html, truncate
from . import CollectorError, RawItem, clean_items

_LINK_RE = re.compile(r"\[([^\]]*?)\]\((https?://[^\s)]+)\)")
_IMG_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\]]*?)\]\([^)]*\)")
_SOCIAL = re.compile(
    r"(twitter\.com|x\.com|linkedin\.com|facebook\.com|youtube\.com|instagram\.com|"
    r"mailto:|tel:|/static/|/_next/|/(?:assets|images|img)/|"
    r"\.(?:pdf|zip|jpg|jpeg|png|gif|svg|webp|mp4|css|js|woff2?|ttf|ico|map)(?:\?|$))",
    re.I,
)
_NAV = re.compile(
    r"^(read more|learn more|home|blog|news|newsroom|research|policy|products?|company|"
    r"about|careers?|contact|privacy|terms|sign in|log ?in|subscribe|share|menu|docs|"
    r"pricing|download|support|next|previous|prev|overview|sitemap|search|login|footer)$",
    re.I,
)
_DEFAULT_PATH_EXCLUDE = re.compile(
    r"/(?:footer|utils|login|search|cdn-cgi|_upload/tpl|_next/static|static/media|"
    r"wp-admin|wp-includes|assets/|fonts?/)|"
    r"\.(?:css|js|woff2?|ttf|ico|map|svg|png|jpe?g|gif|webp)$",
    re.I,
)
_DATE_RE = re.compile(
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+"
    r"\d{1,2}(?:st|nd|rd|th)?,?\s+20\d{2}"
    r"|20\d{2}\s*[-/年.]\s*\d{1,2}\s*[-/月.]\s*\d{1,2}\s*日?"
    r"|\d{4}-\d{2}-\d{2}",
    re.I,
)
_MAX_MARKDOWN = 4 * 1024 * 1024


def _as_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [part.strip() for part in re.split(r"[,|，、;\s]+", raw) if part.strip()]
    if isinstance(raw, (list, tuple)):
        return [str(item).strip() for item in raw if str(item).strip()]
    return []


def _host(url: str) -> str:
    match = re.match(r"^https?://([^/?#]+)", str(url or ""), re.I)
    return re.sub(r"^www\.", "", match.group(1), flags=re.I).lower() if match else ""


def _path(url: str) -> str:
    match = re.match(r"^https?://[^/?#]+([^?#]*)", str(url or ""), re.I)
    return re.sub(r"/+$", "", match.group(1) if match else "")


def _path_allowed(path: str, config: dict[str, Any]) -> bool:
    path_l = (path or "").lower()
    if _DEFAULT_PATH_EXCLUDE.search(path_l):
        return False
    for pattern in _as_list(config.get("link_path_exclude")):
        try:
            if re.search(pattern, path_l, re.I):
                return False
        except re.error:
            if pattern.lower() in path_l:
                return False
    includes = _as_list(config.get("link_path_include"))
    if not includes:
        return True
    for pattern in includes:
        try:
            if re.search(pattern, path_l, re.I):
                return True
        except re.error:
            if pattern.lower() in path_l:
                return True
    return False


def _depth_ok(path: str, config: dict[str, Any], list_path: str) -> bool:
    includes = _as_list(config.get("link_path_include"))
    if includes:
        return True
    prefix = list_path.rstrip("/")
    if re.search(r"\.(?:html?)$", prefix, re.I):
        prefix = re.sub(r"\.(?:html?)$", "", prefix, flags=re.I)
    if len(prefix) > 1:
        return (path + "/").startswith(prefix + "/") and path != prefix
    segments = [part for part in path.split("/") if part]
    return len(segments) >= 2 or bool(re.search(r"\d", path))


def _summary_after(markdown: str, start: int, end: int, next_start: int | None) -> str:
    tail = markdown[end: next_start if next_start is not None else end + 500]
    lines: list[str] = []
    for line in tail.splitlines():
        line = line.strip()
        if not line:
            if lines:
                break
            continue
        if line.startswith("#") or _LINK_RE.match(line):
            break
        line = _IMG_RE.sub("", line)
        line = _MD_LINK_RE.sub(r"\1", line)
        line = re.sub(r"[*_`>#]+", "", line)
        lines.append(strip_html(line))
        if sum(len(item) for item in lines) > 320:
            break
    return truncate(" ".join(lines), 320)


def _published_date(text: str) -> str:
    match = _DATE_RE.search(text or "")
    return match.group(0) if match else ""


def parse_jina_links(markdown: str, endpoint: str, config: dict[str, Any]) -> list[RawItem]:
    source_host = _host(endpoint)
    list_path = _path(endpoint)
    allowed_hosts = {re.sub(r"^www\.", "", host.strip().lower()) for host in _as_list(config.get("link_host"))} or {source_host}
    max_items = max(1, min(int(config.get("max_items", 30) or 30), 100))
    title_filter = config.get("title_exclude_regex")
    try:
        title_re = re.compile(title_filter, re.I) if title_filter else None
    except re.error:
        title_re = None

    text = _IMG_RE.sub("", markdown or "")
    hits: list[tuple[re.Match[str], str, str]] = []
    seen: set[str] = set()
    for match in _LINK_RE.finditer(text):
        title = re.sub(r"\s+", " ", match.group(1) or "").strip()
        url = re.sub(r"[).,]+$", "", match.group(2).strip())
        if len(title) < 6 or _NAV.match(title):
            continue
        if title_re and title_re.search(title):
            continue
        if _SOCIAL.search(url):
            continue
        host = _host(url)
        if host not in allowed_hosts:
            continue
        path = _path(url)
        if not path or url.rstrip("/") == endpoint.rstrip("/"):
            continue
        if not _path_allowed(path, config) or not _depth_ok(path, config, list_path):
            continue
        key = url.split("#", 1)[0]
        if key in seen:
            continue
        seen.add(key)
        hits.append((match, key, title))

    items: list[RawItem] = []
    for index, (match, url, title) in enumerate(hits):
        next_start = hits[index + 1][0].start() if index + 1 < len(hits) else None
        summary = _summary_after(text, match.start(), match.end(), next_start)
        published = _published_date(url) or _published_date(summary)
        items.append(
            RawItem(
                title=title[:300],
                url=url,
                summary=summary,
                published=published,
                content_type=str(config.get("content_type") or "article"),
            )
        )
    if any(item.published for item in items):
        items.sort(key=lambda item: _date_key(item.published), reverse=True)
    return items[:max_items]


def _date_key(value: Any) -> int:
    if not value:
        return 0
    text = str(value)
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y年%m月%d日"):
        try:
            return int(datetime.strptime(text[:10], fmt).replace(tzinfo=timezone.utc).timestamp() * 1000)
        except ValueError:
            continue
    try:
        from dateutil import parser as date_parser

        dt = date_parser.parse(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except (ValueError, OverflowError, TypeError):
        return 0


def _jina_get(url: str, settings: Settings) -> str:
    try:
        validate_url(url, allowed_ports=settings.fetch_allowed_ports)
    except FetchError as exc:
        raise CollectorError(f"jina_target: {exc}") from exc

    base = settings.jina_base_url.rstrip("/")
    headers = {
        "Accept": "text/plain",
        "User-Agent": settings.fetch_user_agent,
        "x-engine": "browser",
        "x-timeout": "20",
        "x-with-links-summary": "true",
        "x-respond-with": "markdown",
    }
    if settings.jina_api_key:
        headers["Authorization"] = f"Bearer {settings.jina_api_key}"
    request = urllib.request.Request(f"{base}/{url}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=settings.jina_timeout) as response:
            body = response.read(_MAX_MARKDOWN + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise CollectorError(
                "jina_auth: Jina rejected the request; set JINA_API_KEY (anonymous quota may be exhausted)"
            ) from exc
        if exc.code == 429:
            raise CollectorError("jina_rate_limit: Jina rate limit; set JINA_API_KEY and retry") from exc
        raise CollectorError(f"jina_http: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        text = str(exc)
        hint = " (check DNS/proxy for JINA_BASE_URL)" if "certificate" in text.lower() else ""
        raise CollectorError(f"jina_network: {exc}{hint}") from exc
    if len(body) > _MAX_MARKDOWN:
        raise CollectorError(f"jina_too_large: response exceeds {_MAX_MARKDOWN} bytes")
    if not body:
        raise CollectorError("jina_empty: Jina returned an empty page")
    return body.decode("utf-8", errors="replace")


def collect_jina(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    url = str(source.get("url") or "")
    config = dict(source.get("config") or {})
    markdown = _jina_get(url, settings)
    items = parse_jina_links(markdown, url, config)
    if not items:
        raise CollectorError(
            "jina_no_links: Jina rendered the page but no article links passed the filters; "
            "add link_path_include or use a site-specific parser"
        )
    return clean_items(items, int(config.get("max_items", 30) or 30))
