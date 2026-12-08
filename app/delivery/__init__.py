"""Delivery adapters (optional)."""

from .digest import build_digest, render_html, render_markdown
from .email import send_digest as send_email
from .errors import DeliveryError
from .feishu import build_card, send_card, send_daily, tenant_token
from .webhook import send_digest as send_webhook

__all__ = [
    "DeliveryError",
    "build_card",
    "build_digest",
    "render_html",
    "render_markdown",
    "send_card",
    "send_daily",
    "send_email",
    "send_webhook",
    "tenant_token",
]
