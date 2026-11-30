"""Onboarding acceptance: trial a candidate, then save it as a source."""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any
from urllib.parse import urlsplit

from ..collectors import collect
from ..config import Settings
from ..db import Database
from ..fetch import FetchError, validate_url
from ..robots import is_allowed_url
from ..util import now_ms, truncate_bytes

log = logging.getLogger("onboarding")

ALLOWED_TYPES = {"rss", "jsonapi", "html_list", "sitemap", "jina", "x_api", "youtube_api", "browser"}


class OnboardingError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "source")[:60]


def _candidate_url(candidate: dict[str, Any]) -> str:
    url = str(candidate.get("url") or "").strip()
    if not url:
        raise OnboardingError("invalid_candidate", "candidate.url is required")
    return url


def run_trial(candidate: dict[str, Any], settings: Settings, *, limit: int = 5) -> dict[str, Any]:
    source_type = str(candidate.get("type") or "").lower()
    if source_type not in ALLOWED_TYPES:
        raise OnboardingError("unsupported_type", f"unsupported source type: {source_type}")
    url = _candidate_url(candidate)
    config = dict(candidate.get("config") or {})
    config["max_items"] = max(1, min(20, limit))
    source = {
        "source_id": "trial",
        "type": source_type,
        "url": url,
        "config": config,
    }
    try:
        items = collect(source, settings)
    except FetchError as exc:
        raise OnboardingError(exc.code, str(exc)) from exc
    except Exception as exc:  # collector errors carry user-facing messages
        raise OnboardingError("trial_failed", f"{type(exc).__name__}: {exc}") from exc
    return {
        "type": source_type,
        "url": url,
        "count": len(items),
        "items": [
            {
                "title": item.title[:180],
                "url": item.url,
                "published": str(item.published or "")[:40],
                "summary": (item.summary or "")[:160],
            }
            for item in items[:limit]
        ],
    }


def save_candidate(
    db: Database,
    candidate: dict[str, Any],
    settings: Settings,
    *,
    name: str | None = None,
    tier: str = "community",
    confirm_license: bool = False,
    enabled: bool = False,
) -> dict[str, Any]:
    if not confirm_license:
        raise OnboardingError(
            "license_not_confirmed",
            "confirm_license must be true: you are responsible for checking the source's terms and robots.txt.",
        )
    source_type = str(candidate.get("type") or "").lower()
    if source_type not in ALLOWED_TYPES:
        raise OnboardingError("unsupported_type", f"unsupported source type: {source_type}")
    url = _candidate_url(candidate)
    validate_url(url, allowed_ports=settings.fetch_allowed_ports)
    if not is_allowed_url(url, settings):
        raise OnboardingError(
            "robots_disallow",
            "robots.txt does not allow this path for our user agent; pick another URL or do not add this source",
        )
    config = dict(candidate.get("config") or {})
    host = urlsplit(url).hostname or "source"
    base_id = f"{_slug(host)[:60]}-{_slug(source_type)[:30]}"
    source_id = base_id
    suffix = 2
    while db.query_one("SELECT source_id FROM sources WHERE source_id=?", (source_id,)):
        source_id = f"{base_id}-{suffix}"
        suffix += 1
    now = now_ms()
    db.insert(
        "sources",
        {
            "source_id": source_id,
            "name": (name or host)[:200],
            "type": source_type,
            "url": url[:1000],
            "tier": tier if tier in {"official", "media", "research", "industry", "government", "policy", "community", "code"} else "community",
            "enabled": 1 if enabled else 0,
            "license": "user-confirmed",
            "notes": "Added through the onboarding agent. Verify terms before enabling.",
            "config": json.dumps(config, ensure_ascii=False),
            "last_fetched_at": 0,
            "last_status": "",
            "last_error": "",
            "created_at": now,
            "updated_at": now,
        },
    )
    db.insert(
        "onboarding_runs",
        {
            "run_id": uuid.uuid4().hex,
            "url": url[:1000],
            "status": "saved",
            "result": json.dumps({"source_id": source_id, "type": source_type}, ensure_ascii=False),
            "created_at": now,
        },
    )
    log.info("saved source %s (%s) enabled=%s", source_id, source_type, enabled)
    return {
        "source_id": source_id,
        "type": source_type,
        "url": url,
        "enabled": bool(enabled),
        "next_steps": ["Run a trial again from the saved source, then enable it."]
        if not enabled
        else ["Source enabled. It will be collected on the next run."],
    }


def record_probe(db: Database, url: str, result: dict[str, Any], status: str = "probed") -> None:
    db.insert(
        "onboarding_runs",
        {
            "run_id": uuid.uuid4().hex,
            "url": url[:1000],
            "status": status,
            "result": truncate_bytes(json.dumps(result, ensure_ascii=False), 60000),
            "created_at": now_ms(),
        },
    )
