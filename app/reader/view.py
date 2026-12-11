"""Build the reader payload (essay / paper / video / podcast / thread / hn / note)."""

from __future__ import annotations

import json
import re
from typing import Any

from ..config import Settings
from ..covers import view_cover, youtube_cover
from ..db import Database
from ..papers import FLOOR as PAPER_FLOOR
from ..relevance import FLOOR as RELEVANCE_FLOOR
from ..snapshot import CATS, _cat_for, _logo, _mark, _tone
from ..util import format_ms, load_json, map_concurrent, now_ms, truncate
from .extract import EXTRACT_REV, extract, summary_blocks
from .platforms import body_policy, clean_summary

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
    text = " ".join(str(b.get("text") or "") for b in blocks if b.get("t") in ("p", "quote"))
    text = " ".join(text.split())
    ref = " ".join((summary or "").split())
    if not text or not ref:
        return False
    return len(text) <= len(ref) * 1.25 and (ref.startswith(text[:80]) or text.startswith(ref[:80]))


def _norm_heading(text: str) -> str:
    return re.sub(r"[^0-9a-z一-鿿]+", "", (text or "").lower())


def _drop_title_heading(blocks: list[dict[str, Any]], title: str) -> list[dict[str, Any]]:
    """Most sites open the body with the article title as an <h1>.

    That heading repeats the reader's own title and is not a section, so it
    must not become TOC entry 01.
    """
    if not blocks or blocks[0].get("t") != "h":
        return blocks
    heading = _norm_heading(str(blocks[0].get("text") or ""))
    wanted = _norm_heading(title)
    if heading and wanted and (
        heading == wanted
        # PDF titles often carry a footnote ("Thanks: code…") after the title
        or heading.startswith(wanted)
        or (len(heading) >= 8 and heading in wanted and len(heading) >= len(wanted) * 0.6)
    ):
        return blocks[1:]
    return blocks


def _toc(blocks: list[dict[str, Any]], prefix: str) -> list[dict[str, str]]:
    toc = []
    for index, block in enumerate(block for block in blocks if block.get("t") == "h"):
        toc.append(
            {
                "id": f"{prefix}-{index + 1}",
                "num": f"{index + 1:02d}",
                "label": truncate(str(block.get("text") or ""), 40),
            }
        )
    return toc


