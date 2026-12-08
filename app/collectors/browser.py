"""Playwright-rendered list pages.

Used for sources whose list is rendered client-side (``render_list`` in the
production config). Playwright is an optional extra: if it is not installed or
the browser cannot start, the collector falls back to the raw HTML response
(`fallback_direct`, default true) so SSR pages still work.

The rendered/fallback HTML is parsed with the same conservative anchor rules as
the direct HTML collector: same host, path allow/deny, navigation labels and
assets excluded, title/summary/date only.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..config import Settings
from ..fetch import FetchError, safe_get, validate_url
from ..util import strip_html, truncate
from . import CollectorError, RawItem, clean_items

log = logging.getLogger("collector.browser")

_NAV = re.compile(
    r"^(read more|learn more|home|blog|news|newsroom|research|policy|products?|company|"
    r"about|careers?|contact|privacy|terms|sign in|log ?in|subscribe|share|menu|docs|"
    r"pricing|download|support|next|previous|prev|overview|sitemap|search|login|footer)$",
    re.I,
)
_SOCIAL = re.compile(
    r"(twitter\.com|x\.com|linkedin\.com|facebook\.com|youtube\.com|instagram\.com|"
    r"mailto:|tel:|/static/|/_next/|/(?:assets|images|img)/|"
    r"\.(?:pdf|zip|jpg|jpeg|png|gif|svg|webp|mp4|css|js|woff2?|ttf|ico|map)(?:\?|$))",
    re.I,
)
_DATE = re.compile(
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+"
    r"\d{1,2}(?:st|nd|rd|th)?,?\s+20\d{2}"
    r"|20\d{2}\s*[-/年.]\s*\d{1,2}\s*[-/月.]\s*\d{1,2}\s*日?"
    r"|\d{4}-\d{2}-\d{2}",
    re.I,
)
_DEFAULT_PATH_EXCLUDE = re.compile(
    r"/(?:footer|utils|login|search|cdn-cgi|_upload/tpl|_next/static|static/media|"
    r"wp-admin|wp-includes|assets/|fonts?/)|"
    r"\.(?:css|js|woff2?|ttf|ico|map|svg|png|jpe?g|gif|webp)$",
    re.I,
)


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
    return any((re.search(pattern, path_l, re.I) if _is_regex(pattern) else pattern.lower() in path_l)
               for pattern in includes)


def _is_regex(pattern: str) -> bool:
    try:
        re.compile(pattern)
        return True
    except re.error:
        return False


def parse_rendered_items(html: str, base_url: str, config: dict[str, Any]) -> list[RawItem]:
    source_host = _host(base_url)
    allowed_hosts = {re.sub(r"^www\.", "", host.lower()) for host in _as_list(config.get("link_host"))} or {source_host}
    max_items = max(1, min(int(config.get("max_items", 20) or 20), 100))
    content_type = config.get("content_type", "article")
    soup = BeautifulSoup(html or "", "html.parser")
    items: list[RawItem] = []
    seen: set[str] = set()
    for anchor in soup.select("a[href]"):
        href = (anchor.get("href") or "").strip()
        if not href or href.startswith("#"):
            continue
        url = urljoin(base_url, href).split("#", 1)[0]
        if _host(url) not in allowed_hosts or _SOCIAL.search(url):
            continue
        path = _path(url)
        if not path or path.rstrip("/") == _path(base_url).rstrip("/"):
            continue
        if not _path_allowed(path, config):
            continue
        title = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True)).strip()
        # Luminance puts the date inside the anchor text: "Nov 24, 2026 Title".
        date_match = _DATE.search(title)
        published = date_match.group(0) if date_match else ""
        if date_match:
            title = title.replace(date_match.group(0), "", 1).strip(" -–—|:：")
        if "→" in title:
            title = title.split("→", 1)[0].strip()
        if len(title) < 8 or _NAV.match(title):
            continue
        if url in seen:
            continue
        seen.add(url)
        parent = anchor.find_parent(["article", "li", "div", "section"])
        card_text = re.sub(r"\s+", " ", parent.get_text(" ", strip=True)) if parent else title
        if not published:
            parent_date = _DATE.search(card_text)
            published = parent_date.group(0) if parent_date else ""
        summary = card_text.replace(title, "", 1)
        if published:
            summary = summary.replace(published, "", 1)
        summary = strip_html(summary).strip(" -–—|:：")
        items.append(
            RawItem(
                title=truncate(title, 200),
                url=url,
                summary=truncate(summary, 400),
                published=published,
                content_type=content_type,
            )
        )
        if len(items) >= max_items:
            break
    return items


def _render_html(url: str, settings: Settings) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise CollectorError(
            "browser_missing: install the optional browser extra: pip install -e '.[browser]' && playwright install chromium"
        ) from exc
    try:
        with sync_playwright() as pw:
            kwargs = {"headless": settings.browser_headless}
            if settings.browser_executable_path:
                kwargs["executable_path"] = settings.browser_executable_path
            browser = pw.chromium.launch(**kwargs)
            page = browser.new_page()

            def guard(route, request):
                if request.url.startswith(("http://", "https://")):
                    try:
                        validate_url(request.url, allowed_ports=settings.fetch_allowed_ports)
                    except FetchError:
                        route.abort()
                        return
                route.continue_()

            page.route("**/*", guard)
            page.goto(url, wait_until="domcontentloaded", timeout=settings.browser_timeout_ms)
            page.wait_for_timeout(settings.browser_wait_ms)
            html = page.content()
            browser.close()
            return html
    except CollectorError:
        raise
    except Exception as exc:  # noqa: BLE001 - browser failures fall back to raw HTML
        raise CollectorError(f"browser_failed: {exc}") from exc


def _fallback_html(url: str, settings: Settings) -> str:
    try:
        result = safe_get(url, settings=settings, accept="text/html")
    except FetchError as exc:
        raise CollectorError(f"browser_fallback: {exc}") from exc
    if result.status >= 400:
        raise CollectorError(f"browser_fallback: HTTP {result.status}")
    return result.text


def collect_browser(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    url = str(source.get("url") or "")
    config = dict(source.get("config") or {})
    try:
        validate_url(url, allowed_ports=settings.fetch_allowed_ports)
    except FetchError as exc:
        raise CollectorError(f"browser_target: {exc}") from exc

    html = ""
    try:
        html = _render_html(url, settings)
    except CollectorError as exc:
        if config.get("fallback_direct", True):
            log.warning("browser render failed for %s (%s); falling back to raw HTML", url, exc)
            html = _fallback_html(url, settings)
        else:
            raise
    items = parse_rendered_items(html, url, config)
    if not items:
        raise CollectorError(
            "browser_no_links: rendered page produced no article links; add link_path_include or a site parser"
        )
    return clean_items(items, int(config.get("max_items", 20) or 20))
