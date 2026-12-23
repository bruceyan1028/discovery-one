"""Walk the selected article subtree once, keeping media in document order."""

from __future__ import annotations

import re
from collections.abc import Iterator
from html import unescape
from html.parser import HTMLParser
from typing import Any

from bs4 import Comment, NavigableString, Tag

from .article_media import safe_url, video_element

Block = dict[str, Any]
_MEDIA = {"img", "video", "iframe", "uni-media"}
_STANDALONE = _MEDIA | {"pre", "ul", "ol", "table", "figure", "blockquote"}
_STYLES = {"strong": "bold", "b": "bold", "em": "italic", "i": "italic", "code": "code"}


def clean(text: str) -> str:
    return " ".join((text or "").split())


def _inline_parts(el: Tag, base: str) -> Iterator[Block | Tag]:
    """Carry styles through inline wrappers. Yield nested media as separate nodes."""
    stack = [(child, {}) for child in reversed(el.contents)]
    while stack:
        node, style = stack.pop()
        if isinstance(node, Comment):
            continue
        if isinstance(node, NavigableString):
            yield {"text": re.sub(r"\s+", " ", str(node)), **style}
        elif isinstance(node, Tag):
            if node.name in _STANDALONE:
                yield node
                continue
            if node.name in ("br", "p", "div"):
                yield {"text": " "}
            if node.name in _STYLES:
                style = {**style, _STYLES[node.name]: True}
            elif node.name == "a" and (href := safe_url(node.get("href"), base)):
                style = {**style, "href": href}
            stack.extend((child, style) for child in reversed(node.contents))


def _runs(el: Tag, base: str) -> Iterator[list[Block] | Tag]:
    """Normalize whitespace across span boundaries without splitting drop caps."""
    parts: list[Block] = []
    for part in _inline_parts(el, base):
        if isinstance(part, Tag):
            if parts:
                yield parts
                parts = []
            yield part
            continue
        text = part["text"]
        if not parts or parts[-1]["text"].endswith(" "):
            text = text.lstrip()
        if text:
            parts.append({**part, "text": text})
    if parts:
        yield parts


def _prose(parts: list[Block], kind: str) -> Block:
    parts[-1]["text"] = parts[-1]["text"].rstrip()
    if not parts[-1]["text"]:
        parts.pop()
    text = "".join(part["text"] for part in parts)
    if text.startswith("$") and text.endswith("$") and text.count("$") == 2:
        return {"t": "eq", "text": text}
    block: Block = {"t": kind, "text": text}
    if any(len(part) > 1 for part in parts):
        block["inlines"] = parts
    return block


def _list(items: list[Block], ordered: bool) -> Block:
    block = {"t": "list", "ordered": ordered, "items": [item["text"] for item in items]}
    if any("inlines" in item for item in items):
        block["itemInlines"] = [item.get("inlines", []) for item in items]
    return block


def _table(el: Tag, caption: str) -> Block | None:
    rows = []
    has_header = False
    for tr in el.find_all("tr"):
        if tr.find_parent("table") is not el:
            continue
        tags = tr.find_all(["th", "td"], recursive=False)
        cells = [clean(cell.get_text(" ")) for cell in tags]
        if any(cells):
            if not rows:
                has_header = any(cell.name == "th" and cell.get("scope") not in ("row", "rowgroup") for cell in tags)
            rows.append(cells)
    if not rows:
        return None
    if any(name.startswith(("ltx_equation", "ltx_eqn")) for name in el.get("class", [])):
        return {"t": "eq", "text": clean(" ".join(cell for row in rows for cell in row))}
    title = el.find("caption")
    return {
        "t": "table",
        "head": rows[0] if has_header else [],
        "rows": rows[1:] if has_header else rows,
        "caption": clean(title.get_text(" ")) if title else caption,
    }


def _code(el: Tag) -> Block | None:
    code = el.find("code") or el
    text = code.get_text()
    if not text.strip():
        return None
    language = ""
    for node in (code, el):
        attr = str(node.get("data-language") or node.get("data-lang") or "")
        if re.fullmatch(r"[\w+.#-]{1,32}", attr):
            language = attr
            break
        match = re.search(r"(?:^|\s)lang(?:uage)?-([\w+.#-]{1,32})(?:\s|$)", " ".join(node.get("class", [])))
        if match:
            language = match[1]
            break
    return {"t": "code", "text": text, "language": language}


def _srcset_url(value: str) -> str:
    """Pick the largest srcset candidate for width or pixel density descriptors."""
    best, score = "", -1.0
    if value.lstrip().lower().startswith("data:"):
        return ""
    for part in value.split(","):
        bits = part.strip().split()
        if not bits:
            continue
        try:
            size = float(bits[1].rstrip("wx")) if len(bits) > 1 else 0
        except ValueError:
            continue
        if size >= score:
            best, score = bits[0], size
    return best


_IMG_SKIP = re.compile(
    r"(\bavatar\b|\blogos?\b|\bemoji\b|\bsprite\b|\bicon\b|\bpixel\b|1x1|\bspacer\b|"
    r"\bqrcode\b|\bqr[-_]?code\b|\berweima\b|\bguanggao\b|\bads?\b|\badvert|\bsponsor|\bpromo|"
    r"\bbanner\b|\bqr\b|\bplaceholder\b|\bblank\.(?:png|gif))",
    re.IGNORECASE,
)
_IMG_TEXT_SKIP = re.compile(r"(二维码|扫码|长按|关注公众号|关注我们|广告|推广|赞助|点击(查看|购买))")


DISCARDED_ELEMENTS = ("script", "style", "noscript", "nav", "footer", "aside", "form", "button", "svg", "template")


