"""Model credentials chosen in the workbench, stored beside the data.

The settings page keeps its own browser copy for display; this file is the
bridge that lets the pipeline actually use a key without editing ``.env``.
Env values stay the fallback, so a headless deployment keeps working.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .config import Settings

FILE_NAME = "model.json"


def store_path(settings: Settings) -> Path:
    return settings.data_dir / FILE_NAME


def load(settings: Settings) -> dict[str, Any]:
    path = store_path(settings)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(settings: Settings, values: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "provider": str(values.get("provider") or ""),
        "base_url": str(values.get("base_url") or "").rstrip("/"),
        "model": str(values.get("model") or ""),
        "api_key": str(values.get("api_key") or ""),
    }
    path = store_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return payload


def effective(settings: Settings) -> dict[str, Any]:
    stored = load(settings)
    base = (stored.get("base_url") or settings.llm_base_url or "").rstrip("/")
    model = stored.get("model") or settings.llm_model or ""
    key = stored.get("api_key") or settings.llm_api_key or ""
    return {
        "provider": stored.get("provider") or "",
        "base_url": base,
        "model": model,
        "api_key": key,
        "enabled": bool(base and model),
    }


def models(settings: Settings) -> list[str]:
    """Stored model first, then the env primary list and fallbacks."""
    out: list[str] = []
    for group in (effective(settings)["model"], settings.llm_model, settings.llm_fallback_model):
        for name in (group or "").split(","):
            name = name.strip()
            if name and name not in out:
                out.append(name)
    return out


def masked(settings: Settings) -> dict[str, Any]:
    eff = effective(settings)
    key = eff["api_key"]
    if len(key) > 12:
        masked_key = key[:6] + "…" + key[-4:]
    elif key:
        masked_key = "••••"
    else:
        masked_key = ""
    return {
        "provider": eff["provider"],
        "base_url": eff["base_url"],
        "model": eff["model"],
        "enabled": eff["enabled"],
        "key_set": bool(key),
        "key_masked": masked_key,
    }
