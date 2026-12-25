"""Build the reader payload (essay / paper / video / podcast / thread / hn / note)."""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from ..config import Settings
from ..covers import view_cover, youtube_cover
from ..db import Database
from ..papers import FLOOR as PAPER_FLOOR
from ..relevance import FLOOR as RELEVANCE_FLOOR
from ..snapshot import CATS, _cat_for, _logo, _mark, _tone
from ..util import format_ms, load_json, map_concurrent, now_ms, truncate
from .article_media import is_video_file, safe_url, valid_video_id
from .community import hacker_news, xiaohongshu
from .extract import EXTRACT_REV, _body_chars, extract, summary_blocks
from .platforms import body_policy, clean_summary
from .podcast import reading as podcast_reading

VIEW_KINDS = {
    "article": "essay",
    "wechat": "essay",
    "paper": "paper",
    "video": "video",
    "podcast": "podcast",
    "x": "thread",
    "hn": "hn",
    "xhs": "note",
}

# A reader open and the worker share the same cooldown for incomplete essays.
ESSAY_RETRY_MS = 6 * 60 * 60 * 1000
_RETRY_STATUSES = {"summary", "failed", "partial"}


def _essay_retry(row: dict[str, Any], cat: str, demo_mode: bool) -> bool:
    return (
        not demo_mode
        and cat in {"article", "wechat"}
        and bool(row.get("url"))
        and row.get("extract_status") in _RETRY_STATUSES
    )


def _retry_due(row: dict[str, Any], now: int) -> bool:
    return int(row.get("extracted_at") or 0) <= now - ESSAY_RETRY_MS


def _points(analysis: dict[str, Any], summary: str) -> list[str]:
    points = analysis.get("ai_points") or analysis.get("points") or []
    if isinstance(points, list) and points:
        return [str(point)[:90] for point in points[:3]]
    source = str(analysis.get("summary_zh") or summary or "")
    # short Chinese sentences ("模型发布了新版本。") are still valid takeaways;
    # a 10-character floor silently dropped them
    sentences = [part.strip() for part in re.split(r"(?<=[。！？.!?])\s*", source) if len(part.strip()) >= 6]
    return [sentence[:90] for sentence in sentences[:3]] or ([truncate(source, 90)] if source else [])


def _summary_only(blocks: list[dict[str, Any]], summary: str) -> bool:
    """True when the "body" is just the feed summary split into paragraphs."""
    # The opening paragraph can repeat the feed while the rest of an article
    # consists of a comparison table, a walkthrough or an embedded video.
    if any(b.get("t") in ("list", "table", "code", "eq", "video") for b in blocks):
        return False
    text = " ".join(str(b.get("text") or "") for b in blocks if b.get("t") in ("p", "quote"))
    text = " ".join(text.split())
    ref = " ".join((summary or "").split())
    if not text or not ref:
        return False
    return len(text) <= len(ref) * 1.25 and (ref.startswith(text[:80]) or text.startswith(ref[:80]))


def _essay_note(blocks: list[dict[str, Any]], summary: str = "", status: str = "") -> str:
    if status == "truncated" or any(block.get("truncated") is True for block in blocks):
        return "正文已截断，点击「原文」可继续阅读。"
    if not any(block.get("t") != "h" for block in blocks):
        return "仅获取到摘要，点击「原文」可阅读全文。" if summary else "未获取到正文，请打开「原文」阅读。"
    if status == "summary" or _summary_only(blocks, summary):
        return "当前仅展示摘要，点击「原文」可阅读全文。"
    if status in ("partial", "failed"):
        return "正文可能不完整，点击「原文」可阅读全文。"
    return ""


def _norm_heading(text: str) -> str:
    return re.sub(r"[^0-9a-z一-鿿]+", "", (text or "").lower())


def _drop_title_heading(blocks: list[dict[str, Any]], title: str) -> list[dict[str, Any]]:
    """Most sites open the body with the article title as an <h1>.

    That heading repeats the reader's own title and is not a section, so it
    must not become TOC entry 01.
    """
    # Some sources place the article's lead image or video before its h1.
    index = next((i for i, b in enumerate(blocks) if b.get("t") not in ("img", "video")), len(blocks))
    if index == len(blocks) or blocks[index].get("t") != "h":
        return blocks
    first = blocks[index]
    heading = _norm_heading(str(first.get("text") or first.get("title") or ""))
    wanted = _norm_heading(title)
    if not heading or not wanted:
        return blocks
    # Retain real subsections such as "AI methods" in an article titled "AI".
    # Unlevelled PDF titles may carry a footnote or omit the subtitle.
    if heading == wanted or (
        not first.get("level")
        and (
            heading.startswith(wanted)
            or (len(heading) >= 8 and heading in wanted and len(heading) >= len(wanted) * 0.6)
        )
    ):
        return blocks[:index] + blocks[index + 1 :]
    return blocks


