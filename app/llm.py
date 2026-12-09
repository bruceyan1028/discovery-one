"""Optional LLM enrichment over an OpenAI-compatible endpoint.

The endpoint is operator-configured (``LLM_BASE_URL``), so it is allowed to be
a private address such as a local model server. This is different from the
source-onboarding path, where URLs come from users and must pass SSRF checks.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from .config import Settings
from .model_settings import effective as effective_model
from .model_settings import models as model_choices
from .taxonomy import Taxonomy

MAX_SUMMARY = 6000


def _post_json(url: str, payload: dict[str, Any], api_key: str, timeout: int = 30) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers=headers,
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def _extract_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except ValueError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
            return value if isinstance(value, dict) else None
        except ValueError:
            return None


def complete_json(
    messages: list[dict[str, str]],
    settings: Settings,
    *,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    timeout: int = 120,
    model: str | None = None,
) -> dict[str, Any] | None:
    """One JSON-mode call to the configured endpoint; None on any failure."""
    eff = effective_model(settings)
    if not eff["enabled"]:
        return None
    payload = {
        "model": model or eff["model"],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": messages,
    }
    url = f"{eff['base_url']}/chat/completions"
    try:
        response = _post_json(url, payload, eff["api_key"], timeout=timeout)
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    return _extract_json(str(content))


def enrich(
    title: str,
    summary: str,
    taxonomy: Taxonomy,
    settings: Settings,
) -> dict[str, Any] | None:
    """Return validated LLM tags, or None when unavailable/misconfigured."""
    eff = effective_model(settings)
    if not eff["enabled"]:
        return None

    topic_ids = [t["id"] for t in taxonomy.topics]
    entity_ids = [e["id"] for e in taxonomy.entities]
    prompt = {
        "title": title,
        "summary": (summary or "")[:MAX_SUMMARY],
        "allowed_topics": topic_ids,
        "allowed_entities": entity_ids,
    }
    payload = {
        "model": eff["model"],
        "temperature": 0,
        "max_tokens": 1200,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "You tag AI industry news for a curated intelligence site. "
                    "Return strict JSON with keys: topics (array of allowed ids), "
                    "entities (array of allowed ids), relevance (number 0-1), "
                    "summary_zh (one short Chinese summary, empty if not needed), "
                    "title_zh (a faithful Chinese translation of the title; keep product "
                    "and company names in their usual Latin form, e.g. Qwen4-35B-A3B), "
                    "points (an array of 2-3 very short Chinese takeaways for the reader's "
                    "AI summary card, each under 40 characters; facts from the summary, "
                    "not a restatement of the title; empty when the summary is too thin). "
                    "Only use ids from the allowed lists. Do not invent facts."
                ),
            },
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
        ],
    }
    url = f"{eff['base_url']}/chat/completions"
    parsed = None
    for model_name in model_choices(settings) or [eff["model"]]:
        payload["model"] = model_name
        try:
            response = _post_json(url, payload, eff["api_key"])
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, urllib.error.URLError, TimeoutError, ValueError, OSError):
            continue
        parsed = _extract_json(str(content))
        if parsed:
            break
    if not parsed:
        return None

    topics = [str(t) for t in parsed.get("topics") or [] if str(t) in topic_ids][:8]
    entities = [str(e) for e in parsed.get("entities") or [] if str(e) in entity_ids][:8]
    try:
        relevance = max(0.0, min(1.0, float(parsed.get("relevance") or 0.0)))
    except (TypeError, ValueError):
        relevance = 0.0
    summary_zh = str(parsed.get("summary_zh") or "").strip()[:300]
    title_zh = str(parsed.get("title_zh") or "").strip()[:300]
    points = [
        str(point).strip()[:90]
        for point in (parsed.get("points") or [])
        if str(point).strip()
    ][:3] if isinstance(parsed.get("points"), list) else []
    if not topics and not entities and not relevance and not title_zh and not points:
        return None
    return {
        "topics": topics,
        "entities": entities,
        "relevance": round(relevance, 2),
        "summary_zh": summary_zh,
        "title_zh": title_zh,
        "points": points,
    }
