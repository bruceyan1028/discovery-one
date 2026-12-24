"""Article text extraction: safe fetch, main-text blocks, Jina fallback."""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from threading import Lock
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup

from ..config import Settings
from ..covers import block_image, html_image, meta_cover
from ..fetch import FetchError, safe_get
from ..util import truncate
from .article_html import DISCARDED_ELEMENTS, article_blocks, compact_page
from .article_html import clean as _clean

# Guard against pathological pages without cutting normal long reads short.
MAX_BLOCKS = 1500
_PARSE_LOCK = Lock()

# Bump when the extraction rules change enough that stored bodies must be
# rebuilt (``ensure_view`` re-extracts rows below this revision).
EXTRACT_REV = 5


BOILERPLATE = re.compile(
    r"(related|recommend|hot[-_]?list|ranking|rank[-_]?list|sidebar|comment|share|social|"
    r"footer|promo|advert|ads?[-_]|breadcrumb|pagination|nav[-_]?list|read[-_]?more|"
    r"article[-_]?list|news[-_]?list|cookie|consent|cmplz|gdpr|off[-_]?canvas|offcanvas|"
    r"mobile[-_]?menu|newsletter|subscribe|popup|modal|overlay|"
    r"author[-_](?:name|title|info)|hero__date|ai[-_]summary|post[-_]tags|post[-_]info)",
    re.IGNORECASE,
)


NOISE = re.compile(
    r"(未经授权.{0,8}转载|转载须知|版权所有|all rights reserved|subscribe|sign up for|"
    r"点击(阅读|查看)原文|扫码关注|长按识别|thank you for visiting nature\.com|"
    r"browser version with limited support|enable javascript|"
    r"official websites use \.gov|secure \.gov websites use https|"
    r"share sensitive information only on official|here's how you know)",
    re.IGNORECASE,
)

# Datelines and bylines are site furniture that repeats on every article of a
# source; left in, two stories of the same outlet open with the same paragraph.
# Only short blocks are considered, and each alternative needs a date or a
# name, so ordinary prose ("By 2026, …", "Published research shows …") stays.
BYLINE = re.compile(
    r"^(?:"
    r"(?:posted|published|updated)\s*(?:on)?\s*:?\s*\D{0,20}\d{1,2}.{0,50}"
    r"|(?:发布于|发表时间|更新时间)\s*[:：]?\s*.{0,50}"
    r"|by\s+[A-Z][\w.'’-]+(?:\s+[A-Z][\w.'’-]+){0,4}(?:[,，].{0,80})?"
    r"|.{1,40}\d{4}\s*[|·•–—]\s*(?:by|By)\s+\S.{0,40}"
    r"|\d{1,2}\s+\S+\s+\d{4}(?:\s*[|·•–—].*)?"
    r"|\d{4}-\d{1,2}-\d{1,2}(?:\s+\d{1,2}:\d{2})?(?:\s*[|·•–—].*)?"
    r")$",
    re.IGNORECASE,
)

# "Photo: FIDE / Michal Walusza" and its equivalents sit above the body
CREDIT = re.compile(
    r"^(?:photo|image|illustration|credit|photo credit|(?:header )?image credit|"
    r"图(?:片|源)?|图片来源|摄影)\s*[:：/–—|-].{0,70}$",
    re.IGNORECASE,
)


def _link_ratio(el: Any) -> float:
    total = len(_clean(el.get_text(" ", strip=True)))
    if not total:
        return 1.0
    linked = sum(len(_clean(a.get_text(" ", strip=True))) for a in el.find_all("a"))
    return linked / total


# Where a page usually keeps its prose, most specific first. A site whose main
# column is not matched here can still declare ``content_selector`` in its
# source config (see ``html_to_blocks``).
ROOT_SELECTORS = (
    ".post-content",
    ".entry-content",
    ".article-body",
    ".article-content",
    ".story-body",
    ".post-body",
    "#article",
    "article",
    "main",
    "[role=main]",
    "#content",
)

ROOT_MIN_PROSE = 200


def _prose_len(el: Any) -> int:
    """Characters of real prose under ``el``: paragraphs that are not link lists."""
    total = 0
    for p in el.find_all(["p", "blockquote"]):
        if p.find_parent("table") is not None:
            continue
        text = _clean(p.get_text(" ", strip=True))
        if len(text) >= 40 and _link_ratio(p) <= 0.5:
            total += len(text)
    return total


