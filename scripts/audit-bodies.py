#!/usr/bin/env python3
"""Audit the article body extraction of every web-page source.

For each source whose reader view is the "网页" essay, sample its most recent
signals from the database, run the production extractor on them, and score the
result so a failing source is visible before it reaches the site:

    OK          body long enough, not boilerplate, first paragraphs distinct
    THIN        body under the production minimum (300 chars)
    EMPTY       no body at all (the reader would fall back to the summary)
    BOILERPLATE most of the body is cookie / newsletter / menu text
    DUPLICATE   two items of the source open with the same paragraph
    NO_SIGNALS  the source produced nothing in the window (see --days)
    COLLECT_FAILED  no signals and the source's last collection errored

Usage:
    DB_URL=sqlite:////tmp/audit.db python scripts/audit-bodies.py
    python scripts/audit-bodies.py --samples 3 --only techcentral-co-za-feed
    python scripts/audit-bodies.py --json /tmp/bodies.json --samples 2
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import db_from_settings  # noqa: E402
from app.reader.extract import extract, fetch_html  # noqa: E402
from app.snapshot import _cat_for  # noqa: E402
from app.util import now_ms  # noqa: E402

MIN_CHARS = 300
THIN_CHARS = 150
NOISE = re.compile(
    r"(cookie|consent|newsletter|subscribe|sign\s*up|accept all|we use|privacy|"
    r"opt[- ]?out|e-?mail inbox|广告|订阅|同意|隐私|关注公众号)",
    re.IGNORECASE,
)
JS_MARKERS = (
    "__NEXT_DATA__",
    "__NUXT__",
    "window.__INITIAL_STATE__",
    'id="root"',
    'id="app"',
    "webpackJsonp",
    "data-reactroot",
)


def web_sources(settings) -> list[dict[str, Any]]:
    rows = json.loads(Path(settings.sources_file).read_text(encoding="utf-8"))
    out = []
    for row in rows:
        source = {
            "source_id": row["source_id"],
            "type": row.get("type") or "",
            "url": row.get("url") or "",
            "config": row.get("config") or {},
        }
        content_type = source["config"].get("content_type") or (
            "page" if source["type"] == "sitemap" else "article"
        )
        if _cat_for(source, content_type) == "article":
            out.append({"row": row, "source": source, "content_type": content_type})
    return out


def _first_paras(blocks: list[dict[str, Any]], n: int = 2) -> list[str]:
    paras = []
    for block in blocks:
        if block.get("t") in ("p", "quote"):
            text = " ".join(str(block.get("text") or "").split())
            if text:
                paras.append(text)
        if len(paras) >= n:
            break
    return paras


def _noise_ratio(blocks: list[dict[str, Any]]) -> float:
    paras = [str(b.get("text") or "") for b in blocks if b.get("t") in ("p", "quote")]
    if not paras:
        return 0.0
    return sum(1 for p in paras if NOISE.search(p)) / len(paras)


def _diagnose_page(url: str, settings) -> dict[str, Any]:
    html = fetch_html(url, settings)
    if not html:
        return {"html": 0, "js_markers": [], "text_chars": 0}
    text = re.sub(r"<[^>]+>", " ", html)
    return {
        "html": len(html),
        "js_markers": [m for m in JS_MARKERS if m in html],
        "text_chars": len(" ".join(text.split())),
    }


def score_source(name: str, items: list[dict[str, Any]]) -> str:
    live = [item for item in items if item["verdict"] != "FETCH_FAIL"]
    if not items:
        return "NO_SIGNALS"
    if not live:
        return "COLLECT_FAILED"
    if any(item["duplicate"] for item in live):
        return "DUPLICATE"
    verdicts = [item["verdict"] for item in live]
    if all(v == "EMPTY" for v in verdicts):
        return "JS_ONLY" if any(item["diag"].get("js_markers") for item in live) else "EMPTY"
    if verdicts.count("BOILERPLATE") > len(verdicts) / 2:
        return "BOILERPLATE"
    if verdicts.count("OK") >= max(1, len(verdicts) - 1):
        return "OK"
    return "THIN"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples", type=int, default=3, help="items per source (default 3)")
    parser.add_argument("--days", type=int, default=14, help="signal window in days, 0 = all time (default 14)")
    parser.add_argument("--only", action="append", default=[], help="source_id to audit (repeatable)")
    parser.add_argument("--json", default="", help="write the full report here")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    settings = get_settings()
    db = db_from_settings(settings)
    since = now_ms() - args.days * 86400000 if args.days > 0 else 0
    sources = web_sources(settings)
    if args.only:
        wanted = set(args.only)
        sources = [s for s in sources if s["row"]["source_id"] in wanted]

    jobs: list[dict[str, Any]] = []
    for entry in sources:
        row = entry["row"]
        signals = db.query(
            "SELECT signal_id, url, title, summary, content_type FROM signals "
            "WHERE source_id = ? AND published_at >= ? AND url IS NOT NULL AND url != '' "
            "ORDER BY published_at DESC LIMIT ?",
            (row["source_id"], since, args.samples),
        )
        health = db.query_one(
            "SELECT last_status, last_error FROM sources WHERE source_id = ?", (row["source_id"],)
        ) or {}
        entry.update(
            name=row["name"],
            source_id=row["source_id"],
            signals=[dict(s) for s in signals],
            health={"status": str(health.get("last_status") or ""), "error": str(health.get("last_error") or "")[:160]},
        )
        jobs.extend({"entry": entry, "signal": signal} for signal in entry["signals"])

    def run(job: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        entry, signal = job["entry"], job["signal"]
        config = entry["source"]["config"]
        got, crash = None, None
        for _ in range(2):  # a page that 521s once usually answers on retry
            try:
                got = extract(
                    str(signal["url"]),
                    settings,
                    signal_id=str(signal["signal_id"]),
                    feed_url=str(entry["source"].get("url") or ""),
                    source_config=config,
                )
                crash = None
            except Exception as exc:  # a crash is a finding, not a reason to stop the audit
                crash = exc
                break
            if got is not None:
                break
        if crash is not None:
            return str(signal["signal_id"]), {
                "url": signal["url"],
                "title": signal["title"],
                "summary_chars": 0,
                "via": f"crash:{type(crash).__name__}",
                "blocks": 0,
                "chars": 0,
                "noise": 0.0,
                "first": [],
                "verdict": "EMPTY",
                "diag": {"error": str(crash)[:200]},
            }
        blocks = got["blocks"] if got else []
        chars = sum(len(str(b.get("text") or "")) for b in blocks) if blocks else 0
        noise = _noise_ratio(blocks) if blocks else 0.0
        verdict = (
            "FETCH_FAIL"
            if got is None
            else "OK"
            if chars >= MIN_CHARS and noise <= 0.5
            else "BOILERPLATE"
            if noise > 0.5 and chars
            else "THIN"
            if chars >= THIN_CHARS
            else "EMPTY"
        )
        diag = _diagnose_page(str(signal["url"]), settings) if verdict in ("EMPTY", "THIN") else {}
        return str(signal["signal_id"]), {
            "url": signal["url"],
            "title": signal["title"],
            "summary_chars": len(str(signal.get("summary") or "")),
            "via": (got or {}).get("via", ""),
            "blocks": len(blocks),
            "chars": chars,
            "noise": round(noise, 2),
            "first": _first_paras(blocks),
            "verdict": verdict,
            "diag": diag,
        }

    results: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for signal_id, result in pool.map(run, jobs):
            results[signal_id] = result

    report = []
    for entry in sources:
        items = []
        for signal in entry["signals"]:
            item = results.get(str(signal["signal_id"]), {})
            if item:
                items.append(item)
        for signal in entry["signals"]:
            if str(signal["signal_id"]) not in results:
                items.append({"verdict": "COLLECT_FAILED", "diag": {}, "first": []})
        # duplicate detection: same opening 80 chars across two items
        seen: dict[str, int] = {}
        # duplicate detection: two stories of one source opening with the same
        # two paragraphs is a layout bug; a shared one-sentence lead is not
        def _signature(item: dict[str, Any]) -> str:
            return " ".join(item.get("first") or [])[:200]

        seen: dict[str, int] = {}
        for item in items:
            item["duplicate"] = False
            if item.get("first"):
                seen[_signature(item)] = seen.get(_signature(item), 0) + 1
        for item in items:
            if item.get("first"):
                item["duplicate"] = seen.get(_signature(item), 0) > 1
        verdict = score_source(entry["name"], items)
        report.append(
            {
                "source_id": entry["source_id"],
                "name": entry["name"],
                "type": entry["row"].get("type"),
                "verdict": verdict,
                "health": entry["health"],
                "items": items,
            }
        )

    order = {"OK": 0, "THIN": 1, "EMPTY": 2, "JS_ONLY": 3, "BOILERPLATE": 4, "DUPLICATE": 5, "COLLECT_FAILED": 6, "NO_SIGNALS": 7}
    report.sort(key=lambda r: (order.get(r["verdict"], 9), r["name"]))
    for row in report:
        detail = " ".join(
            f"{item.get('via') or '-'}:{item.get('chars', 0)}c/{item.get('noise', 0)}n"
            for item in row["items"]
        )
        print(f"{row['verdict']:<14} {row['name'][:32]:<34} {detail}")
    counts: dict[str, int] = {}
    for row in report:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    print("\n" + " ".join(f"{k}={v}" for k, v in sorted(counts.items(), key=lambda kv: order.get(kv[0], 9))))
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"report: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
