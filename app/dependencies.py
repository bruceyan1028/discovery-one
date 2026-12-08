"""Runtime-editable integration settings (the 系统配置 panel).

Values live in ``data/dependencies.json`` (0600) and overlay the environment:
a key saved in the panel wins over ``.env`` without a restart, while ``.env``
stays the fallback for headless deployments. Secrets are masked on read and an
empty secret on save keeps the stored one, the same rule as the model bridge.
"""

from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path
from typing import Any

from .config import Settings

FILE_NAME = "dependencies.json"

# store key -> (Settings attribute or None, label, secret, placeholder)
FIELDS: dict[str, tuple[str | None, str, bool, str]] = {
    "jina_base": ("jina_base_url", "Jina 基础地址", False, "https://r.jina.ai"),
    "jina_api_key": ("jina_api_key", "Jina API Key", True, ""),
    "x_api_base": ("x_api_base", "X API 地址", False, "https://api.x.com/2"),
    "x_bearer_token": ("x_bearer_token", "X Bearer Token", True, ""),
    "youtube_api_key": ("youtube_api_key", "YouTube API Key", True, ""),
    "stock_api_base": (None, "股票行情接口", False, "https://qt.gtimg.cn"),
    "stock_api_key": (None, "行情接口 Key（可选）", True, ""),
}

GROUPS: list[tuple[str, list[str]]] = [
    ("采集与检索", ["jina_base", "jina_api_key", "x_api_base", "x_bearer_token", "youtube_api_key"]),
    ("行情", ["stock_api_base", "stock_api_key"]),
]


def store_path(settings: Settings) -> Path:
    return Path(settings.data_dir) / FILE_NAME


def load(settings: Settings) -> dict[str, str]:
    path = store_path(settings)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items() if k in FIELDS and v not in (None, "")}


def save(settings: Settings, values: dict[str, Any]) -> dict[str, str]:
    current = load(settings)
    for key, value in values.items():
        if key not in FIELDS:
            continue
        text = str(value or "").strip()
        if not text:
            continue  # an empty secret keeps the stored one
        current[key] = text
    path = store_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return current


def clear(settings: Settings, key: str) -> dict[str, str]:
    current = load(settings)
    current.pop(key, None)
    path = store_path(settings)
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return current


def apply(settings: Settings) -> Settings:
    """Overlay the stored values on the environment-derived settings."""
    stored = load(settings)
    if not stored:
        return settings
    changes = {}
    for key, value in stored.items():
        attr = FIELDS[key][0]
        if attr:
            changes[attr] = value
    return dataclasses.replace(settings, **changes) if changes else settings


def _mask(value: str) -> str:
    if not value:
        return ""
    return value[:4] + "…" + value[-3:] if len(value) > 10 else "••••"


def masked(settings: Settings) -> dict[str, Any]:
    stored = load(settings)
    groups = []
    for label, keys in GROUPS:
        items = []
        for key in keys:
            attr, name, secret, placeholder = FIELDS[key]
            effective = stored.get(key) or (getattr(settings, attr, "") if attr else "")
            items.append(
                {
                    "key": key,
                    "label": name,
                    "secret": secret,
                    "placeholder": placeholder,
                    "set": bool(effective),
                    "value": "" if secret else (effective or ""),
                    "masked": _mask(effective) if secret else "",
                }
            )
        groups.append({"label": label, "items": items})
    return {"groups": groups}
