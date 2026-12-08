"""Small JSON client shared by platform API collectors."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from . import CollectorError


def get_json(url: str, *, headers: dict[str, str] | None = None, timeout: int = 20) -> dict[str, Any]:
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise CollectorError(f"platform_http: HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise CollectorError(f"platform_network: {exc}") from exc
    try:
        payload = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise CollectorError(f"platform_json: {exc}") from exc
    if not isinstance(payload, dict):
        raise CollectorError("platform_json: response is not an object")
    return payload