def _main_root(soup: Any) -> Any:
    """The container that holds the article, not the first card that says <article>.

    Magazine themes wrap the whole single-post column in ``div.main`` while
    listing related stories as small ``<article>`` cards first in the markup;
    picking the first ``<article>`` there returns a teaser, not the story.
    """
    best: Any = None
    best_score = 0
    seen: set[int] = set()
    for selector in ROOT_SELECTORS:
        try:
            candidates = soup.select(selector)
        except Exception:
            continue
        for el in candidates:
            if id(el) in seen:
                continue
            seen.add(id(el))
            score = _prose_len(el)
            if score > best_score:
                best, best_score = el, score
    if best is not None and best_score > 0:
        return best
    return soup.find("article") or soup.find("main") or soup.body or soup


def _prune_chrome(root: Any) -> None:
    """Drop link lists, side bars and consent banners inside ``root``.

    A container that holds most of the page's text is a layout wrapper (for
    example WordPress' ``div.main.right-sidebar``: "right-sidebar" here means
    the page *has* a side bar, not that this element *is* one), so it is never
    removed on a class-name match alone.
    """
    total = len(_clean(root.get_text(" ", strip=True)))
    keep_above = max(120, int(total * 0.35))
    for el in list(root.find_all(True)):
        if getattr(el, "decomposed", False):
            continue  # removed with a parent container earlier in this pass
        if el.name in ("html", "body", "article", "main"):
            continue
        marker = " ".join(str(el.get(attr) or "") for attr in ("class", "id"))
        if not marker or not BOILERPLATE.search(marker):
            continue
        if len(_clean(el.get_text(" ", strip=True))) > keep_above:
            continue
        el.decompose()