class _PageChrome(HTMLParser):
    """Locate complete non-article subtrees before allocating a BeautifulSoup tree."""

    def __init__(self, page: str):
        super().__init__(convert_charrefs=False)
        self.page = page
        self.lines = [0, *(match.end() for match in re.finditer("\n", page))]
        self.skip = ""
        self.depth = self.start = self.kept = 0
        self.parts: list[str] = []

    def _position(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if not self.skip and tag in DISCARDED_ELEMENTS:
            self.skip = tag
            self.start = self._position()
        if self.skip == tag:
            self.depth += 1

    def handle_startendtag(self, tag, attrs):
        # A self-closing element never opens a subtree.
        pass

    def handle_endtag(self, tag):
        if self.skip != tag:
            return
        self.depth -= 1
        if not self.depth:
            end = self.page.find(">", self._position())
            if end >= self.start:
                self.parts.append(self.page[self.kept:self.start])
                self.kept = end + 1
            self.skip = ""


def compact_page(page: str) -> str:
    """Drop only closed elements the extractor already discards. Preserve raw markup elsewhere."""
    if len(page) < 96_000:
        return page
    parser = _PageChrome(page)
    try:
        parser.feed(page)
        parser.close()
    except (AssertionError, IndexError, ValueError):
        return page
    if not parser.kept:
        return page
    parser.parts.append(page[parser.kept:])
    return "".join(parser.parts)


def _images(img: Tag) -> Iterator[str]:
    for key in ("data-src", "data-lazy-src", "data-original", "data-actualsrc", "data-original-src"):
        yield str(img.get(key) or "")
    yield _srcset_url(str(img.get("data-srcset") or img.get("data-lazy-srcset") or ""))
    picture = img.find_parent("picture")
    if picture:
        for source in picture.find_all("source"):
            yield _srcset_url(str(source.get("data-srcset") or source.get("srcset") or ""))
    yield _srcset_url(str(img.get("srcset") or ""))
    yield str(img.get("src") or "")


def _image_block(img: Tag, base: str, caption: str) -> Block | None:
    alt = clean(img.get("alt") or "")
    if _IMG_TEXT_SKIP.search(alt):
        return None

    def dimension(key: str) -> int:
        value = str(img.get(key) or "").strip().rstrip("px")
        return int(value) if re.fullmatch(r"[0-9]{1,7}", value) else 0

    width, height = dimension("width"), dimension("height")
    if 0 < width < 40 or 0 < height < 40 or (0 < height < 160 and width > 2.5 * height):
        return None
    for raw in _images(img):
        src = safe_url(raw, base)
        if src and not _IMG_SKIP.search(src):
            return {"t": "img", "src": src, "alt": alt, "caption": caption}
    return None


def _walk(el: Tag, base: str, caption: str = "") -> Iterator[Block]:
    name = el.name
    if name == "figcaption":
        return
    if name == "figure":
        title = el.find("figcaption")
        caption = clean(title.get_text(" ")) if title else ""
    if name in _MEDIA:
        if name == "img":
            block = _image_block(el, base, caption)
        else:
            block = video_element(el, base)
            if block:
                title = caption or clean(el.get("video-title") or el.get("title") or "")
                if title:
                    block["caption"] = unescape(title)
        if block:
            yield block
        return
    if name in {"table", "pre"}:
        block = _table(el, caption) if name == "table" else _code(el)
        if block:
            yield block
        return
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        text = clean(el.get_text())
        if text:
            yield {"t": "h", "text": text, "level": int(name[1])}
        return
    if name in ("ul", "ol"):
        items: list[Block] = []
        for li in el.find_all("li", recursive=False):
            for run in _runs(li, base):
                if isinstance(run, Tag):
                    if items:
                        yield _list(items, name == "ol")
                        items = []
                    yield from _walk(run, base, caption)
                else:
                    item = _prose(run, "p")
                    if item["text"] and not re.match(r"^(?:推荐阅读|相关文章|相关阅读)[:：]", item["text"]):
                        items.append(item)
        if items:
            yield _list(items, name == "ol")
        return
    if name in ("p", "blockquote", "li"):
        for run in _runs(el, base):
            if isinstance(run, Tag):
                yield from _walk(run, base, caption)
            else:
                yield _prose(run, "quote" if name == "blockquote" else "p")
        return
    # React layouts and feed fragments sometimes use only div/span for prose.
    # Group inline children together, preserving the position of block elements.
    inline: list[Tag | NavigableString] = []

    def flush() -> Iterator[Block]:
        if not inline:
            return
        wrapper = Tag(name="p")
        for node in inline:
            wrapper.append(node)
        inline.clear()
        text = clean(wrapper.get_text())
        if text and (len(text) >= 30 or el.name in {"article", "main", "body", "section"}) and not any(
            a.get_text(strip=True) == text for a in wrapper.find_all("a")
        ):
            yield from _walk(wrapper, base, caption)
        else:
            for media in wrapper.find_all(_MEDIA):
                yield from _walk(media, base, caption)

    for child in list(el.children):
        if isinstance(child, Tag) and child.name not in _INLINE_TAGS:
            yield from flush()
            yield from _walk(child, base, caption)
        elif not isinstance(child, Comment):
            inline.append(child)
    yield from flush()


_INLINE_TAGS = {
    "br", "span", "a", "strong", "em", "b", "i", "code", "u", "small",
    "mark", "sup", "sub", "font", "picture", "img", "time", "abbr",
}


def article_blocks(root: Tag, base: str, lead: Tag | None) -> Iterator[Block]:
    if lead:
        yield from _walk(lead, base)
    yield from _walk(root, base)
