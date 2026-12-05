"""Local admin token: env wins, otherwise a generated token kept beside the data.

Demo installs should not make the user invent a token before the write
endpoints (onboarding, channel toggles, model settings) work, so the first API
start creates one under ``data/admin_token`` (0600).
"""

from __future__ import annotations

import logging
import secrets
from pathlib import Path

from .config import Settings

log = logging.getLogger("admin_token")
FILE_NAME = "admin_token"


def token_path(settings: Settings) -> Path:
    return settings.data_dir / FILE_NAME


def load_or_create(settings: Settings) -> str:
    if settings.admin_token:
        return settings.admin_token
    path = token_path(settings)
    try:
        if path.is_file():
            existing = path.read_text(encoding="utf-8").strip()
            if existing:
                return existing
    except OSError:
        pass

    token = secrets.token_urlsafe(24)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(token + "\n", encoding="utf-8")
        path.chmod(0o600)
        log.warning("generated admin token: %s (stored at %s)", token, path)
    except OSError as exc:
        log.warning("could not persist admin token (%s); using it for this process only", exc)
    return token
