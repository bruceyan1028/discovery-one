"""Delivery panel: per-channel config, test sends, manual pushes and the send log."""

from __future__ import annotations

import dataclasses
import json
import urllib.request
from typing import Any

from ..config import Settings
from ..db import Database
from ..util import now_ms, sha256
from . import email as email_delivery
from . import feishu, storage, webhook
from .digest import build_digest
from .errors import DeliveryError

CHANNELS = ("feishu", "dingtalk", "wecom", "email", "webhook")
SECRET_KEYS = storage.SECRET_KEYS


def get_config(db: Database, channel: str) -> dict[str, Any]:
    row = db.query_one("SELECT enabled, config FROM delivery_config WHERE channel=?", (channel,))
    if not row:
        return {"enabled": False, "config": {}}
    cfg = storage.load(channel, row["config"])
    return {"enabled": bool(row["enabled"]), "config": cfg if isinstance(cfg, dict) else {}}


def save_config(db: Database, channel: str, enabled: bool | None, config: dict[str, Any] | None) -> None:
    if channel not in CHANNELS:
        raise DeliveryError(f"unknown channel: {channel}")
    current = get_config(db, channel)
    merged = dict(current["config"])
    for key, value in (config or {}).items():
        # an empty secret keeps the stored one, so the page can edit the rest
        if key in SECRET_KEYS and (not str(value or "").strip() or value == "••••" or "…" in str(value)):
            continue
        merged[str(key)] = value
    if config is None and db.query_one("SELECT 1 FROM delivery_config WHERE channel=?", (channel,)):
        if enabled is not None:
            db.update("delivery_config", {"channel": channel}, {"enabled": int(enabled), "updated_at": now_ms()})
        return
    db_value = storage.store(channel, merged)
    db.upsert(
        "delivery_config",
        {"channel": channel},
        {
            "enabled": 1 if (current["enabled"] if enabled is None else enabled) else 0,
            "config": db_value,
            "updated_at": now_ms(),
        },
    )


def last_result(db: Database, channel: str) -> dict[str, Any] | None:
    return db.query_one(
        "SELECT kind, status, '' AS detail, created_at FROM delivery_logs WHERE channel=? "
        "ORDER BY created_at DESC LIMIT 1",
        (channel,),
    )


def panel_view(db: Database) -> list[dict[str, Any]]:
    out = []
    for channel in CHANNELS:
        item = get_config(db, channel)
        cfg = {
            key: (("••••" if value else "") if key in SECRET_KEYS else value)
            for key, value in item["config"].items()
        }
        out.append({"id": channel, "enabled": item["enabled"], "config": cfg, "last": last_result(db, channel)})
    return out


def logs(db: Database, limit: int = 30) -> list[dict[str, Any]]:
    return db.query(
        "SELECT log_id, channel, kind, status, '' AS detail, created_at FROM delivery_logs "
        "ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )


def _settings_for(db: Database, settings: Settings, channel: str) -> Settings:
    cfg = get_config(db, channel)["config"]
    if channel == "webhook" and cfg.get("endpoint"):
        return dataclasses.replace(settings, webhook_url=str(cfg["endpoint"]))
    if channel == "feishu":
        fields = {
            "feishu_app_id": cfg.get("app_id"),
            "feishu_app_secret": cfg.get("app_secret"),
            "feishu_chat_id": cfg.get("chat_id"),
        }
        values = {key: str(value) for key, value in fields.items() if value}
        return dataclasses.replace(settings, **values) if values else settings
    if channel == "email":
        fields = {
            "smtp_host": cfg.get("smtp_host"),
            "smtp_user": cfg.get("smtp_user"),
            "smtp_password": cfg.get("smtp_password"),
            "smtp_from": cfg.get("smtp_from"),
            "smtp_to": cfg.get("smtp_to"),
        }
        values = {key: str(value) for key, value in fields.items() if value}
        if cfg.get("smtp_port"):
            values["smtp_port"] = int(cfg["smtp_port"])
        return dataclasses.replace(settings, **values)
    return settings


def _dingtalk_signed(url: str, secret: str) -> str:
    """DingTalk custom robots with 加签 put timestamp+sign on the webhook URL."""
    import base64
    import hashlib
    import hmac
    import time
    from urllib.parse import quote_plus

    timestamp = str(int(time.time() * 1000))
    digest = hmac.new(secret.encode("utf-8"), f"{timestamp}\n{secret}".encode("utf-8"), hashlib.sha256).digest()
    sign = quote_plus(base64.b64encode(digest))
    joiner = "&" if "?" in url else "?"
    return f"{url}{joiner}timestamp={timestamp}&sign={sign}"


def _post_markdown(url: str, digest: dict[str, Any], channel: str, *, secret: str = "") -> dict[str, Any]:
    lines = [f"**{digest['title']}**"] + [
        f"- [{item['title']}]({item['url']}) · {item['source']}" for item in digest["items"][:12]
    ]
    text = "\n".join(lines)
    if channel == "dingtalk":
        if secret:
            url = _dingtalk_signed(url, secret)
        body = {"msgtype": "markdown", "markdown": {"title": digest["title"], "text": text}}
    else:
        body = {"msgtype": "markdown", "markdown": {"content": text}}
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return {"status": response.status}
    except (OSError, ValueError) as exc:
        raise DeliveryError(f"{channel} request failed: {exc}") from exc


def _dispatch(db: Database, settings: Settings, channel: str, digest: dict[str, Any]) -> dict[str, Any]:
    scoped = _settings_for(db, settings, channel)
    if channel == "feishu":
        return feishu.send_daily(db, scoped)
    if channel == "webhook":
        return webhook.send_digest(scoped, digest, token=str(get_config(db, "webhook")["config"].get("token") or ""))
    if channel == "email":
        return email_delivery.send_digest(scoped, digest)
    url = str(get_config(db, channel)["config"].get("webhook") or "")
    if not url:
        raise DeliveryError(f"{channel} has no webhook configured")
    secret = str(get_config(db, channel)["config"].get("secret") or "")
    return _post_markdown(url, digest, channel, secret=secret)


def send(db: Database, settings: Settings, channel: str, kind: str = "test") -> dict[str, Any]:
    if channel not in CHANNELS:
        raise DeliveryError(f"unknown channel: {channel}")
    digest = build_digest(db, settings, limit=6 if kind == "test" else 12)
    status, detail = "ok", ""
    try:
        _dispatch(db, settings, channel, digest)
    except DeliveryError:
        status = "failed"
    db.insert(
        "delivery_logs",
        {
            "log_id": sha256(f"{channel}|{kind}|{now_ms()}")[:32],
            "channel": channel,
            "kind": kind,
            "status": status,
            "detail": detail,
            "created_at": now_ms(),
        },
    )
    return {"channel": channel, "kind": kind, "status": status, "detail": detail}


def push_enabled(db: Database, settings: Settings) -> list[dict[str, Any]]:
    return [send(db, settings, channel, "manual") for channel in CHANNELS if get_config(db, channel)["enabled"]]
