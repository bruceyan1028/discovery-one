"""HTML list collector: explicit CSS selectors plus a few site parsers.

The selectors come from the onboarding agent after the user reviews a trial
run. There is no generic scraping: if a page cannot be described by selectors
or a known site parser, it is not supported.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..config import Settings
from ..fetch import FetchError, safe_get
from ..util import strip_html
from . import CollectorError, RawItem, clean_items

# Zhipu's research page is a Next.js SPA: research cards live in the
# serialized `blogsItems` payload, not in visible anchors. Keep the same
# structure the production parser reads.
_ZHIPU_SERIALIZED = re.compile(
    r'''\\?"id\\?"\s*:\s*(\d+)\s*,\\?"title_zh\\?"\s*:\s*\\?"([^"\\]+)\\?"\s*,'''
    r'''\\?"title_en\\?"\s*:\s*(?:null|\\?"[^"\\]*\\?")\s*,\\?"createAt\\?"\s*:\s*\\?"([^"\\]+)''',
    re.I,
)
_ZHIPU_ANCHOR = re.compile(
    r"""<a\b[^>]*\bhref=["']([^"']*/(?:zh|en)/(?:news|research)/\d+)["'][^>]*>(.*?)</a>""",
    re.I | re.S,
)


def _zhipu_items(html: str, base_url: str, config: dict[str, Any], *, news: bool = False) -> list[RawItem]:
    content_type = config.get("content_type", "article")
    max_items = max(1, min(int(config.get("max_items", 30) or 30), 100))
    items: list[RawItem] = []
    seen: set[str] = set()

    for item_id, raw_title, created in _ZHIPU_SERIALIZED.findall(html or ""):
        title = strip_html(raw_title).strip()
        if not title:
            continue
        url = urljoin(base_url, f"/zh/{'news' if news else 'research'}/{item_id}")
        if url in seen:
            continue
        seen.add(url)
        items.append(
            RawItem(
                title=title,
                url=url,
                published=created,
                content_type=content_type,
            )
        )

    # Research cards also appear in footer navigation as visible anchors; the
    # serialized payload is the reliable source. Only news pages use anchors.
    if news:
        for href, inner in _ZHIPU_ANCHOR.findall(html or ""):
            url = urljoin(base_url, href).split("#", 1)[0]
            title = strip_html(inner).strip()
            if not title or url in seen:
                continue
            if "/news/" not in url:
                continue
            seen.add(url)
            items.append(RawItem(title=title, url=url, content_type=content_type))

    if any(item.published for item in items):
        items.sort(key=lambda item: str(item.published or ""), reverse=True)
    return items[:max_items]


_DATE_LEAD = re.compile(
    r"^(?:\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|[A-Z][a-z]{2,8}\.?\s+\d{1,2},\s*\d{4})\s*[·|–—-]?\s*"
)
_DATE_TAIL = re.compile(
    r"\s*[·|–—-]?\s*(?P<date>\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|"
    r"[A-Z][a-z]{2,8}\.?\s+\d{1,2},\s*\d{4})"
    r"(?:\s+\d+\s*(?:min|minute)s?\s*read)?\s*$",
    re.I,
)


def _clean_title(title: str) -> str:
    """Card titles often carry the publish date and decorative arrows."""
    value = " ".join((title or "").split())
    for _ in range(2):
        value = _DATE_LEAD.sub("", value).strip()
        value = _DATE_TAIL.sub("", value).strip()
    return re.sub(r"^[→›«»:：|·\s]+|[→›«»:：|·\s]+$", "", value).strip()


def _trailing_date(text: str) -> str:
    """A date at the end of a card title, as Cohere's list renders it."""
    match = _DATE_TAIL.search(" ".join((text or "").split()))
    return match.group("date") if match else ""


def parse_html_items(html: str, base_url: str, config: dict[str, Any]) -> list[RawItem]:
    list_parser = str(config.get("list_parser") or "").strip().lower()
    if list_parser in {"zhipu_research", "zhipu_news"}:
        return _zhipu_items(html, base_url, config, news=list_parser == "zhipu_news")

    item_selector = config.get("item_selector")
    link_selector = config.get("link_selector")
    if not item_selector or not link_selector:
        raise CollectorError("html_list requires item_selector and link_selector")
    title_selector = config.get("title_selector") or link_selector
    summary_selector = config.get("summary_selector")
    published_selector = config.get("published_selector")
    published_attr = config.get("published_attr") or "datetime"
    require_published = bool(config.get("require_published"))
    content_type = config.get("content_type", "article")
    title_filter = config.get("title_exclude_regex")
    try:
        title_re = re.compile(title_filter, re.I) if title_filter else None
    except re.error:
        title_re = None

    soup = BeautifulSoup(html, "html.parser")
    items: list[RawItem] = []
    for node in soup.select(item_selector):
        link_node = node.select_one(link_selector)
        if link_node is None and node.name == "a" and node.get("href"):
            # the card itself is the anchor (e.g. a grid of <a> tiles)
            link_node = node
        if link_node is None:
            continue
        href = (link_node.get("href") or "").strip()
        if not href:
            continue
        # regex path filters separate article links from category/nav links in
        # a list that mixes both; a bare string is one pattern, not characters
        def _patterns(key: str) -> list[str]:
            raw = config.get(key) or []
            if isinstance(raw, str):
                raw = [raw]
            return [str(pattern) for pattern in raw if str(pattern)]

        path = urlsplit(href).path
        include = _patterns("link_path_include")
        exclude = _patterns("link_path_exclude")
        if include and not any(re.search(pattern, path) for pattern in include):
            continue
        if exclude and any(re.search(pattern, path) for pattern in exclude):
            continue
        title_node = node.select_one(title_selector) or link_node
        raw_title = title_node.get_text(" ", strip=True)
        title = _clean_title(raw_title)
        if not title or len(title) < 4:
            continue
        if title_re and title_re.search(title):
            continue
        summary = ""
        if summary_selector:
            summary_node = node.select_one(summary_selector)
            if summary_node is not None:
                summary = summary_node.get_text(" ", strip=True)
        published = ""
        if published_selector:
            published_node = node.select_one(published_selector)
            if published_node is not None:
                published = published_node.get(published_attr) or published_node.get_text(" ", strip=True)
        if not str(published or "").strip():
            # Some official blog cards carry no date node; their headline does
            # (``... Dec 07, 2026 4 min read``). Prefer that source date over
            # stamping the fetch time, which would let an old post lead the board.
            published = _trailing_date(raw_title)
        # Some feeds keep old posts in their list forever. If the source's dates
        # are known to be present, a card without one must not be stamped with
        # the fetch time: that is how an October post becomes today's top story.
        if require_published and not str(published or "").strip():
            continue
        items.append(
            RawItem(
                title=title,
                url=urljoin(base_url, href),
                summary=summary,
                published=published,
                content_type=content_type,
            )
        )
    return items


def collect_html_list(source: dict[str, Any], settings: Settings) -> list[RawItem]:
    url = source.get("url") or ""
    config = source.get("config") or {}
    try:
        result = safe_get(url, settings=settings, accept="text/html")
    except FetchError as exc:
        raise CollectorError(f"{exc.code}: {exc}") from exc
    if result.status >= 400:
        raise CollectorError(f"HTTP {result.status} for {url}")
    items = parse_html_items(result.text, result.url, config)
    return clean_items(items, int(config.get("max_items", 60)))
