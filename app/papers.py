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
from .util import load_json

ARXIV_ID = re.compile(r"arxiv\.org/(?:abs|pdf|html)/([^v/?#]+)")
VENUE = re.compile(
    r"\b(neurips|nips|icml|iclr|acl|emnlp|naacl|coling|cvpr|iccv|eccv|aaai|ijcai|"
    r"kdd|sigir|www|wsdm|recsys|tmlr|jmlr|tpami|tacl|uai|aistats|cikm|mm)\b",
    re.IGNORECASE,
)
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


QUALITY_MIN = 60.0  # arXiv preprints below this quality score are dropped
HEAT_CAP = 500  # upvotes that saturate the community score
TITLE_EXCLUDE = re.compile(r"课件|作业|课程项目|撤稿|withdrawn|retracted", re.IGNORECASE)
CODE_LINK = re.compile(r"github\.com|gitlab\.com|huggingface\.co|github\.io", re.IGNORECASE)
HF_PAPERS = "https://huggingface.co/api/papers"


def signal_score(title: str, summary: str) -> int:
    """Local, network-free salience score (0-100); 50 is a bare submission."""
    text = f"{title or ''}\n{summary or ''}".lower()
    score = 50
    if CODE_LINK.search(text):
        score += 15
    length = len(summary or "")
    if length >= 800:
        score += 5
    elif length < 200:
        score -= 10
    if re.search(r"state[- ]of[- ]the[- ]art|\bsota\b", text):
        score += 12
    if re.search(r"benchmark|leaderboard", text):
        score += 8
    if re.search(r"open[- ]source|released (the )?(code|weights)", text):
        score += 10
    if re.search(r"foundation model|large language model|\bllm\b|multimodal|agentic", text):
        score += 8
    if re.search(r"reasoning|planning|tool[- ]use|rlhf|\bdpo\b|\bgrpo\b|\bmoe\b", text):
        score += 8
    if re.search(r"outperform|surpass|\bbeats?\b", text):
        score += 6
    if VENUE.search(text):
        score += 15
    if re.search(r"lecture|homework|course work|coursework|course project", text):
        score -= 45
    if re.search(r"position paper|extended abstract|preliminary work", text):
        score -= 10
    return max(0, min(100, score))


def title_excluded(title: str) -> bool:
    return bool(TITLE_EXCLUDE.search(title or ""))


def fetch_heat(ids: list[str], settings: Settings) -> dict[str, int]:
    """HF Papers upvotes per arXiv id; a missing profile just means no heat."""
    from concurrent.futures import ThreadPoolExecutor

    def one(ident: str) -> tuple[str, int]:
        url = f"{HF_PAPERS}/{urllib.parse.quote(ident)}"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": settings.fetch_user_agent})
            with urllib.request.urlopen(request, timeout=8) as response:
                payload = json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return ident, 0
        return ident, int(payload.get("upvotes") or 0)

    out: dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for ident, upvotes in pool.map(one, ids):
            out[ident] = upvotes
    return out


def community_score(upvotes: int) -> float:
    if upvotes <= 0:
        return 0.0
    return round(min(100.0, 100.0 * math.log1p(upvotes) / math.log1p(HEAT_CAP)), 1)


def venue_score(meta: dict[str, Any], openalex: dict[str, Any] | None = None) -> tuple[float, str]:
    openalex = openalex or {}
    comment = str(meta.get("comment") or "")
    journal = str(meta.get("journal_ref") or "")
    text = f"{comment} {journal}"
    if VENUE.search(text):
        return 100.0, comment or journal
    if journal:
        return 60.0, journal
    if openalex.get("venue"):
        return 60.0, str(openalex.get("venue"))
    return 20.0, ""


def paper_quality(venue: float, signal: int, community: float, has_heat: bool) -> float:
    if has_heat:
        return round(0.40 * venue + 0.35 * signal + 0.25 * community, 1)
    # no community data yet: renormalize the two observed dimensions
    return round((0.40 * venue + 0.35 * signal) / 0.75, 1)


