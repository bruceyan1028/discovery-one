"""Optional Feishu delivery adapter.

Requires a self-built Feishu app with the bot / message-send permission. The
app's send scope is usually limited to its own tenant; cross-tenant groups need
admin enablement and per-group relationships, which this project does not
automate. Cards contain titles, short excerpts and outbound links only.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from ..config import Settings
from ..db import Database
from ..query import list_channels, search_signals
from ..util import day_key, now_ms, truncate

log = logging.getLogger("feishu")

TOKEN_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
MESSAGE_URL = "https://open.feishu.cn/open-apis/im/v1/messages"


class DeliveryError(RuntimeError):
    pass


def _post_json(url: str, payload: dict[str, Any], *, token: str = "", timeout: int = 20) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "DiscoveryLiteBot/0.1",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise DeliveryError(f"Feishu HTTP {exc.code}: {body}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DeliveryError(f"Feishu network error: {exc}") from exc
    except ValueError as exc:
        raise DeliveryError(f"Feishu returned invalid JSON: {exc}") from exc


def tenant_token(settings: Settings) -> str:
    if not (settings.feishu_app_id and settings.feishu_app_secret):
        raise DeliveryError("FEISHU_APP_ID / FEISHU_APP_SECRET are not configured")
    payload = _post_json(
        TOKEN_URL,
        {"app_id": settings.feishu_app_id, "app_secret": settings.feishu_app_secret},
    )
    if payload.get("code") != 0:
        raise DeliveryError(f"Feishu token error: {payload.get('code')} {payload.get('msg')}")
    return str(payload.get("tenant_access_token") or "")


def _md_link(title: str, url: str) -> str:
    safe_title = (title or "").replace("[", "［").replace("]", "］")
    return f"[{safe_title}]({url})" if url else safe_title


def build_card(db: Database, settings: Settings, *, limit: int = 6) -> dict[str, Any]:
    since = now_ms() - 86400000
    channels = [channel["channel_id"] for channel in list_channels(db) if channel["status"] == "active"]
    seen: set[str] = set()
    items: list[tuple[dict[str, Any], str]] = []
    for channel_id in channels:
        result = search_signals(
            db, settings=settings, channel=channel_id, since=since, limit=limit, compact=True
        )
        for signal in result["signals"]:
            if signal["signal_id"] in seen:
                continue
            seen.add(signal["signal_id"])
            items.append((signal, channel_id))
        if len(items) >= limit:
            break

    elements: list[dict[str, Any]] = []
    for signal, _channel_id in items[:limit]:
        source = (signal.get("source") or {}).get("name") or ""
        lines = [
            f"**{_md_link(signal['title'], signal.get('url', ''))}**",
            f"{source} · {signal.get('published_at', '')}",
        ]
        summary = truncate(signal.get("summary", ""), 90)
        if summary:
            lines.append(summary)
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": "\n".join(lines)}})
    if not elements:
        elements.append({"tag": "div", "text": {"tag": "plain_text", "content": "这个时间窗内没有匹配的信号。"}})
    elements.append({"tag": "hr"})
    elements.append(
        {
            "tag": "note",
            "elements": [
                {
                    "tag": "plain_text",
                    "content": f"Discovery Lite · {day_key(now_ms(), settings.tz)} · 只含标题、摘要与原文链接",
                }
            ],
        }
    )
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "template": "orange",
            "title": {"tag": "plain_text", "content": f"Discovery Lite 日报 · {day_key(now_ms(), settings.tz)}"},
        },
        "elements": elements,
    }


def send_card(settings: Settings, card: dict[str, Any], *, token: str | None = None) -> dict[str, Any]:
    if not settings.feishu_chat_id:
        raise DeliveryError("FEISHU_CHAT_ID is not configured")
    token = token or tenant_token(settings)
    payload = _post_json(
        f"{MESSAGE_URL}?receive_id_type=chat_id",
        {
            "receive_id": settings.feishu_chat_id,
            "msg_type": "interactive",
            "content": json.dumps(card, ensure_ascii=False),
        },
        token=token,
    )
    if payload.get("code") != 0:
        raise DeliveryError(f"Feishu send error: {payload.get('code')} {payload.get('msg')}")
    message_id = (payload.get("data") or {}).get("message_id", "")
    log.info("sent Feishu card %s", message_id)
    return {"ok": True, "message_id": message_id}


def send_daily(db: Database, settings: Settings, *, dry_run: bool = False) -> dict[str, Any]:
    card = build_card(db, settings)
    if dry_run:
        return {"ok": True, "dry_run": True, "card": card}
    return send_card(settings, card)
