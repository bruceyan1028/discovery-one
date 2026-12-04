"""Generic Webhook delivery.

The payload includes a Markdown body plus the structured digest. The extra
``text`` / ``content`` keys make the same request usable by Slack and Discord
incoming webhooks without a separate adapter.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from ..config import Settings
from .digest import render_markdown
from .errors import DeliveryError


def build_payload(digest: dict[str, Any]) -> dict[str, Any]:
    markdown = render_markdown(digest)
    return {
        "event": "discovery_lite.daily",
        "title": digest["title"],
        "generated_at": digest["generated_at"],
        "text": markdown,
        "content": markdown,
        "digest": digest,
    }


def send_digest(
    settings: Settings, digest: dict[str, Any], *, dry_run: bool = False, token: str = ""
) -> dict[str, Any]:
    if not settings.webhook_url:
        raise DeliveryError("WEBHOOK_URL is not configured")
    parsed = urlsplit(settings.webhook_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise DeliveryError("WEBHOOK_URL must be an http(s) URL")
    payload = build_payload(digest)
    if dry_run:
        return {"ok": True, "dry_run": True, "host": parsed.hostname, "payload": payload}

    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "DiscoveryLiteBot/0.1",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        settings.webhook_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.webhook_timeout) as response:
            body = response.read(500).decode("utf-8", errors="replace")
            return {"ok": True, "status": response.status, "body": body}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        raise DeliveryError(f"Webhook HTTP {exc.code}: {body}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DeliveryError(f"Webhook network error: {exc}") from exc