def _essay_blocks(blocks: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    out = []
    heading = 0
    for block in blocks:
        zh = str(block.get("text_zh") or "")
        if block.get("t") == "h":
            heading += 1
            out.append(
                {
                    "t": "h",
                    "id": f"{prefix}-{heading}",
                    "num": f"{heading:02d}",
                    "title": block.get("text") or "",
                    "title_zh": zh,
                }
            )
        elif block.get("t") == "quote":
            out.append({"t": "quote", "text": block.get("text") or "", "text_zh": zh})
        elif block.get("t") == "img":
            src = str(block.get("src") or "")
            # 仅允许 http(s) 或同站相对路径；JSON 会交给 React 渲染，不在此转义
            if src and (src.startswith(("http://", "https://", "/"))):
                out.append(
                    {
                        "t": "img",
                        "src": src,
                        "alt": str(block.get("alt") or ""),
                        "caption": str(block.get("caption") or ""),
                    }
                )
        else:
            out.append({"t": "p", "text": block.get("text") or "", "text_zh": zh})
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
        elif block.get("t") == "table":
            out.append(
                {
                    "t": "table",
                    "head": [str(c) for c in (block.get("head") or [])],
                    "rows": [[str(c) for c in row] for row in (block.get("rows") or [])],
                    "caption": str(block.get("caption") or ""),
                }
            )
        elif block.get("t") == "img":
            src = str(block.get("src") or "")
            if src and (src.startswith(("http://", "https://", "/"))):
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
    chars = sum(len(str(block.get("text") or "")) for block in blocks)
    minutes = max(1, round(chars / 500)) if chars else 3
    ai = {"points": _points(analysis, summary)}
    topics = [str(item.get("label") or item.get("id") or "") for item in load_json(row.get("topics"), []) if item]
    kind = VIEW_KINDS.get(cat, "essay")

    if kind == "paper":
        paper_body = body_policy("paper", summary, _paper_blocks(_drop_title_heading(blocks, title), row["signal_id"]))
        body_chars = sum(len(str(block.get("text") or "")) for block in paper_body if block.get("t") == "p")
        if not body_chars:
            # nav crumbs ("Search", "Quick links") are not the paper: show the
            # abstract alone rather than a broken body
            paper_body = []
        paper_note = "" if body_chars >= 200 else "正文抓取受限，以下为摘要；点「原文」可阅读全文。"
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
        return {
            "kind": "podcast",
            "logo": _logo(source),
            "show": name,
            "title": title,
            "titleZh": title_zh,
            "meta": published,
            "duration": 0,
            "audio": str(analysis.get("audio") or ""),
            "notes": truncate(summary, 2400),
            "ai": ai,
            "analysis": [],
            "transcript": [],
            "toc": [],
        }
    if kind == "thread":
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
            "tweets": [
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
    if kind == "hn":
        return {
            "kind": "hn",
            "logo": _logo(source),
            "by": name,
            "when": published,
            "points": "",
            "comments": "",
            "link": row.get("url") or "",
            "ask": title,
            "titleZh": title_zh,
            "body": [
                str(block.get("text_zh") or block.get("text") or "")
                for block in blocks
                if block.get("t") == "p"
            ],
            "ai": ai,
            "picks": [],
            "toc": [],
        }
    if kind == "note":
        media = [
            str(item.get("url"))
            for item in (analysis.get("media") or [])
            if isinstance(item, dict) and item.get("url")
        ]
        if not media:
            media = [str(b.get("src")) for b in blocks if b.get("t") == "img" and b.get("src")]
        stats = analysis.get("stats") or {}
        return {
            "kind": "note",
            "logo": _logo(source),
            "author": name,
            "ago": ago,
            "titleZh": title_zh or title,
            "images": media,
            "caption": truncate(_body_text(blocks) or summary, 2000),
            "tags": topics[:8],
            "likes": str(stats.get("likes") or ""),
            "saves": str(stats.get("collects") or ""),
            "ai": ai,
            "toc": [],
        }
    summary_only = _summary_only(blocks, summary)
    body_blocks = _drop_title_heading(blocks, title)
    # real AI points when the model produced them; otherwise the summary's key
    # sentences keep the card populated (it used to be hidden, leaving the
    # reader with no AI summary at all)
    return {
        "kind": "essay",
        "logo": _logo(source),
        "kicker": f"{'公众号' if cat == 'wechat' else '网页'} · {name}",
        "title": title,
        "titleZh": title_zh,
        "deck": truncate(str(analysis.get("summary_zh") or summary), 220),
        "note": "该页面抓取受限，以下为摘要；点「原文」可读全文。" if summary_only else "",
        "initials": _mark(name),
        "author": name,
        "meta": f"{ago} · 约 {minutes} 分钟",
        "ai": {"points": _points(analysis, summary)},
        "blocks": _essay_blocks(body_blocks, row["signal_id"]),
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
    stale = int(row.get("extract_rev") or 0) < EXTRACT_REV
    if not force and not rebuild and row.get("view_meta") and not stale:
        cached = load_json(row.get("view_meta"), {})
        if isinstance(cached, dict) and cached.get("kind"):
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
    if not blocks or (stale and not summary_only and not rebuild):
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
            blocks = got["blocks"] if got else summary_blocks(row.get("summary") or "")
            cover = got.get("cover") if got else None
            status = "ok" if got else "summary"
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
    elif stale:
        # a body that needs no refetch (demo, platform kinds) still records the
        # revision, otherwise it would be reconsidered on every run
        db.update("signals", {"signal_id": signal_id}, {"extract_rev": EXTRACT_REV})

    # paper bodies stay in English (academic text); other kinds get translated
    if translate and not settings.demo_mode and cat != "paper":
        from .translate import translate_blocks

        if translate_blocks(blocks, settings, use_llm=use_llm):
            db.update(
                "signals",
                {"signal_id": signal_id},
                {"body": json.dumps(blocks, ensure_ascii=False)},
            )

    view = build_view(row, blocks, cat=cat, source=source, settings=settings)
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


def _pick_pending(rows: list[dict[str, Any]], limit: int) -> list[str]:
    """Choose extraction targets the way the snapshot chooses articles.

    The old query spent its whole budget on the newest signals regardless of
    whether they would ever reach the board, so most extracted bodies were
    filtered out by the relevance gate and papers never got a turn. Here rows
    are filtered with the same category floors as ``build_snapshot`` and then
    dealt round-robin across categories, so every platform (papers included)
    gets a fair share of the daily budget.
    """
    groups: dict[str, list[str]] = {cat: [] for cat, _ in CATS}
    for row in rows:
        source = {
            "source_id": row.get("source_id") or "",
            "name": row.get("src_name") or "",
            "type": row.get("src_type") or "",
            "config": load_json(row.get("src_config"), {}),
        }
        cat = _cat_for(source, row.get("content_type") or "article")
        floor = PAPER_FLOOR if cat == "paper" else RELEVANCE_FLOOR
        if float(row.get("relevance") or 0) < floor:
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
        "SELECT s.signal_id, s.source_id, s.content_type, s.relevance, s.extract_rev, "
        "src.name AS src_name, src.type AS src_type, src.config AS src_config "
        "FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
        "WHERE s.published_at >= ? "
        "AND (s.extract_status IS NULL OR s.extract_status = '' OR s.extract_status = 'failed' "
        "OR s.extract_rev IS NULL OR s.extract_rev < ?) "
        "ORDER BY s.published_at DESC",
        (since, EXTRACT_REV),
    )
    picked = _pick_pending(rows, limit)
    # page fetches are network-bound: run them concurrently first, then write
    # bodies, translations and views one by one on this thread
    prepared: dict[str, dict[str, Any] | None] = {}
    jobs: list[tuple[str, str, str]] = []
    if picked:
        marks = ",".join("?" for _ in picked)
        detail = {
            row["signal_id"]: row
            for row in db.query(
                "SELECT s.signal_id, s.source_id, s.url, s.body, s.content_type, s.extract_rev, "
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
            body = load_json(row.get("body"), [])
            if isinstance(body, list) and body and int(row.get("extract_rev") or 0) >= EXTRACT_REV:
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