def _limit(blocks: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if limit <= 0:
        return []
    if len(blocks) > limit:
        blocks = blocks[:limit]
        blocks[-1]["truncated"] = True
    return blocks


def _body_chars(blocks: list[dict[str, Any]]) -> int:
    total = 0
    for block in blocks:
        total += len(block.get("text") or "")
        if block["t"] == "list":
            total += sum(map(len, block["items"]))
        if block["t"] == "table":
            total += sum(map(len, block["head"])) + sum(len(c) for row in block["rows"] for c in row)
    return total


def _has_body(blocks: list[dict[str, Any]], min_chars: int = 300) -> bool:
    """A short demo, table or walkthrough may already be the complete article."""
    return any(b["t"] in {"code", "table", "video", "list", "eq"} for b in blocks) or _body_chars(blocks) >= min_chars


def _media_key(block: dict[str, Any]) -> tuple:
    """Ignore cache busters on duplicate files, preserving the first playback URL."""
    kind = block["t"]
    if kind == "video" and block.get("provider") == "file":
        parts = urlsplit(block["src"])
        query = tuple(q for q in parts.query.split("&") if q and not q.startswith("_="))
        return (kind, "file", parts.scheme, parts.netloc, parts.path, query)
    return (kind, block.get("provider"), block.get("videoId") or block["src"], block.get("page"))


def html_to_blocks(
    html: str,
    *,
    limit: int = MAX_BLOCKS,
    base: str = "",
    root_selector: str = "",
    drop_selectors: tuple[str, ...] = (),
    page_titles: list[str] | None = None,
) -> list[dict[str, Any]]:
    # Reader downloads can overlap, but allocating multiple large DOM trees
    # while also building the public card archive can exhaust the workbench.
    with _PARSE_LOCK:
        soup = BeautifulSoup(compact_page(html), "html.parser")
        try:
            return _parse_soup(soup, limit, base, root_selector, drop_selectors, page_titles)
        finally:
            # The document root has no next_element. Start at its children
            # so each article's tree is freed before the next one is parsed.
            soup.clear(decompose=True)


def _parse_soup(soup, limit, base, root_selector, drop_selectors, page_titles):
    # Capture identity before removing page furniture, including the entry header.
    if page_titles is not None:
        for node in soup.select('head title, meta[property="og:title"], h1')[:8]:
            page_titles.append(str(node.get("content") or node.get_text(" ", strip=True)))
    for tag in soup(DISCARDED_ELEMENTS):
        tag.decompose()
    # Some single-post themes place the lead video in the entry header or
    # immediately above the article. Keep only explicitly marked feature media.
    lead = None if root_selector else soup.select_one(
        "article .entry-header video, article .entry-header iframe, "
        "main .featured-video video, main .featured-video iframe, #featured-video-wrapper video"
    )
    if lead:
        lead.extract()
    for tag in soup.find_all("header"):
        tag.decompose()
    # a <br> is a visual space; text nodes join without one, so split words
    # across inline spans ("B</span>y the end") come out whole
    for br in soup.find_all("br"):
        br.replace_with("\n" if br.find_parent("pre") else " ")
    root = None
    if root_selector:
        try:
            root = soup.select_one(root_selector)
        except Exception:
            root = None
    if root is None:
        # link lists, recommendations and side bars are furniture: drop the
        # whole container, but only after the article container is known, so a
        # layout wrapper's class name ("has-sidebar") cannot remove the story
        root = _main_root(soup)
    _prune_chrome(root)
    for selector in drop_selectors:
        try:
            for el in root.select(selector):
                el.decompose()
        except Exception:
            continue
    # arXiv/LaTeXML math: the TeX annotation is the most readable form
    for math in root.find_all("math"):
        annotation = math.find("annotation")
        tex = (annotation.get_text() if annotation is not None else "").strip()
        math.replace_with(f"${tex}$" if tex else math.get_text(" ", strip=True))
    blocks: list[dict[str, Any]] = []
    media: dict[tuple, dict[str, Any]] = {}
    for block in article_blocks(root, base, lead):
        kind = block["t"]
        if kind in {"img", "video"}:
            key = _media_key(block)
            if key in media:
                # A lazy placeholder and its real figure may carry different metadata.
                for field in ("alt", "caption", "poster"):
                    if block.get(field) and not media[key].get(field):
                        media[key][field] = block[field]
                continue
            media[key] = block
        elif kind in {"h", "p", "quote"}:
            text = block["text"]
            if not text or NOISE.search(text):
                continue
            if kind != "h" and len(text) <= 90 and (BYLINE.match(text) or CREDIT.match(text)):
                continue
        blocks.append(block)
        if len(blocks) > limit:
            break
    if lead:
        lead.decompose()
    return _limit(blocks, limit)


def summary_blocks(summary: str, *, limit: int = 12) -> list[dict[str, Any]]:
    text = _clean(summary)
    if not text:
        return []
    parts = [
        part.strip()
        for part in re.split(r"(?<=[。！？!?])|(?<=\.)\s+", text)
        if len(part.strip()) >= 12
    ]
    if not parts:
        parts = [text]
    return [{"t": "p", "text": truncate(part, 1200)} for part in parts[:limit]]


def jina_blocks(url: str, settings: Settings) -> list[dict[str, Any]]:
    base = settings.jina_base_url.rstrip("/")
    headers = {"Accept": "text/plain"}
    if settings.jina_api_key:
        headers["Authorization"] = f"Bearer {settings.jina_api_key}"
    request = urllib.request.Request(f"{base}/{url}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=settings.jina_timeout) as response:
            text = response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return []
    blocks: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("!["):
            continue
        if line.startswith("#"):
            blocks.append({"t": "h", "text": line.lstrip("# ").strip(), "level": min(6, len(line) - len(line.lstrip("#")))})
        elif line.startswith(">"):
            blocks.append({"t": "quote", "text": line.lstrip("> ").strip()})
        elif len(line) >= 40:
            blocks.append({"t": "p", "text": line})
        if len(blocks) > MAX_BLOCKS:
            break
    return _limit(blocks, MAX_BLOCKS)


_NS = {
    "content": "http://purl.org/rss/1.0/modules/content/",
    "atom": "http://www.w3.org/2005/Atom",
}


def _same_url(a: str, b: str) -> bool:
    def norm(u: str) -> str:
        parts = urlsplit(u.strip())
        path = parts.path.rstrip("/")
        return urlunsplit((parts.scheme, parts.netloc.lower(), path, "", "")).lower()

    return bool(a and b) and norm(a) == norm(b)


def feed_blocks(article_url: str, feed_url: str, settings: Settings) -> list[dict[str, Any]]:
    """The feed's own full text for a page that blocks direct extraction.

    Many sites ship ``content:encoded`` in their RSS; matching the item by link
    (or by title when the link carries tracking parameters) recovers the body
    behind a 403 paywall of the article page.
    """
    if not feed_url or feed_url == article_url:
        return []
    xml = fetch_html(feed_url, settings)
    if not xml:
        return []
    try:
        import xml.etree.ElementTree as ET

        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    items = root.findall(".//item") or root.findall(".//atom:entry", _NS)
    for item in items:
        link = (item.findtext("link") or "").strip()
        if not link:
            link_el = item.find("atom:link", _NS)
            if link_el is not None:
                link = str(link_el.get("href") or "").strip()
        if not _same_url(link, article_url):
            continue
        html = (
            item.findtext("content:encoded", namespaces=_NS)
            or item.findtext("atom:content", namespaces=_NS)
            or item.findtext("description")
            or ""
        )
        if not html:
            continue
        blocks = html_to_blocks(html, base=article_url)
        if _has_body(blocks):
            return blocks
    return []


def fetch_html(url: str, settings: Settings) -> str | None:
    try:
        result = safe_get(url, settings=settings, timeout=settings.fetch_timeout)
    except (FetchError, OSError, ValueError):
        return None
    if result.status >= 400:
        return None
    content_type = (result.content_type or "").lower()
    if content_type and not any(part in content_type for part in ("html", "xml", "text")):
        return None
    return result.text


def _selector_config(source_config: dict[str, Any] | None) -> tuple[str, tuple[str, ...]]:
    """""content_selector" / "content_remove" from a source's config.

    These are the per-source escape hatch for pages whose markup the generic
    rules cannot locate (a magazine layout, a theme that hides the body behind
    a cookie dialog, an SPA shell). They are plain CSS selectors so a broken
    source can be fixed in ``seeds/*.json`` without touching code.
    """
    config = source_config if isinstance(source_config, dict) else {}
    root = str(config.get("content_selector") or "").strip()
    raw = config.get("content_remove") or []
    if isinstance(raw, str):
        raw = [raw]
    drop = tuple(str(item).strip() for item in raw if str(item).strip())[:8]
    return root, drop


def _article_html_blocks(
    html: str,
    url: str,
    *,
    root_selector: str,
    drop_selectors: tuple[str, ...],
    limit: int = MAX_BLOCKS,
) -> list[dict[str, Any]]:
    blocks = html_to_blocks(
        html,
        base=url,
        limit=limit,
        root_selector=root_selector,
        drop_selectors=drop_selectors,
    )
    if root_selector and not _has_body(blocks, min_chars=200):
        # the selector went stale after a redesign: the generic rules are
        # better than an empty body, and the source stays readable
        generic = html_to_blocks(html, base=url, limit=limit)
        if _has_body(generic, min_chars=200) or _body_chars(generic) > _body_chars(blocks):
            return generic
    return blocks


def extract(
    url: str,
    settings: Settings,
    signal_id: str = "",
    feed_url: str = "",
    source_config: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return {blocks, via, cover} for a public article URL, or None."""
    from .pdf import arxiv_pdf_url, extract_pdf_blocks

    root_selector, drop_selectors = _selector_config(source_config)

    # arXiv papers: the LaTeXML HTML has real sections, MathML formulas, figures
    # and tables; the PDF is the fallback when a paper has no HTML yet
    if arxiv_pdf_url(url):
        import re as _re

        match = _re.search(r"arxiv\.org/(?:abs|pdf)/([^?#/]+)", url)
        if match:
            html_url = f"https://arxiv.org/html/{match.group(1)}"
            html = fetch_html(html_url, settings)
            if html:
                html_blocks = html_to_blocks(html, base=html_url, limit=120)
                chars = sum(len(block.get("text") or "") for block in html_blocks)
                if len(html_blocks) >= 8 and chars >= 1200:
                    return {
                        "blocks": html_blocks,
                        "via": "arxiv_html",
                        "chars": chars,
                        # the page's own og:image is arXiv's logo; a figure is the story
                        "cover": meta_cover(html, html_url) or block_image(html_blocks) or html_image(html, html_url),
                    }

    pdf_blocks = extract_pdf_blocks(url, settings, signal_id=signal_id)
    if pdf_blocks:
        return {
            "blocks": pdf_blocks,
            "via": "pdf",
            "chars": sum(len(block.get("text") or "") for block in pdf_blocks),
            "cover": block_image(pdf_blocks),
        }

    html = fetch_html(url, settings)
    blocks = (
        _article_html_blocks(
            html,
            url,
            root_selector=root_selector,
            drop_selectors=drop_selectors,
        )
        if html
        else []
    )
    cover = meta_cover(html, url) if html else None
    via = "html"
    if not _has_body(blocks):
        # the page refused or hid the body: the source's own feed often ships it whole
        from_feed = feed_blocks(url, feed_url, settings)
        if from_feed:
            blocks, via = from_feed, "feed"
        else:
            fallback = jina_blocks(url, settings)
            if fallback:
                blocks, via = fallback, "jina"
    if not blocks:
        return None
    return {
        "blocks": blocks,
        "via": via,
        "chars": _body_chars(blocks),
        "cover": cover or block_image(blocks) or (html_image(html, url) if html else None),
    }
