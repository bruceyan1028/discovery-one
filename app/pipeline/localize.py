"""Fill missing Chinese titles and summaries for the board.

The model budget only covers the newest signals of a run, and a fresh Pages
database starts from nothing every day; without this pass most English cards
keep an English title and an English deck. Google Translate covers the rest,
only fields that are actually missing are touched, and a failed call leaves the
stored text as it was.
"""

from __future__ import annotations

import json
from typing import Any

from .. import gtranslate
from ..db import Database
from ..reader.platforms import clean_summary
from ..reader.translate import needs_zh
from ..util import load_json, now_ms

MAX_SUMMARY_CHARS = 1200


def localize_pending(
    db: Database,
    settings: Any,
    *,
    days: int = 30,
    limit: int = 600,
) -> dict[str, Any]:
    if not getattr(settings, "google_translate", True):
        return {"titles": 0, "summaries": 0, "disabled": True}

    since = now_ms() - days * 86400000
    rows = db.query(
        "SELECT signal_id, title, summary, analysis FROM signals "
        "WHERE published_at >= ? ORDER BY published_at DESC LIMIT ?",
        (since, limit),
    )
    analyses: dict[str, dict[str, Any]] = {}
    title_jobs: list[tuple[str, str]] = []
    summary_jobs: list[tuple[str, str]] = []
    for row in rows:
        analysis = load_json(row.get("analysis"), {})
        if not isinstance(analysis, dict):
            analysis = {}
        analyses[row["signal_id"]] = analysis
        title = str(row.get("title") or "").strip()
        if title and not str(analysis.get("title_zh") or "").strip() and needs_zh(title):
            title_jobs.append((row["signal_id"], title))
        summary = clean_summary(row.get("summary") or "")
        if summary and not str(analysis.get("summary_zh") or "").strip() and needs_zh(summary):
            summary_jobs.append((row["signal_id"], summary[:MAX_SUMMARY_CHARS]))

    touched: set[str] = set()
    filled_titles = 0
    if title_jobs:
        translated = gtranslate.translate_texts(
            [text for _, text in title_jobs],
            preserve_terms=True,
        )
        for (signal_id, _), zh in zip(title_jobs, translated, strict=False):
            if not zh:
                continue
            analyses[signal_id]["title_zh"] = zh[:300]
            touched.add(signal_id)
            filled_titles += 1

    filled_summaries = 0
    if summary_jobs:
        translated = gtranslate.translate_texts([text for _, text in summary_jobs])
        for (signal_id, _), zh in zip(summary_jobs, translated, strict=False):
            if not zh:
                continue
            analyses[signal_id]["summary_zh"] = zh[:600]
            touched.add(signal_id)
            filled_summaries += 1

    for signal_id in touched:
        db.update(
            "signals",
            {"signal_id": signal_id},
            {"analysis": json.dumps(analyses[signal_id], ensure_ascii=False, separators=(",", ":"))},
        )
    return {"titles": filled_titles, "summaries": filled_summaries}
