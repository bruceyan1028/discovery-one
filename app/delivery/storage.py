"""Separate delivery configuration from database dumps and site exports."""
import json
import os
import re
import secrets
from pathlib import Path

from ..private_files import write_private
from .errors import DeliveryError

FIELDS = {
    "feishu": {"app_id", "app_secret", "chat_id"},
    "dingtalk": {"webhook", "secret"},
    "wecom": {"webhook"},
    "webhook": {"endpoint", "token"},
    "email": {"smtp_host", "smtp_user", "smtp_port", "smtp_password", "smtp_from", "smtp_to"},
}
SECRET_KEYS = {"app_secret", "webhook", "endpoint", "secret", "token", "smtp_password", "password"}


def directory() -> Path:
    root = Path(os.environ.get("D1_DELIVERY_DIR") or Path.home() / ".config/discovery-one/delivery")
    if not root.is_absolute() or root.is_symlink():
        raise DeliveryError("Invalid private delivery directory")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = root.stat()
    if info.st_mode & 0o077 or info.st_uid != os.geteuid():
        raise DeliveryError("Private delivery directory must be owner-only (0700)")
    return root


def validate(channel, cfg):
    if channel not in FIELDS or not isinstance(cfg, dict) or cfg.keys() - FIELDS[channel]:
        raise DeliveryError("Unsupported delivery fields")
    if any(not isinstance(v, (str, int)) for v in cfg.values()):
        raise DeliveryError("Unsupported delivery value")
    return cfg


def load(channel, raw):
    try:
        cfg = json.loads(raw or "{}")
        if isinstance(cfg, dict) and set(cfg) == {"private_ref"}:
            ref = cfg["private_ref"]
            if channel not in FIELDS or not isinstance(ref, str) or not re.fullmatch("[a-f0-9]{32}", ref):
                raise DeliveryError("Invalid private reference")
            path = directory() / f"{channel}-{ref}.json"
            if path.is_symlink() or path.stat().st_mode & 0o077 or path.stat().st_uid != os.geteuid():
                raise DeliveryError("Unsafe private delivery file")
            cfg = json.loads(path.read_text(encoding="utf-8"))
        return validate(channel, cfg)
    except (ValueError, OSError, TypeError):
        raise DeliveryError("Cannot load private delivery configuration") from None


def store(channel, cfg):
    validate(channel, cfg)
    if not cfg:
        return "{}"
    # Write a new version first. Failed DB updates leave the old reference usable.
    ref = secrets.token_hex(16)
    raw = json.dumps({"private_ref": ref})
    try:
        write_private(directory() / f"{channel}-{ref}.json", json.dumps(cfg))
    except OSError:
        raise DeliveryError("Cannot persist private delivery configuration") from None
    if load(channel, raw) != cfg:
        raise DeliveryError("Private configuration verification failed")
    return raw
