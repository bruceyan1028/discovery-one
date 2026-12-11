"""Article text extraction: safe fetch, main-text blocks, Jina fallback."""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..config import Settings
from ..covers import block_image, html_image, meta_cover
from ..fetch import FetchError, safe_get
from ..util import truncate

MAX_BLOCKS = 48

# Bump when the extraction rules change enough that stored bodies must be
# rebuilt (``ensure_view`` re-extracts rows below this revision).
EXTRACT_REV = 4

_INLINE_TAGS = {
    "br", "span", "a", "strong", "em", "b", "i", "code", "u", "small",
    "mark", "sup", "sub", "font", "picture", "img", "time", "abbr",
}


def _clean(text: str) -> str:
    return " ".join((text or "").split())


BOILERPLATE = re.compile(
    r"(related|recommend|hot[-_]?list|ranking|rank[-_]?list|sidebar|comment|share|social|"
    r"footer|promo|advert|ads?[-_]|breadcrumb|pagination|nav[-_]?list|read[-_]?more|"
    r"article[-_]?list|news[-_]?list|cookie|consent|cmplz|gdpr|off[-_]?canvas|offcanvas|"
    r"mobile[-_]?menu|newsletter|subscribe|popup|modal|overlay)",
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
    r"^(?:photo|image|illustration|credit|photo credit|image credit|"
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


_IMG_SKIP = re.compile(
    r"(\bavatar\b|\blogos?\b|\bemoji\b|\bsprite\b|\bicon\b|\bpixel\b|1x1|\bspacer\b|"
    r"\bqrcode\b|\bqr[-_]?code\b|\berweima\b|\bguanggao\b|/ads?/|\badvert|\bsponsor|\bpromo|"
    r"\bbanner\b|\bqr\b)",
    re.IGNORECASE,
)
_IMG_TEXT_SKIP = re.compile(r"(二维码|扫码|长按|关注公众号|关注我们|广告|推广|赞助|点击(查看|购买))")


def _srcset_url(value: str) -> str:
    """The largest candidate in a srcset attribute."""
    best = ""
    best_width = -1
    for part in (value or "").split(","):
        bits = part.strip().split()
        if not bits:
            continue
        width = 0
        if len(bits) > 1 and bits[1].endswith("w"):
            try:
                width = int(bits[1][:-1])
            except ValueError:
                width = 0
        if width >= best_width:
            best, best_width = bits[0], width
    return best


def _image_block(img: Any, base: str) -> dict[str, Any] | None:
    src = str(img.get("data-src") or img.get("data-original") or img.get("src") or "").strip()
    if not src or src.startswith("data:"):
        src = _srcset_url(str(img.get("data-srcset") or img.get("srcset") or ""))
    if not src:
        picture = img.find_parent("picture")
        if picture is not None:
            for source in picture.find_all("source"):
                src = _srcset_url(str(source.get("data-srcset") or source.get("srcset") or ""))
                if src:
                    break
    if not src or src.startswith("data:"):
        return None
    src = urljoin(base, src) if base else src
    if not src.lower().startswith(("http://", "https://")):
        return None
    if _IMG_SKIP.search(src):
        return None
    alt = _clean(img.get("alt") or "")
    if _IMG_TEXT_SKIP.search(alt):
        return None
    width = str(img.get("width") or "").strip().rstrip("px")
    height = str(img.get("height") or "").strip().rstrip("px")
    for value in (width, height):
        if value.isdigit() and int(value) < 40:
            return None
    # wide, short strips are banners, not content
    if width.isdigit() and height.isdigit() and int(height) < 160 and int(width) > 2.5 * int(height):
        return None
    return {
        "t": "img",
        "src": src[:1500],
        "alt": alt[:200],
    }


def html_to_blocks(
    html: str,
    *,
    limit: int = MAX_BLOCKS,
    base: str = "",
    root_selector: str = "",
    drop_selectors: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg"]):
        tag.decompose()
    # a <br> is a visual space; text nodes join without one, so split words
    # across inline spans ("B</span>y the end") come out whole
    for br in soup.find_all("br"):
        br.replace_with(" ")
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
    counts = {"h": 0, "p": 0, "quote": 0, "eq": 0, "table": 0, "img": 0}
    caps = {"h": 24, "p": 40, "quote": 6, "eq": 14, "table": 8, "img": 12}

    def room(kind: str) -> bool:
        return counts[kind] < caps[kind] and len(blocks) < limit

    def push(kind: str, block: dict[str, Any]) -> None:
        blocks.append(block)
        if kind in counts:
            counts[kind] += 1

    seen_imgs: set[str] = set()

    def push_image(img: Any, caption: str = "") -> None:
        if not room("img"):
            return
        block = _image_block(img, base)
        if not block or block["src"] in seen_imgs:
            return
        seen_imgs.add(block["src"])
        if caption:
            block["caption"] = caption
        push("img", block)

    # React/Tailwind sites wrap each paragraph in a <div> instead of a <p>;
    # such a div is a paragraph only when it is a text leaf (inline children
    # only), so layout wrappers and menus are not picked up
    def _block_candidate(el: Any) -> bool:
        name = el.name
        if name in ("h1", "h2", "h3", "p", "blockquote", "li", "figure", "img", "table"):
            return True
        if name not in ("div", "section"):
            return False
        if el.find_parent(["figure", "table"]) is not None:
            return False
        if len(_clean(el.get_text(" ", strip=True))) < 40:
            return False
        return all(child.name in _INLINE_TAGS for child in el.find_all(recursive=False))

    for el in root.find_all(_block_candidate):
        if el.name != "table" and el.find_parent("table") is not None:
            continue
        if el.name == "img" and el.find_parent("figure") is not None:
            continue  # the figure handler already emits its image
        if el.name == "table":
            if not room("table"):
                continue
            rows = []
            for tr in el.find_all("tr"):
                cells = [_clean(td.get_text(" ", strip=True))[:120] for td in tr.find_all(["td", "th"])]
                cells = [cell for cell in cells if cell]
                if cells:
                    rows.append(cells)
            rows = [row for row in rows if any(cell for cell in row)]
            classes = " ".join(el.get("class") or [])
            if "ltx_equation" in classes or "ltx_eqn" in classes:
                equations = " ".join(cell for row in rows for cell in row).strip()
                if equations and room("eq"):
                    push("eq", {"t": "eq", "text": truncate(equations, 400)})
                continue
            if len(rows) >= 2 and max(len(row) for row in rows) >= 2:
                push("table", {"t": "table", "head": rows[0][:8], "rows": [row[:8] for row in rows[1:12]], "caption": ""})
            continue
        if el.name == "figure":
            img = el.find("img")
            if img is not None:
                caption = el.find("figcaption")
                push_image(img, _clean(caption.get_text(" ", strip=True))[:300] if caption is not None else "")
            continue
        text = _clean(el.get_text())
        heading = el.name in ("h1", "h2", "h3")
        if not heading and len(text) <= 90 and (BYLINE.match(text) or CREDIT.match(text)):
            continue
        if len(text) < (2 if heading else 20):
            img = el if el.name == "img" else (el.find("img") if el.name in ("p", "li") else None)
            if img is not None:
                push_image(img)
            continue
        # a block that is mostly anchor text is a link list, not prose
        if not heading and _link_ratio(el) > 0.5:
            continue
        if NOISE.search(text):
            continue
        if heading:
            kind = "h"
        elif el.name == "blockquote":
            kind = "quote"
        elif text.startswith("$") and text.endswith("$") and text.count("$") == 2:
            kind = "eq"
        else:
            kind = "p"
        if room(kind):
            stripped = text.lstrip("•·-—– ").strip()
            previous = next((b for b in reversed(blocks) if b.get("t") in ("p", "h", "quote")), None)
            if previous is not None and kind == "p":
                before = str(previous.get("text") or "").lstrip("•·-—– ").strip()
                if before and (stripped == before or stripped.startswith(before[:120]) and len(before) > 40):
                    continue
            push(kind, {"kind_guard": None} if False else {"t": kind, "text": truncate(text, 2000)})
        # prose containers often hold their images as children
        if el.name in ("p", "li", "div", "section") and room("img"):
            for img in el.find_all("img"):
                push_image(img)
    return _trim_trailing_images(blocks)


def _trim_trailing_images(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ads and 公众号 QR codes sit after the article's own text: drop images
    that come after the last real paragraph."""
    last_text = -1
    for index, block in enumerate(blocks):
        if block.get("t") in ("p", "quote") and len(str(block.get("text") or "")) >= 60:
            last_text = index
    if last_text < 0:
        return blocks
    # a captioned figure after the last paragraph is still content
    return [
        block
        for index, block in enumerate(blocks)
        if not (block.get("t") == "img" and index > last_text and not block.get("caption"))
    ]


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
            blocks.append({"t": "h", "text": line.lstrip("# ").strip()})
        elif line.startswith(">"):
            blocks.append({"t": "quote", "text": line.lstrip("> ").strip()})
        elif len(line) >= 40:
            blocks.append({"t": "p", "text": truncate(line, 2000)})
        if len(blocks) >= MAX_BLOCKS:
            break
    return blocks


_NS = {
    "content": "http://purl.org/rss/1.0/modules/content/",
    "atom": "http://www.w3.org/2005/Atom",
}


def _same_url(a: str, b: str) -> bool:
    def norm(u: str) -> str:
        from urllib.parse import urlsplit, urlunsplit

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
        if len(html) < 200:
            continue
        blocks = html_to_blocks(html, base=article_url)
        if sum(len(block.get("text") or "") for block in blocks) >= 300:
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
    if root_selector and sum(len(block.get("text") or "") for block in blocks) < 200:
        # the selector went stale after a redesign: the generic rules are
        # better than an empty body, and the source stays readable
        generic = html_to_blocks(html, base=url, limit=limit)
        if sum(len(block.get("text") or "") for block in generic) > sum(
            len(block.get("text") or "") for block in blocks
        ):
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
    if sum(len(block.get("text") or "") for block in blocks) < 300:
        # the page refused or hid the body: the source's own feed often ships it whole
        from_feed = feed_blocks(url, feed_url, settings)
        if from_feed:
            blocks, via = from_feed, "feed"
    if sum(len(block.get("text") or "") for block in blocks) < 300:
        fallback = jina_blocks(url, settings)
        if fallback:
            blocks, via = fallback, "jina"
    if not blocks:
        return None
    return {
        "blocks": blocks,
        "via": via,
        "chars": sum(len(block.get("text") or "") for block in blocks),
        "cover": cover or block_image(blocks) or (html_image(html, url) if html else None),
    }
