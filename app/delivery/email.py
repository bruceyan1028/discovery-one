"""SMTP email delivery for the daily digest."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Any

from ..config import Settings
from .digest import render_html, render_markdown
from .errors import DeliveryError


def _recipients(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def send_digest(settings: Settings, digest: dict[str, Any], *, dry_run: bool = False) -> dict[str, Any]:
    if not settings.email_enabled:
        raise DeliveryError("SMTP_HOST and SMTP_TO (plus SMTP_FROM or SMTP_USER) are not configured")
    recipients = _recipients(settings.smtp_to)
    sender = settings.smtp_from or settings.smtp_user
    message = EmailMessage()
    message["Subject"] = digest["title"]
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message.set_content(render_markdown(digest))
    message.add_alternative(render_html(digest), subtype="html")
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "host": settings.smtp_host,
            "port": settings.smtp_port,
            "to": recipients,
            "subject": digest["title"],
            "text": message.get_body(preferencelist=("plain",)).get_content(),
        }

    try:
        if settings.smtp_ssl:
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, timeout=20
            )
        else:
            client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
        with client:
            client.ehlo()
            if settings.smtp_starttls and not settings.smtp_ssl:
                client.starttls()
                client.ehlo()
            if settings.smtp_user:
                client.login(settings.smtp_user, settings.smtp_password)
            client.send_message(message)
        return {"ok": True, "to": recipients, "subject": digest["title"]}
    except (smtplib.SMTPException, OSError, TimeoutError) as exc:
        raise DeliveryError(f"SMTP delivery failed: {exc}") from exc
