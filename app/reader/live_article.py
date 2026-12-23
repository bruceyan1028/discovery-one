"""Turn collection records into reader blocks, without overwriting the collection."""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

from ..config import Settings
from .article_media import safe_url, video_block
from .extract import EXTRACT_REV, MAX_BLOCKS, _media_key, fetch_html, html_to_blocks
from .view import _drop_title_heading, _essay_blocks, _essay_note

log = logging.getLogger(__name__)
Block = dict[str, Any]
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+)$")
_HTML = re.compile(
    r"^\s*<(?:!doctype|html|main|article|section|div|p|h[1-6]|figure|pre|table|ol|ul|blockquote|img|video|iframe)\b",
    re.I,
)
# The upstream collector can cut a plain-text record at this boundary.
_COLLECTOR_LIMIT = 15_000


def _paragraphs(value: str) -> list[str]:
    return [p.strip() for p in re.split(r"\r?\n\s*\r?\n", value) if p.strip()]


def _key(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


def _translation_key(text: str) -> str:
    # The collector inserts spaces around inline markup. Keep case and punctuation
    # so that e.g. 1.2 and 12 or C and C++ cannot share a translation.
    text = " ".join(_HEADING.sub(r"\2", text).split())
    text = re.sub(r"([“‘])\s+", r"\1", text)
    return re.sub(r"\s+([,.;:?!’”])", r"\1", text)


def _video_line(para: str) -> Block | None:
    if para.startswith(("https://", "http://")) and not re.search(r"\s", para):
        return video_block(para)
    return None


def _plain(para: str) -> Block:
    if heading := _HEADING.fullmatch(para):
        return {"t": "h", "level": len(heading[1]), "text": heading[2]}
    if para.startswith(("https://", "http://")) and not re.search(r"\s", para):
        if video := video_block(para):
            return video
        if href := safe_url(para):
            return {"t": "p", "text": para, "inlines": [{"text": para, "href": href}]}
    return {"t": "p", "text": para}


def _matches(blocks: list[Block], original: str, title: str, page_titles: list[str]) -> bool:
    """Reject error pages, unrelated redirects and teasers replacing a longer record."""
    parts = []
    for b in blocks:
        if b["t"] == "list":
            parts.extend(b["items"])
        elif b["t"] == "table":
            parts.extend(b["head"])
            parts.extend(c for row in b["rows"] for c in row)
        else:
            parts.append(b.get("text", ""))
    fresh = _key(" ".join(parts))
    # Media URLs in the old text become players, so don't count them as missing prose.
    old = _key(re.sub(r"(?im)^https?://\S+\s*$", "", original))
    if not old:
        # No copy to compare. Require a matching page heading/metadata AND
        # substantial prose, never the title appearing in a list of other links.
        key = _key(title)
        prose = _key(" ".join(b["text"] for b in blocks if b["t"] in ("p", "quote")))
        return (
            len(key) >= 6 and len(prose) >= 120
            and any(key in _key(candidate) for candidate in page_titles)
            and not re.search(
                r"sign in to (?:read|continue)|subscribe to (?:read|continue)|登录后(?:继续|查看)|扫码验证",
                " ".join(parts), re.I,
            )
        )
    if len(fresh) < len(old) * 0.8:
        return False
    if len(fresh) <= len(old) and not any(b["t"] != "p" or b.get("inlines") for b in blocks):
        return False
    if re.search(r"(?m)^#{1,6}[ \t]", original) and not any(b["t"] == "h" for b in blocks):
        return False
    if len(old) < 80:
        title_key = _key(title)
        return old in fresh and (
            len(old) >= 24 or len(fresh) <= len(old) * 3 or (len(title_key) >= 6 and title_key in fresh)
        )
    # Sample across the whole article, so an identical headline alone cannot win.
    samples = [old[i : i + 32] for i in range(0, len(old) - 31, max(32, len(old) // 12))]
    return sum(s in fresh for s in samples) >= len(samples) * 0.65


def _structured(item: Block, media: Block, raw: str, settings: Settings | None) -> tuple[list[Block], str]:
    url = item["url"]
    stored = media.get("blocks")
    if isinstance(stored, list):
        blocks = _essay_blocks(stored[:MAX_BLOCKS], "body")
        if blocks and (not raw or any(b["t"] not in {"h", "img", "video"} for b in blocks)):
            if len(stored) > MAX_BLOCKS:
                blocks[-1]["truncated"] = True
            return blocks, "stored"
    embedded = _HTML.match(raw)
    try:
        if embedded:
            return html_to_blocks(raw, base=url), "html"
        if settings and settings.reader_fetch_enabled and item["cat"] in ("article", "wechat") and safe_url(url):
            # Only the detail endpoint does I/O. It has already released its DB connection.
            cfg = replace(
                settings,
                fetch_timeout=min(4, settings.fetch_timeout),
                fetch_max_redirects=min(2, settings.fetch_max_redirects),
            )
            html = fetch_html(url, cfg)
            if html:
                titles: list[str] = []
                blocks = html_to_blocks(html, base=url, page_titles=titles if not raw else None)
                if _matches(blocks, raw, item["title"], titles):
                    return blocks, "source"
    except Exception as exc:  # a malformed page must not take down the stored reader
        log.info("Article parsing failed for %s: %s", item.get("id"), type(exc).__name__)
        if embedded:
            return [], "html"
    return [], "text"


def _translate_existing(body: list[Block], original: list[str], zh: list[str]) -> list[str]:
    """After re-extraction, transfer only unique exact matches. Keep unmatched translations."""
    if len(zh) != len(original):
        return zh
    targets: list[tuple[Block, int | None, str]] = []
    for b in body:
        if b["t"] in ("p", "h", "quote"):
            targets.append((b, None, _translation_key(b.get("text") or b.get("title", ""))))
        elif b["t"] == "list":
            targets.extend((b, i, _translation_key(s)) for i, s in enumerate(b["items"]))
    counts = Counter(k for _, _, k in targets)
    keys = [_translation_key(s) for s in original]
    indexes = {key: i for i, key in enumerate(keys) if key and counts[key] == 1}
    occurrences = Counter(keys)
    used = set()
    for b, pos, k in targets:
        if k not in indexes or occurrences[k] != 1:
            continue
        i = indexes[k]
        if pos is None:
            if not (b.get("text_zh") or b.get("title_zh")):
                b["text_zh"] = _HEADING.sub(r"\2", zh[i])
        else:
            items = b.setdefault("items_zh", [""] * len(b["items"]))
            items[pos] = items[pos] or zh[i]
        used.add(i)
    return [s for i, s in enumerate(zh) if i not in used]


def _image_position(body: list[Block], img: Block) -> int | None:
    """The collector stores a paragraph prefix, sometimes with a fallback heading."""
    for value, heading in (
        (img.get("afterText") or img.get("after_text"), False),
        (img.get("afterHeading") or img.get("after_heading"), True),
    ):
        if not isinstance(value, str) or not (anchor := _translation_key(value)):
            continue
        matches = []
        for i, block in enumerate(body):
            if heading and block["t"] != "h":
                continue
            if block["t"] == "list":
                texts = block["items"]
            elif block["t"] in ("p", "h", "quote"):
                texts = [block.get("text") or block.get("title", "")]
            else:
                continue
            if any(_translation_key(text).startswith(anchor) for text in texts):
                matches.append(i)
        if len(matches) == 1:
            return matches[0]
    return None


def _wordpress_original(src: str) -> str:
    """Match a resized upload to its exact original, retaining host and query."""
    if "/wp-content/uploads/" not in src:
        return ""
    parts = urlsplit(src)
    if "/wp-content/uploads/" not in parts.path:
        return ""
    path = re.sub(r"-\d{2,5}x\d{2,5}(?=\.(?:jpe?g|png|webp|avif|gif)$)", "", parts.path, flags=re.I)
    return parts._replace(path=path).geturl() if path != parts.path else ""


def _attachments(media: Block, body: list[Block], original: list[str]) -> list[Block]:
    """Insert anchored figures in place, returning only the unpositioned attachments."""
    attachments: list[Block] = []
    placed: dict[int, list[Block]] = {}
    images = media.get("images")
    videos = media.get("videos")
    seen = {_media_key(b) for b in body if b["t"] in {"img", "video"}}
    inline = {b["src"]: b for b in body if b["t"] == "img"}
    resized = {parent: b for src, b in inline.items() if (parent := _wordpress_original(src))}
    # Some pages place an author thumbnail at the top and the identical
    # full-sized image in their byline. Preserve distinct captions and labels.
    duplicates = {
        thumb["src"] for parent, thumb in resized.items()
        if parent in inline and thumb.get("alt") and thumb["alt"] == inline[parent].get("alt")
        and not thumb.get("caption")
    }
    if duplicates:
        body[:] = [b for b in body if b["t"] != "img" or b["src"] not in duplicates]

    def add(block: Block | None, position: int | None = None) -> None:
        if block and block["t"] == "img":
            # Collectors may store src while the article's srcset selects a
            # larger version. Keep the source figure at its original position.
            src = block["src"]
            figure = inline.get(src) or inline.get(_wordpress_original(src)) or resized.get(src)
            if figure:
                for field in ("alt", "caption"):
                    if not figure.get(field) and block.get(field):
                        figure[field] = block[field]
                return
        if block and (key := _media_key(block)) not in seen:
            seen.add(key)
            if position is not None:
                placed.setdefault(position, []).append(block)
            else:
                attachments.append(block)

    if isinstance(images, list):
        has_inline = any(k[0] == "img" for k in seen)
        for img in images[:32]:
            if isinstance(img, dict) and (url := safe_url(img.get("url"))):
                position = _image_position(body, img)
                if position is not None or not has_inline or img.get("kind") == "article-figure":
                    add({"t": "img", "src": url, "caption": img.get("caption"), "alt": img.get("alt")}, position)
    if isinstance(media.get("blocks"), list):
        saved = _essay_blocks(media["blocks"][:MAX_BLOCKS], "media")
        anchors = [i for i, b in enumerate(saved) if b["t"] in ("p", "h", "quote")]
        position = None
        for i, block in enumerate(saved):
            if block["t"] in ("p", "h", "quote"):
                anchor = block.get("text") or block.get("title", "")
                position = _image_position(body, {"afterText": anchor})
            elif block["t"] in ("img", "video") and _media_key(block) not in seen:
                # A saved cover or closing figure belongs at the edge, even
                # when a refetch restores extra source blocks at that edge.
                if anchors and i < anchors[0]:
                    add(block, -1)
                elif anchors and i < anchors[-1]:
                    add(block, position)
                else:
                    add(block)
    for index in sorted(placed, reverse=True):
        body[index + 1:index + 1] = placed[index]
    for para in original:
        add(_video_line(para))
    if isinstance(videos, list):
        for entry in videos[:32]:
            if isinstance(entry, dict):
                add(video_block(entry.get("url")) or video_block(entry.get("embedUrl")))
    return attachments


def article_body(
    item: Block, row: Block, media: Block, settings: Settings | None = None
) -> tuple[list[Block], str, str]:
    """Produce only the source portion of a view. AI commentary stays outside."""
    raw = str(row.get("rawbody") or "").strip()
    cn = str(row.get("cnbody") or "").strip()
    zh = _paragraphs(cn) if cn != raw else []
    body, via = _structured(item, media, raw, settings)
    original = _paragraphs(raw) if not _HTML.match(raw) else []
    # Never match a video URL to a translated paragraph. Some records repeat
    # the URL on both sides while others omit it from the translation.
    prose = [p for p in original if not _video_line(p)]
    if len(prose) != len(original):
        zh = [p for p in zh if not _video_line(p)]
    remaining = zh
    if via == "text":
        body = [_plain(p) for p in original]
        if len(zh) == len(prose):
            for b, translation in zip((b for b in body if b["t"] != "video"), zh, strict=True):
                b["text_zh"] = _HEADING.sub(r"\2", translation)
            remaining = []
    elif body and zh:
        if via == "html":
            # Embedded HTML is the original input, so its own paragraph order
            # is authoritative. Figures and tables consume no translation slot.
            body = _drop_title_heading(body, item["title"])
            for block in body:
                if block["t"] in ("p", "quote", "h"):
                    prose.append(block["text"])
                elif block["t"] == "list":
                    prose.extend(block["items"])
            if len(prose) != len(zh):
                prose = [b["text"] for b in body if b["t"] in ("p", "quote")]
        remaining = _translate_existing(body, prose, zh)

    body = _drop_title_heading(body, item["title"])
    if via in ("stored", "text"):
        # These inputs did not go through the HTML extractor's media deduplication.
        seen = set()
        unique = []
        for block in body:
            if block["t"] in ("img", "video"):
                key = _media_key(block)
                if key in seen:
                    continue
                seen.add(key)
            unique.append(block)
        body = unique
    status = "partial" if via == "text" and len(raw) >= _COLLECTOR_LIMIT else ""
    note = _essay_note(body, item["summary"], status)
    if via == "text" and body and not note:
        note = "当前为采集到的文字版，部分图文排版可能缺失。"
    if remaining and not body:
        note = "当前仅有中文译文，原文请到来源网站查看。"
    attachments = _attachments(media, body, original if via != "text" else [])
    if body and (body[0]["t"] != "h" or row.get("analysis") or remaining):
        paired = any(b.get("text_zh") or b.get("title_zh") or any(b.get("items_zh", [])) for b in body)
        body.insert(0, {"t": "h", "text": "双语正文" if paired else "原文"})
    if remaining:
        label = "未对齐的译文" if len(remaining) < len(zh) else "中文译文"
        body.append({"t": "h", "text": label})
        body.extend({"t": "p", "text": p} for p in remaining)
    if attachments:
        body.extend([{"t": "h", "text": "随文媒体"}, *attachments])
    if item["cover"] and not any(b["t"] == "img" for b in body):
        body.insert(0, {"t": "img", "src": item["cover"]})
    return _essay_blocks(body, "body"), note, via


def _retains_text(blocks: list[Block], lines: list[str]) -> bool:
    prose = _key(" ".join(
        " ".join(b["items"]) if b["t"] == "list" else b.get("text", "") for b in blocks
    ))
    cursor = 0
    for line in lines:
        key = _key(line)
        pos = prose.find(key, cursor)
        if pos < 0:
            return False
        cursor = pos + len(key)
    return True


def snapshot_body(item: Block, old: Block, settings: Settings) -> tuple[list[Block], str, str]:
    """Upgrade a published legacy essay in memory. Preserve the entire old copy on failure."""
    saved = old.get("blocks")
    body = _essay_blocks(saved, "body") if isinstance(saved, list) else []
    if not body:
        return article_body(item, {}, {}, settings)
    body = _drop_title_heading(body, item["title"])
    note = str(old.get("note") or "")
    rev = old.get("readerRev")
    current = isinstance(rev, int) and rev >= EXTRACT_REV and not note
    # Structured snapshots are authoritative. Only re-fetch old paragraph-based copies.
    if current or any(b["t"] not in ("p", "quote", "h", "img") or b.get("inlines") for b in body):
        return _essay_blocks(body, "body"), note, "stored"
    summary = "摘要" in note or "受限" in note
    previous = [b for b in body if b["t"] != "img"]
    text = [b.get("text") or b.get("title", "") for b in previous]
    raw = "" if summary else "\n\n".join(text)
    fresh, via = _structured(item, {}, raw, settings)
    if via == "source" and not _essay_note(fresh, item["summary"]):
        fresh = _drop_title_heading(fresh, item["title"])
        # A smaller or reshuffled source must not discard saved paragraphs.
        zh = [b.get("text_zh") or b.get("title_zh", "") for b in previous]
        if (summary or _retains_text(fresh, text)) and not any(_translate_existing(fresh, text, zh)):
            fresh.extend(_attachments({"blocks": body}, fresh, []))
            return _essay_blocks(fresh, "body"), "", via
    return _essay_blocks(body, "body"), note, "snapshot"