def _toc(blocks: list[dict[str, Any]], prefix: str) -> list[dict[str, str]]:
    # Use the displayed headings so a discarded empty heading never shifts an anchor.
    return [
        {
            "id": f"{prefix}-{index}",
            "num": f"{index:02d}",
            "label": truncate(str(block.get("title") or block.get("text") or ""), 40),
        }
        for index, block in enumerate((b for b in blocks if b.get("t") == "h"), 1)
    ]


def _image_src(value: Any) -> str:
    # Older local snapshots also used same-origin root-relative image paths.
    if isinstance(value, str) and value.startswith("/") and not re.search(r"^//|[\\\x00-\x1f\x7f]", value):
        return value
    return safe_url(value)


def _inlines(raw: Any, text: str) -> list[dict[str, Any]]:
    """Keep inline formatting only when it still describes the original text."""
    if not isinstance(raw, list):
        return []
    parts = []
    for span in raw:
        if not isinstance(span, dict) or not isinstance(span.get("text"), str):
            return []
        part = {"text": span["text"]}
        if href := safe_url(span.get("href")):
            part["href"] = href
        for style in ("bold", "italic", "code"):
            if span.get(style) is True:
                part[style] = True
        parts.append(part)
    return parts if "".join(part["text"] for part in parts) == text else []


def _list_block(block: dict[str, Any]) -> dict[str, Any] | None:
    items = block.get("items")
    if not isinstance(items, list):
        return None
    rich = block.get("itemInlines")
    translated = block.get("items_zh")
    texts, spans, translations = [], [], []
    for i, text in enumerate(items):
        if isinstance(text, str) and text.strip():
            texts.append(text)
            if isinstance(rich, list) and len(rich) == len(items):
                spans.append(_inlines(rich[i], text))
            if isinstance(translated, list) and len(translated) == len(items):
                translations.append(translated[i] if isinstance(translated[i], str) else "")
    if not texts:
        return None
    result = {"t": "list", "items": texts, "ordered": block.get("ordered") is True}
    if any(spans):
        result["itemInlines"] = spans
    if any(translations):
        result["items_zh"] = translations
    return result


def _table_block(block: dict[str, Any]) -> dict[str, Any] | None:
    def cells(row: Any) -> list[str]:
        if not isinstance(row, list):
            return []
        return [str(cell) if isinstance(cell, (str, int, float)) else "" for cell in row]

    head = cells(block.get("head"))
    rows = block.get("rows")
    body = [cells(row) for row in rows if isinstance(row, list) and row] if isinstance(rows, list) else []
    if not head and not body:
        return None
    return {"t": "table", "head": head, "rows": body, "caption": str(block.get("caption") or "")}


def _video_block(block: dict[str, Any]) -> dict[str, Any] | None:
    """Never forward arbitrary HTML or an iframe URL from a stored or imported body."""
    provider = str(block.get("provider") or "")
    video_id = block.get("videoId")
    result: dict[str, Any] = {"t": "video", "provider": provider}
    if provider == "file":
        src = safe_url(block.get("src"))
        if not is_video_file(src):
            return None
        result["src"] = src
    elif valid_video_id(provider, video_id):
        result["videoId"] = video_id
        if provider == "bilibili":
            page = str(block.get("page") or "1")
            result["page"] = int(page) if re.fullmatch(r"[1-9][0-9]{0,3}", page) else 1
    else:
        return None
    if poster := safe_url(block.get("poster")):
        result["poster"] = poster
    if isinstance(block.get("caption"), str) and block["caption"]:
        result["caption"] = block["caption"]
    return result


