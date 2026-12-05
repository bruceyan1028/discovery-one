"""Paper-specific inclusion rules (arXiv metadata → quality → relevance).

arXiv feeds are already AI categories, so the real question is quality, not
"is it AI": a preprint with an accepted venue, from a core AI category, and
with real AI vocabulary is trustworthy; a bare submission in a peripheral
category is not. The arXiv API gives comment / journal_ref / categories in one
batched call, which is enough to score each paper without a model.
"""

from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

from .config import Settings
from .db import Database
from .relevance import rule_score
from .util import load_json

ARXIV_ID = re.compile(r"arxiv\.org/(?:abs|pdf|html)/([^v/?#]+)")
VENUE = re.compile(
    r"\b(neurips|nips|icml|iclr|acl|emnlp|naacl|coling|cvpr|iccv|eccv|aaai|ijcai|"
    r"kdd|sigir|www|wsdm|recsys|tmlr|jmlr|tpami|tacl|uai|aistats|cikm|mm)\b",
    re.IGNORECASE,
)
CORE = {"cs.AI": 0.32, "cs.CL": 0.32, "cs.LG": 0.27, "cs.CV": 0.25}
API = "https://export.arxiv.org/api/query"
OPENALEX = "https://api.openalex.org/works"
BATCH = 40
FLOOR = 0.55  # keep venue-accepted papers and preprints with real AI vocabulary


def arxiv_id(url: str) -> str | None:
    match = ARXIV_ID.search(url or "")
    return match.group(1) if match else None


def _ns(tag: str) -> str:
    return f"{{http://www.w3.org/2005/Atom}}{tag}"


def fetch_meta(ids: list[str], settings: Settings) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for start in range(0, len(ids), BATCH):
        chunk = ids[start : start + BATCH]
        url = f"{API}?id_list={','.join(chunk)}&max_results={len(chunk)}"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": settings.fetch_user_agent})
            with urllib.request.urlopen(request, timeout=30) as response:
                root = ET.fromstring(response.read())
        except (urllib.error.URLError, TimeoutError, OSError, ET.ParseError):
            continue
        for entry in root.findall(_ns("entry")):
            raw_id = (entry.findtext(_ns("id")) or "").rstrip("/")
            ident = raw_id.rsplit("/", 1)[-1].split("v")[0] if raw_id else ""
            if not ident:
                continue
            primary = entry.find("{http://arxiv.org/schemas/atom}primary_category")
            out[ident] = {
                "primary": primary.get("term") if primary is not None else "",
                "categories": [
                    c.get("term")
                    for c in entry.findall("{http://arxiv.org/schemas/atom}category")
                    if c.get("term")
                ],
                "comment": " ".join((entry.findtext("{http://arxiv.org/schemas/atom}comment") or "").split())[:200],
                "journal_ref": " ".join((entry.findtext("{http://arxiv.org/schemas/atom}journal_ref") or "").split())[:120],
            }
    return out


def fetch_openalex(ids: list[str], settings: Settings) -> dict[str, dict[str, Any]]:
    """Cited-by / venue / retraction per arXiv id (OpenAlex returns the
    published DOI, not the arXiv one, so each id is looked up on its own).
    Anonymous OpenAlex has a shared daily budget; a slow or throttled lookup
    is skipped quietly and the paper simply keeps its other signals."""
    from concurrent.futures import ThreadPoolExecutor

    def one(ident: str) -> tuple[str, dict[str, Any] | None]:
        url = f"{OPENALEX}?filter=doi:10.48550/arxiv.{ident}&per-page=1"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": settings.fetch_user_agent})
            with urllib.request.urlopen(request, timeout=8) as response:
                payload = json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return ident, None
        results = payload.get("results") or []
        if not results:
            return ident, None
        work = results[0]
        location = (work.get("primary_location") or {}).get("source") or {}
        return ident, {
            "citations": int(work.get("cited_by_count") or 0),
            "venue": str(location.get("display_name") or ""),
            "retracted": bool(work.get("is_retracted")),
        }

    out: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for ident, info in pool.map(one, ids):
            if info is not None:
                out[ident] = info
    return out


def paper_score(meta: dict[str, Any], title: str, summary: str, openalex: dict[str, Any] | None = None) -> float:
    openalex = openalex or {}
    if openalex.get("retracted"):
        return 0.0
    base = CORE.get(str(meta.get("primary") or ""), 0.15)
    comment = str(meta.get("comment") or "")
    journal = str(meta.get("journal_ref") or "")
    venue = 0.40 if VENUE.search(comment) or VENUE.search(journal) or openalex.get("venue") else 0.0
    journal_bonus = 0.30 if journal and not venue else 0.0
    citations = int(openalex.get("citations") or 0)
    citation_bonus = min(0.20, 0.20 * math.log10(1 + citations) / math.log10(101)) if citations else 0.0
    lexicon = min(1.0, rule_score(title or "", summary or "", None, None) / 0.9)
    return round(min(1.0, base + venue + journal_bonus + citation_bonus + lexicon * 0.15), 3)


def qualification(
    meta: dict[str, Any], title: str, summary: str, openalex: dict[str, Any] | None = None
) -> dict[str, Any]:
    openalex = openalex or {}
    score = paper_score(meta, title, summary, openalex)
    comment = str(meta.get("comment") or "")
    journal = str(meta.get("journal_ref") or "")
    accepted = ""
    if VENUE.search(comment):
        accepted = comment
    elif journal:
        accepted = journal
    return {
        "score": score,
        "accepted": accepted or (str(openalex.get("venue") or "") if openalex.get("venue") else ""),
        "citations": int(openalex.get("citations") or 0),
        "retracted": bool(openalex.get("retracted")),
        "primary": meta.get("primary") or "",
        "categories": meta.get("categories") or [],
    }


def qualify(db: Database, settings: Settings, *, days: int = 30, use_openalex: bool = False) -> dict[str, Any]:
    import time

    since = int(time.time() * 1000) - days * 86400000
    rows = db.query(
        "SELECT signal_id, title, summary, url, analysis FROM signals "
        "WHERE published_at >= ? AND url LIKE '%arxiv.org%'",
        (since,),
    )
    pairs = [(row, arxiv_id(row["url"] or "")) for row in rows]
    ids = [ident for _, ident in pairs if ident]
    unique = list(dict.fromkeys(ids))
    meta = fetch_meta(unique, settings)
    # OpenAlex has not indexed fresh preprints (and its anonymous lookups can
    # take a minute): citations are historical enrichment, opt-in only
    openalex = fetch_openalex(unique, settings) if use_openalex else {}

    kept = dropped = missing = 0
    for row, ident in pairs:
        info = meta.get(ident or "")
        if not info:
            missing += 1
            info = {}  # score from title/summary alone
        result = qualification(info, row["title"] or "", row["summary"] or "", openalex.get(ident or ""))
        analysis = load_json(row["analysis"], {})
        if not isinstance(analysis, dict):
            analysis = {}
        analysis["paper"] = result
        relevance = round(0.3 + 0.7 * result["score"], 3)
        db.update(
            "signals",
            {"signal_id": row["signal_id"]},
            {
                "relevance": relevance,
                "analysis": json.dumps(analysis, ensure_ascii=False, separators=(",", ":")),
            },
        )
        if relevance >= FLOOR:
            kept += 1
        else:
            dropped += 1
    return {
        "papers": len(rows),
        "metadata": len(meta),
        "openalex": len(openalex),
        "kept": kept,
        "dropped": dropped,
        "missing_metadata": missing,
        "floor": FLOOR,
    }