def qualification(
    meta: dict[str, Any],
    title: str,
    summary: str,
    openalex: dict[str, Any] | None = None,
    *,
    upvotes: int | None = None,
    is_arxiv: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    min_signal = settings.papers_min_signal if settings else 55
    require_heat = settings.arxiv_require_heat if settings else False
    openalex = openalex or {}
    signal = signal_score(title, summary)
    venue, accepted = venue_score(meta, openalex)
    # No upvotes means the community dimension is unknown (most fresh preprints
    # have no Hugging Face page yet), not that it scored zero: renormalize like
    # the production funnel instead of penalising the paper.
    heat_known = int(upvotes or 0) > 0
    community = community_score(int(upvotes or 0))
    quality = paper_quality(venue, signal, community, heat_known)
    retracted = bool(openalex.get("retracted"))

    excluded = ""
    if retracted:
        excluded = "retracted"
    elif title_excluded(title):
        excluded = "title"
    elif is_arxiv and signal < min_signal:
        excluded = "signal"
    elif is_arxiv and require_heat and not accepted and int(upvotes or 0) <= 0:
        excluded = "community"
    elif is_arxiv and quality < QUALITY_MIN:
        excluded = "quality"
    if excluded:
        quality = 0.0

    return {
        "score": round(quality / 100.0, 3),
        "quality": quality,
        "signal": signal,
        "venue": venue,
        "community": community,
        "upvotes": int(upvotes or 0),
        "accepted": accepted,
        "retracted": retracted,
        "excluded": excluded,
        "primary": meta.get("primary") or "",
        "categories": meta.get("categories") or [],
        "citations": int(openalex.get("citations") or 0),
    }


def qualify(db: Database, settings: Settings, *, days: int = 30, use_openalex: bool = False) -> dict[str, Any]:
    import time
    from collections import Counter, defaultdict

    from .util import day_key

    since = int(time.time() * 1000) - days * 86400000
    rows = db.query(
        "SELECT signal_id, title, summary, url, published_at, analysis FROM signals "
        "WHERE published_at >= ? AND url LIKE '%arxiv.org%'",
        (since,),
    )
    pairs = [(row, arxiv_id(row["url"] or "")) for row in rows]
    ids = [ident for _, ident in pairs if ident]
    unique = list(dict.fromkeys(ids))
    meta = fetch_meta(unique, settings)
    heat = fetch_heat(unique, settings) if unique else {}
    # OpenAlex has not indexed fresh preprints (and its anonymous lookups can
    # take a minute): citations are historical enrichment, opt-in only
    openalex = fetch_openalex(unique, settings) if use_openalex else {}

    prepared: dict[str, tuple[dict[str, Any], str, dict[str, Any]]] = {}
    missing = 0
    for row, ident in pairs:
        info = meta.get(ident or "")
        if not info:
            missing += 1
            info = {}  # score from title/summary alone
        prepared[row["signal_id"]] = (
            row,
            ident or "",
            qualification(
                info,
                row["title"] or "",
                row["summary"] or "",
                openalex.get(ident or ""),
                upvotes=heat.get(ident or "", 0),
                is_arxiv=bool(ident),
                settings=settings,
            ),
        )

    # per-day arXiv cap: keep the best N by quality so fresh low-signal
    # preprints cannot crowd out the day's board
    capped = 0
    buckets: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for signal_id, (row, _ident, result) in prepared.items():
        if ident and not result["excluded"]:
            buckets[day_key(int(row["published_at"]), settings.tz)].append((signal_id, result))
    for _day, items in buckets.items():
        items.sort(key=lambda pair: -pair[1]["quality"])
        for _signal_id, result in items[settings.arxiv_max_per_day:]:
            result["excluded"] = "daily_cap"
            result["quality"] = 0.0
            result["score"] = 0.0
            capped += 1

    kept = dropped = 0
    reasons: Counter[str] = Counter()
    for signal_id, (row, _ident, result) in prepared.items():
        analysis = load_json(row["analysis"], {})
        if not isinstance(analysis, dict):
            analysis = {}
        analysis["paper"] = result
        relevance = 0.0 if result["excluded"] else round(0.3 + 0.7 * result["score"], 3)
        db.update(
            "signals",
            {"signal_id": signal_id},
            {
                "relevance": relevance,
                "analysis": json.dumps(analysis, ensure_ascii=False, separators=(",", ":")),
            },
        )
        reasons[result["excluded"] or "kept"] += 1
        if relevance >= FLOOR:
            kept += 1
        else:
            dropped += 1
    return {
        "papers": len(rows),
        "metadata": len(meta),
        "heat": sum(1 for votes in heat.values() if votes > 0),
        "openalex": len(openalex),
        "kept": kept,
        "dropped": dropped,
        "missing_metadata": missing,
        "capped": capped,
        "reasons": dict(reasons),
        "floor": FLOOR,
    }