def _essay_blocks(blocks: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    """Project raw or legacy blocks to the reader schema, without changing the stored originals."""
    out: list[dict[str, Any]] = []
    heading = 0
    for block in blocks:
        if not isinstance(block, dict):
            continue
        kind = block.get("t")
        text = block.get("text") if isinstance(block.get("text"), str) else ""
        zh = str(block.get("text_zh") or "")
        if kind == "h":
            title = text or str(block.get("title") or "")
            if not title.strip():
                continue
            heading += 1
            level = str(block.get("level") or 2)
            out.append(
                {
                    "t": "h",
                    "id": f"{prefix}-{heading}",
                    "num": f"{heading:02d}",
                    "title": title,
                    "title_zh": zh or str(block.get("title_zh") or ""),
                    "level": int(level) if level in ("2", "3", "4", "5", "6") else 2,
                }
            )
        elif kind == "img":
            if src := _image_src(block.get("src")):
                out.append(
                    {
                        "t": "img",
                        "src": src,
                        "alt": str(block.get("alt") or ""),
                        "caption": str(block.get("caption") or ""),
                    }
                )
        elif kind == "list":
            if listing := _list_block(block):
                out.append(listing)
        elif kind == "table":
            if table := _table_block(block):
                out.append(table)
        elif kind == "video":
            if video := _video_block(block):
                out.append(video)
        elif kind in ("code", "eq"):
            if text.strip():
                literal = {"t": kind, "text": text}
                if kind == "code":
                    language = str(block.get("language") or "")
                    literal["language"] = (
                        language if re.fullmatch(r"[a-zA-Z0-9_+#.-]{1,40}", language) else ""
                    )
                out.append(literal)
        elif text.strip():
            # Legacy text blocks without a type are plain paragraphs.
            prose = {"t": "quote" if kind == "quote" else "p", "text": text, "text_zh": zh}
            if spans := _inlines(block.get("inlines"), text):
                prose["inlines"] = spans
            out.append(prose)
        if block.get("truncated") is True and out:
            out[-1]["truncated"] = True
    return out


def _paper_blocks(blocks: list[dict[str, Any]], prefix: str = "") -> list[dict[str, Any]]:
    out = []
    previous = ""
    heading = 0
    for block in blocks:
        zh = str(block.get("text_zh") or "")
        if block.get("t") == "h":
            title = str(block.get("text") or "")
            if sum(ch.isalpha() for ch in title) < 5:
                continue  # figure/axis dumps are not section headings
            heading += 1
            out.append({"t": "h", "id": f"{prefix}-{heading}", "num": f"{heading:02d}", "title": title, "title_zh": zh})
        elif block.get("t") == "eq":
            out.append({"t": "eq", "text": str(block.get("text") or "")[:400]})
        elif block.get("t") == "list":
            if listing := _list_block(block):
                out.append({"t": "list", "items": listing["items"]})
        elif block.get("t") == "table":
            if table := _table_block(block):
                out.append(table)
        elif block.get("t") == "img":
            if src := _image_src(block.get("src")):
                out.append(
                    {
                        "t": "img",
                        "src": src,
                        "caption": str(block.get("caption") or ""),
                    }
                )
        elif block.get("t") == "quote":
            out.append({"t": "p", "text": block.get("text") or "", "text_zh": zh})
        else:
            text = str(block.get("text") or "")
            # paper figure legends: short without sentence punctuation
            if len(text) < 100 and not text.rstrip().endswith((".", "。", "!", "?", "”")):
                continue
            words = text.split()
            alpha_words = sum(1 for w in words if sum(ch.isalpha() for ch in w) >= 3)
            if len(words) >= 3 and alpha_words / len(words) < 0.35:
                continue
            # LaTeXML renders list items twice (li + p): keep one copy
            stripped = text.lstrip("•·-—– ").strip()
            before = previous.lstrip("•·-—– ").strip()
            if before and (stripped == before or (len(before) > 40 and stripped.startswith(before[:120]))):
                continue
            previous = text
            out.append({"t": "p", "text": text, "text_zh": zh})
    return out


def _body_text(blocks: list[dict[str, Any]]) -> str:
    return "\n\n".join(str(block.get("text") or "") for block in blocks)


def _handle(source: dict[str, Any], url: str) -> str:
    match = re.search(r"(?:x|twitter)\.com/([A-Za-z0-9_]+)", url or "")
    if match:
        return f"@{match.group(1)}"
    name = str(source.get("name") or "")
    return name if name.startswith("@") else f"@{name.replace(' ', '')}"


def build_view(
    row: dict[str, Any],
    blocks: list[dict[str, Any]],
    *,
    cat: str,
    source: dict[str, Any],
    settings: Settings,
) -> dict[str, Any]:
    analysis = load_json(row.get("analysis"), {})
    if not isinstance(analysis, dict):
        analysis = {}
    title = row.get("title") or ""
    summary = clean_summary(row.get("summary") or "")
    title_zh = str(analysis.get("title_zh") or "")
    name = str(source.get("name") or row.get("source_id") or "")
    published = format_ms(int(row.get("published_at") or 0), settings.tz)
    age_ms = max(0, now_ms() - int(row.get("published_at") or 0))
    ago = f"{max(1, age_ms // 3600000)} 小时前"
    blocks = [b for b in blocks if isinstance(b, dict)] if isinstance(blocks, list) else []
    ai = {"points": _points(analysis, summary)}
    topics = [str(item.get("label") or item.get("id") or "") for item in load_json(row.get("topics"), []) if item]
    kind = VIEW_KINDS.get(cat, "essay")

    if kind == "paper":
        paper_body = body_policy("paper", summary, _paper_blocks(_drop_title_heading(blocks, title), row["signal_id"]))
        body_chars = sum(len(str(block.get("text") or "")) for block in paper_body if block.get("t") == "p")
        body_chars += sum(len(item) for block in paper_body if block.get("t") == "list" for item in block["items"])
        if not body_chars and not any(b.get("t") in ("table", "eq") for b in paper_body):
            # nav crumbs ("Search", "Quick links") are not the paper: show the
            # abstract alone rather than a broken body
            paper_body = []
        paper_note = ""
        if not paper_body:
            paper_note = "仅获取到摘要，点击「原文」可阅读全文。"
        elif any(b.get("truncated") is True for b in blocks):
            paper_note = "正文已截断，点击「原文」可继续阅读。"
        elif body_chars < 200 or row.get("extract_status") == "partial":
            paper_note = "正文可能不完整，点击「原文」可阅读全文。"
        paper_info = analysis.get("paper") if isinstance(analysis.get("paper"), dict) else {}
        return {
            "kind": "paper",
            "logo": _logo(source),
            "venue": name,
            "title": title,
            "titleZh": title_zh,
            "authors": "",
            "affil": "",
            "abstract": summary,
            "abstractZh": clean_summary(str(analysis.get("summary_zh") or "")),
            "acceptedNote": str((paper_info or {}).get("accepted") or "")[:160],
            "citations": int((paper_info or {}).get("citations") or 0),
            "keywords": topics[:6],
            # real AI points when the model produced them; otherwise the
            # abstract's key sentences keep the summary card from going blank
            "ai": {"points": _points(analysis, summary)},
            "body": paper_body,
            "note": paper_note,
            "toc": [
                {"id": b["id"], "num": b["num"], "label": truncate(b["title"], 40)}
                for b in paper_body
                if b.get("t") == "h"
            ],
            "refs": [],
        }
    if kind == "video":
        video_id = str(analysis.get("video_id") or "")
        if not video_id:
            match = re.search(
                r"(?:youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})",
                str(row.get("url") or ""),
            )
            video_id = match.group(1) if match else ""
        poster = str(analysis.get("poster") or "")
        if not poster and video_id:
            poster = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
        return {
            "kind": "video",
            "logo": _logo(source),
            "channel": name,
            "title": title,
            "titleZh": title_zh,
            "meta": f"{published} · 视频",
            "videoId": video_id,
            "poster": poster,
            "duration": int(analysis.get("duration") or 0),
            "desc": truncate(summary, 1400),
            "ai": ai,
            "analysis": [],
            "toc": [],
        }
    if kind == "podcast":
        try:
            duration = max(0, int(analysis.get("duration") or 0))
        except (TypeError, ValueError, OverflowError):
            duration = 0
        return {
            "kind": "podcast",
            "logo": _logo(source),
            "show": name,
            "title": title,
            "titleZh": title_zh,
            "meta": published,
            "duration": duration,
            "audio": str(analysis.get("audio") or ""),
            "ai": ai,
            **podcast_reading({**analysis, "notes": analysis.get("notes") or truncate(summary, 2400)},
                              duration=duration, source=str(analysis.get("transcript_source") or "")),
            "toc": [],
        }
    if kind == "thread":
        posts = analysis.get("posts")
        tweets = []
        for post in posts if isinstance(posts, list) else []:
            if not isinstance(post, dict) or not post.get("text"):
                continue
            tweets.append({
                "text": str(post["text"]),
                "media": [m for m in post.get("media") or [] if isinstance(m, dict)
                          and m.get("kind") in ("image", "video") and safe_url(m.get("url"))],
                "stats": post.get("stats") or dict.fromkeys(("replies", "reposts", "likes", "views"), ""),
            })
        return {
            "kind": "thread",
            "logo": _logo(source),
            "name": name,
            "handle": _handle(source, row.get("url") or ""),
            "ago": ago,
            "verified": False,
            "tone": _tone(name),
            "title": title,
            "titleZh": title_zh,
            "tweets": tweets or [
                {
                    "text": truncate(_body_text(blocks) or summary or title, 1600),
                    "media": [
                        item
                        for item in (analysis.get("media") or [])
                        if isinstance(item, dict) and item.get("kind") in ("image", "video") and item.get("url")
                    ],
                    "stats": {"replies": "", "reposts": "", "likes": "", "views": ""},
                }
            ],
            "ai": ai,
            "toc": [],
        }
    if kind in ("hn", "note"):
        item = {"title": title, "cn": title_zh, "source": name, "url": row.get("url") or ""}
        base = {"kind": kind, "logo": _logo(source), "toc": [], "ai": {"points": analysis.get("ai_points") or []}}
        if kind == "hn":
            text = analysis.get("submission", _body_text(blocks) or summary)
            view = hacker_news(item, text, {"hn": analysis})
            pairs = {b["text"]: b["text_zh"] for b in blocks if b.get("text") in view["body"] and b.get("text_zh")}
            return {**base, **view, "when": published, **({"translations": pairs} if pairs else {})}
        media = analysis.get("note_media") or {}
        if not media:
            images = [m.get("url") for m in analysis.get("media", []) if isinstance(m, dict)]
            media = {"images": images or [b["src"] for b in blocks if b.get("t") == "img" and b.get("src")]}
        body = analysis.get("caption") or _body_text(blocks) or summary
        metrics = {**(analysis.get("stats") or {}), **analysis}
        return {**base, "ago": ago, **xiaohongshu(item, body, metrics, media)}
    body_blocks = _essay_blocks(_drop_title_heading(blocks, title), row["signal_id"])
    chars = _body_chars(body_blocks) + sum(len(b.get("title", "")) for b in body_blocks)
    minutes = max(1, round(chars / 500)) if chars else 3
    # real AI points when the model produced them; otherwise the summary's key
    # sentences keep the card populated (it used to be hidden, leaving the
    # reader with no AI summary at all)
    return {
        "kind": "essay",
        "readerRev": EXTRACT_REV,
        "logo": _logo(source),
        "kicker": f"{'公众号' if cat == 'wechat' else '网页'} · {name}",
        "title": title,
        "titleZh": title_zh,
        "deck": truncate(str(analysis.get("summary_zh") or summary), 220),
        "note": _essay_note(body_blocks, summary, row.get("extract_status") or ""),
        "initials": _mark(name),
        "author": name,
        "meta": f"{ago} · 约 {minutes} 分钟",
        "ai": {"points": _points(analysis, summary)},
        "blocks": body_blocks,
        "toc": _toc(body_blocks, row["signal_id"]),
        "filed": topics[:6] or [name],
    }


def _row_with_source(db: Database, signal_id: str) -> dict[str, Any] | None:
    return db.query_one(
        "SELECT s.*, src.name AS src_name, src.type AS src_type, src.config AS src_config, "
        "src.url AS src_url FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
        "WHERE s.signal_id = ?",
        (signal_id,),
    )


def _source_of(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_id": row.get("source_id"),
        "name": row.get("src_name") or "",
        "type": row.get("src_type") or "",
        "url": row.get("src_url") or "",
        "config": load_json(row.get("src_config"), {}),
    }


def _reuse_translations(previous: list[dict[str, Any]], fresh: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only reuse a translation when its exact source occurs once in both versions."""
    from .translate import untranslated

    def counts(blocks: list[dict[str, Any]]) -> Counter[str]:
        return Counter(
            b["text"] for b in blocks if b.get("t") in ("p", "quote", "h") and isinstance(b.get("text"), str)
        )

    old_counts, new_counts = counts(previous), counts(fresh)
    translations = {}
    for block in previous:
        text, zh = block.get("text"), block.get("text_zh")
        if block.get("t") not in ("p", "quote", "h") or not isinstance(text, str):
            continue
        if old_counts[text] == new_counts[text] == 1 and isinstance(zh, str) and zh.strip():
            translations[text] = zh
    result = fresh.copy()
    for i in untranslated(fresh):
        if not fresh[i].get("title_zh") and (zh := translations.get(fresh[i]["text"])):
            result[i] = {**fresh[i], "text_zh": zh}
    return result


def _lost_body(previous: list[dict[str, Any]], fresh: list[dict[str, Any]]) -> bool:
    # Login and error pages can yield valid blocks. Keep a substantial saved
    # article if a refresh returns less than a quarter of it and very little text.
    new_chars = _body_chars(_essay_blocks(fresh, ""))
    if new_chars >= 180:
        return False
    old_chars = _body_chars(_essay_blocks(previous, ""))
    return old_chars >= 300 and new_chars * 4 < old_chars


def ensure_view(
    db: Database,
    settings: Settings,
    signal_id: str,
    *,
    force: bool = False,
    rebuild: bool = False,
    translate: bool = True,
    use_llm: bool = True,
    prefetched: dict[str, dict[str, Any] | None] | None = None,
) -> dict[str, Any] | None:
    row = _row_with_source(db, signal_id)
    if not row:
        return None

    source = _source_of(row)
    cat = _cat_for(source, row.get("content_type") or "article")
    config = source.get("config") if isinstance(source.get("config"), dict) else {}
    blocks = load_json(row.get("body"), [])
    blocks = [b for b in blocks if isinstance(b, dict)] if isinstance(blocks, list) else []
    stale = int(row.get("extract_rev") or 0) < EXTRACT_REV
    retry = _essay_retry(row, cat, settings.demo_mode)
    prepared = prefetched is not None and signal_id in prefetched
    # A failed upgrade keeps its old revision, but should not refetch on every open.
    refresh = (force or prepared or _retry_due(row, now_ms())) if retry else stale
    if not force and not rebuild and row.get("view_meta") and not refresh:
        cached = load_json(row.get("view_meta"), {})
        if isinstance(cached, dict) and cached.get("kind") and (
            cached["kind"] != "essay" or cached.get("readerRev") == EXTRACT_REV
        ):
            if not cached.get("cover"):
                # older payloads predate covers: derive one from what they already carry
                derived = view_cover(cached) or (
                    youtube_cover(str(row.get("url") or "")) if cat == "video" else None
                )
                if derived:
                    cached["cover"] = derived
                    db.update(
                        "signals",
                        {"signal_id": signal_id},
                        {"view_meta": json.dumps(cached, ensure_ascii=False)},
                    )
            return cached

    summary_kind = cat in {"video", "podcast", "x", "xhs", "hn"}
    summary_only = settings.demo_mode or not row.get("url") or summary_kind
    cover: str | None = None
    if (not blocks and not retry) or (refresh and not summary_only and not rebuild):
        if summary_only:
            blocks = summary_blocks(row.get("summary") or "")
            status = "summary"
        else:
            if prefetched is not None and signal_id in prefetched:
                got = prefetched[signal_id]
            else:
                got = extract(
                    str(row.get("url") or ""),
                    settings,
                    signal_id=signal_id,
                    feed_url=str(source.get("url") or ""),
                    source_config=config,
                )
            extracted = got.get("blocks") if got else None
            has_body = bool(blocks) and row.get("extract_status") != "summary"
            essay = cat in {"article", "wechat"}
            only_summary = essay and _summary_only(extracted or [], clean_summary(row.get("summary") or ""))
            if has_body and (not extracted or only_summary or _lost_body(blocks, extracted)):
                # A transient fetch failure must not overwrite the previous
                # body or advance its revision past the worker's retry query.
                cover = view_cover(load_json(row.get("view_meta"), {}))
                status = "partial"
                if essay:
                    db.update(
                        "signals",
                        {"signal_id": signal_id},
                        {"extract_status": status, "extracted_at": now_ms()},
                    )
            elif extracted:
                cover = got.get("cover")
                if blocks and cat != "paper":
                    extracted = _reuse_translations(blocks, extracted)
                blocks, status = extracted, "summary" if only_summary else "ok"
            else:
                blocks, status = summary_blocks(row.get("summary") or ""), "summary"
        row["extract_status"] = status
        if status != "partial":
            db.update(
                "signals",
                {"signal_id": signal_id},
                {
                    "body": json.dumps(blocks, ensure_ascii=False),
                    "extract_status": status,
                    "extracted_at": now_ms(),
                    "extract_rev": EXTRACT_REV,
                },
            )
    elif stale and summary_only:
        # a body that needs no refetch (demo, platform kinds) still records the
        # revision, otherwise it would be reconsidered on every run
        db.update("signals", {"signal_id": signal_id}, {"extract_rev": EXTRACT_REV})

    # paper bodies stay in English (academic text); other kinds get translated
    if translate and not settings.demo_mode and cat not in ("paper", "hn"):
        from .translate import translate_blocks

        if translate_blocks(blocks, settings, use_llm=use_llm):
            db.update(
                "signals",
                {"signal_id": signal_id},
                {"body": json.dumps(blocks, ensure_ascii=False)},
            )

    if cat == "podcast" and not rebuild:
        from .transcript import from_feed

        analysis = load_json(row.get("analysis"), {})
        if isinstance(analysis, dict):
            row["analysis"] = json.dumps(from_feed(analysis, settings), ensure_ascii=False)
    view = build_view(row, blocks, cat=cat, source=source, settings=settings)
    if cat == "hn" and translate and settings.google_translate and not settings.demo_mode:
        from .hn_translation import translate as translate_hn

        translated = translate_hn(view)["translations"]
        if translated:
            view["translations"] = translated
            view["titleZh"] = translated.get(view["ask"], view["titleZh"])
    if not view.get("cover"):
        derived = (
            cover
            or view_cover(view)
            or (youtube_cover(str(row.get("url") or "")) if cat == "video" else None)
        )
        if derived:
            view["cover"] = derived
    db.update(
        "signals",
        {"signal_id": signal_id},
        {"view_meta": json.dumps(view, ensure_ascii=False)},
    )
    return view


def _pick_pending(rows: list[dict[str, Any]], limit: int, *, demo_mode: bool = False) -> list[str]:
    """Choose extraction targets the way the snapshot chooses articles.

    The old query spent its whole budget on the newest signals regardless of
    whether they would ever reach the board, so most extracted bodies were
    filtered out by the relevance gate and papers never got a turn. Here rows
    are filtered with the same category floors as ``build_snapshot`` and then
    dealt round-robin across categories, so every platform (papers included)
    gets a fair share of the daily budget.
    """
    groups: dict[str, list[str]] = {cat: [] for cat, _ in CATS}
    retries: list[dict[str, Any]] = []
    now = now_ms()
    for row in rows:
        source = {
            "source_id": row.get("source_id") or "",
            "name": row.get("src_name") or "",
            "type": row.get("src_type") or "",
            "url": row.get("src_url") or "",
            "config": load_json(row.get("src_config"), {}),
        }
        cat = _cat_for(source, row.get("content_type") or "article")
        floor = PAPER_FLOOR if cat == "paper" else RELEVANCE_FLOOR
        if float(row.get("relevance") or 0) < floor:
            continue
        if _essay_retry(row, cat, demo_mode):
            if _retry_due(row, now):
                retries.append(row)
            continue
        if row.get("extract_status") in {"summary", "partial"} and int(row.get("extract_rev") or 0) >= EXTRACT_REV:
            continue
        groups.setdefault(cat, []).append(row["signal_id"])

    picked: list[str] = []
    order = [cat for cat, _ in CATS] + [cat for cat in groups if cat not in dict(CATS)]
    while len(picked) < limit and any(groups.get(cat) for cat in order):
        for cat in order:
            if len(picked) >= limit:
                break
            bucket = groups.get(cat) or []
            if bucket:
                picked.append(bucket.pop(0))
    # Use spare capacity for the least recently attempted failures. A broken
    # source must not repeatedly take the place of a newly collected story.
    if len(picked) < limit:
        retries.sort(key=lambda row: int(row.get("extracted_at") or 0))
        picked.extend(row["signal_id"] for row in retries[: limit - len(picked)])
    return picked


def extract_pending(
    db: Database,
    settings: Settings,
    *,
    limit: int = 120,
    days: int = 7,
) -> dict[str, Any]:
    since = now_ms() - days * 86400000
    rows = db.query(
        "SELECT s.signal_id, s.source_id, s.url, s.content_type, s.relevance, s.extract_rev, "
        "s.extract_status, s.extracted_at, src.url AS src_url, "
        "src.name AS src_name, src.type AS src_type, src.config AS src_config "
        "FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
        "WHERE s.published_at >= ? "
        "AND (s.extract_status IS NULL OR s.extract_status = '' OR s.extract_status IN ('summary','partial','failed') "
        "OR s.extract_rev IS NULL OR s.extract_rev < ?) "
        "ORDER BY s.published_at DESC",
        (since, EXTRACT_REV),
    )
    picked = _pick_pending(rows, limit, demo_mode=settings.demo_mode)
    # page fetches are network-bound: run them concurrently first, then write
    # bodies, translations and views one by one on this thread
    prepared: dict[str, dict[str, Any] | None] = {}
    jobs: list[tuple[str, str, str, dict[str, Any]]] = []
    if picked:
        marks = ",".join("?" for _ in picked)
        detail = {
            row["signal_id"]: row
            for row in db.query(
                "SELECT s.signal_id, s.source_id, s.url, s.body, s.content_type, s.extract_rev, "
                "s.extract_status, s.extracted_at, "
                "src.type AS src_type, src.url AS src_url, src.config AS src_config "
                "FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
                f"WHERE s.signal_id IN ({marks})",
                tuple(picked),
            )
        }
        for signal_id in picked:
            row = detail.get(signal_id)
            if not row or settings.demo_mode or not row.get("url"):
                continue
            source = {
                "source_id": row.get("source_id") or "",
                "type": row.get("src_type") or "",
                "url": row.get("src_url") or "",
                "config": load_json(row.get("src_config"), {}),
            }
            cat = _cat_for(source, row.get("content_type") or "article")
            if cat in {"video", "podcast", "x", "xhs", "hn"}:
                continue
            body = load_json(row.get("body"), [])
            if _essay_retry(row, cat, settings.demo_mode):
                if not _retry_due(row, now_ms()):
                    continue
            elif isinstance(body, list) and body and int(row.get("extract_rev") or 0) >= EXTRACT_REV:
                continue
            jobs.append((signal_id, str(row["url"]), str(source.get("url") or ""), source.get("config") or {}))
        fetched_blocks = map_concurrent(
            lambda job: extract(
                job[1],
                settings,
                signal_id=job[0],
                feed_url=job[2],
                source_config=job[3],
            ),
            jobs,
            settings.reader_concurrency,
        )
        prepared = {job[0]: got for job, got in zip(jobs, fetched_blocks, strict=True)}

    done = 0
    translated = 0
    budget = max(0, settings.translate_budget)
    for signal_id in picked:
        # the model is the expensive step: it translates the first views of the
        # run, and Google Translate covers everything after that budget
        use_llm = translated < budget
        ensure_view(db, settings, signal_id, translate=True, use_llm=use_llm, prefetched=prepared)
        if use_llm:
            translated += 1
        done += 1
    return {"extracted": done, "translated": translated, "demo": settings.demo_mode}


def translate_pending(
    db: Database,
    settings: Settings,
    *,
    days: int = 7,
    limit: int = 300,
) -> dict[str, Any]:
    """Translate bodies that were extracted before translation was complete.

    Runs after ``extract_pending``: cached views from earlier runs (or views
    whose extraction happened before this pass existed) carry no ``text_zh``,
    and neither the reader nor the language toggle can translate on its own.
    Google Translate does the work here; the model budget is spent above.
    """
    if settings.demo_mode or not getattr(settings, "google_translate", True):
        return {"views": 0, "translated": 0, "demo": settings.demo_mode}
    since = now_ms() - days * 86400000
    rows = db.query(
        "SELECT s.signal_id, s.body, s.content_type, src.name AS src_name, src.type AS src_type, "
        "src.url AS src_url, src.config AS src_config "
        "FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
        "WHERE s.published_at >= ? AND s.body IS NOT NULL AND s.body != '' "
        "ORDER BY s.published_at DESC LIMIT ?",
        (since, limit),
    )
    from .translate import translate_blocks, untranslated

    done = 0
    for row in rows:
        source = {
            "source_id": row.get("source_id") or "",
            "name": row.get("src_name") or "",
            "type": row.get("src_type") or "",
            "url": row.get("src_url") or "",
            "config": load_json(row.get("src_config"), {}),
        }
        cat = _cat_for(source, row.get("content_type") or "article")
        if cat == "paper":
            continue
        blocks = load_json(row.get("body"), [])
        if not isinstance(blocks, list) or not untranslated(blocks):
            continue
        if translate_blocks(blocks, settings, use_llm=False):
            db.update(
                "signals",
                {"signal_id": row["signal_id"]},
                {"body": json.dumps(blocks, ensure_ascii=False)},
            )
            ensure_view(db, settings, row["signal_id"], translate=False, rebuild=True)
            done += 1
    return {"views": len(rows), "translated": done}
