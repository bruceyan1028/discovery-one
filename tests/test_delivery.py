from __future__ import annotations

from dataclasses import replace

from app.delivery.digest import build_digest, render_html, render_markdown
from app.delivery.email import send_digest as send_email
from app.delivery.webhook import send_digest as send_webhook


def test_digest_contains_items(seeded_db, settings):
    digest = build_digest(seeded_db, settings, limit=5)
    assert digest["count"] > 0
    assert len(digest["items"]) <= 5
    assert "Discovery Lite" in digest["title"]
    assert digest["items"][0]["title"]
    assert "Discovery Lite" in render_markdown(digest)
    assert "<html>" in render_html(digest)


def test_webhook_dry_run(seeded_db, settings):
    settings = replace(settings, webhook_url="https://hooks.example.test/discovery")
    result = send_webhook(settings, build_digest(seeded_db, settings, limit=3), dry_run=True)
    assert result["ok"] is True
    assert result["dry_run"] is True
    assert result["host"] == "hooks.example.test"
    assert result["payload"]["event"] == "discovery_lite.daily"
    assert result["payload"]["text"]


def test_webhook_posts_payload(monkeypatch, seeded_db, settings):
    settings = replace(settings, webhook_url="https://hooks.example.test/discovery")
    seen = {}

    class Response:
        status = 204

        def read(self, _size=-1):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        seen["request"] = request
        seen["timeout"] = timeout
        return Response()

    import app.delivery.webhook as webhook

    monkeypatch.setattr(webhook.urllib.request, "urlopen", fake_urlopen)
    result = send_webhook(settings, build_digest(seeded_db, settings, limit=2))
    assert result["ok"] is True
    assert result["status"] == 204
    assert seen["request"].method == "POST"
    assert b"discovery_lite.daily" in seen["request"].data


def test_email_dry_run(seeded_db, settings):
    settings = replace(
        settings,
        smtp_host="smtp.example.test",
        smtp_to="a@example.test, b@example.test",
        smtp_from="bot@example.test",
    )
    result = send_email(settings, build_digest(seeded_db, settings, limit=2), dry_run=True)
    assert result["ok"] is True
    assert result["to"] == ["a@example.test", "b@example.test"]
    assert "Discovery Lite" in result["subject"]
    assert "只含标题" in result["text"]


def test_email_sends_message(monkeypatch, seeded_db, settings):
    settings = replace(
        settings,
        smtp_host="smtp.example.test",
        smtp_to="a@example.test",
        smtp_from="bot@example.test",
        smtp_starttls=False,
    )
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["host"] = host
            sent["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            return None

        def starttls(self):
            sent["starttls"] = True

        def login(self, user, password):
            sent["login"] = user

        def send_message(self, message):
            sent["message"] = message

    import app.delivery.email as email

    monkeypatch.setattr(email.smtplib, "SMTP", FakeSMTP)
    result = send_email(settings, build_digest(seeded_db, settings, limit=2))
    assert result["ok"] is True
    assert sent["host"] == "smtp.example.test"
    assert sent["message"]["To"] == "a@example.test"
