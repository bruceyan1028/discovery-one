"""Tagging pipeline: rule-based taxonomy plus optional LLM enrichment."""

from __future__ import annotations

import json
import logging
from typing import Any

from .. import llm
from ..config import Settings
from ..db import Database
from ..taxonomy import Taxonomy, load_taxonomy, tag_text
from ..util import load_json, map_concurrent

log = logging.getLogger("pipeline.tagging")


def analyze_signal(
    db: Database,
    signal: dict[str, Any],
    taxonomy: Taxonomy,
    settings: Settings,
    *,
    use_llm: bool = True,
    llm_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    title = signal.get("title") or ""
    summary = signal.get("summary") or ""
    base = tag_text(title, summary, taxonomy)
    if use_llm and llm_result is None:
        llm_result = llm.enrich(title, summary, taxonomy, settings)

    topic_map = {item["id"]: item for item in base["topics"]}
    entity_map = {item["id"]: item for item in base["entities"]}
    relevance = float(base["relevance"])
    summary_zh = ""
    method = "rules"
    if llm_result:
        method = "rules+llm"
        relevance = max(relevance, float(llm_result.get("relevance") or 0.0))
        summary_zh = llm_result.get("summary_zh") or ""
        for topic_id in llm_result.get("topics") or []:
            topic_map.setdefault(topic_id, {"id": topic_id, "label": taxonomy.topic_label(topic_id)})
        for entity_id in llm_result.get("entities") or []:
            entity_map.setdefault(entity_id, {"id": entity_id, "name": taxonomy.entity_name(entity_id)})

    existing = load_json(signal.get("analysis"), {})
    existing = existing if isinstance(existing, dict) else {}
    existing.pop("pending", None)
    points = (llm_result or {}).get("points")
    if not isinstance(points, list) or not points:
        # keep points from an earlier pass when this call could not produce them
        points = existing.get("ai_points") or []
    analysis = {
        **existing,
        "version": 1,
        "method": method,
        "regions": base["regions"],
        "llm": llm_result,
        "summary_zh": summary_zh or str(existing.get("summary_zh") or ""),
        "title_zh": str((llm_result or {}).get("title_zh") or existing.get("title_zh") or ""),
        "ai_points": [str(point)[:90] for point in points][:3] if isinstance(points, list) else [],
    }
    values = {
        "topics": json.dumps(list(topic_map.values()), ensure_ascii=False, separators=(",", ":")),
        "entities": json.dumps(list(entity_map.values()), ensure_ascii=False, separators=(",", ":")),
        "evidence": json.dumps(base["evidence"], ensure_ascii=False, separators=(",", ":")),
        "regions": ("," + ",".join(base["regions"]) + ",") if base["regions"] else "",
        "relevance": round(relevance, 2),
        "lang": base["lang"],
        "analysis": json.dumps(analysis, ensure_ascii=False, separators=(",", ":")),
    }
    db.update("signals", {"signal_id": signal["signal_id"]}, values)
    return values


def analyze_pending(
    db: Database,
    settings: Settings,
    *,
    limit: int = 2000,
    force: bool = False,
) -> dict[str, Any]:
    taxonomy = load_taxonomy()
    if force:
        rows = db.query(
            "SELECT * FROM signals ORDER BY published_at DESC LIMIT ?",
            (limit,),
        )
    else:
        rows = db.query(
            "SELECT * FROM signals WHERE analysis IS NULL OR analysis='' OR analysis='{}' "
            "OR analysis LIKE ? ORDER BY published_at DESC LIMIT ?",
            ('{"pending":true,%', limit),
        )
    done = 0
    llm_used = 0
    budget = max(0, settings.analyze_budget)
    targets = [(row, settings.llm_enabled and index < budget) for index, row in enumerate(rows)]
    # model calls are network-bound: fetch them concurrently, then write in order
    enrich_rows = [row for row, use_llm in targets if use_llm]
    enriched = map_concurrent(
        lambda row: llm.enrich(
            row.get("title") or "", row.get("summary") or "", taxonomy, settings
        ),
        enrich_rows,
        settings.llm_concurrency,
    )
    fetched = iter(enriched)
    for row, use_llm in targets:
        result = next(fetched) if use_llm else None
        analyze_signal(db, row, taxonomy, settings, use_llm=use_llm, llm_result=result)
        if use_llm:
            llm_used += 1
        done += 1
    log.info("analyzed %s signals (llm=%s, llm_budget=%s)", done, llm_used, budget)
    return {"analyzed": done, "llm": llm_used}
