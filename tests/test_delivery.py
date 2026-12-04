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


def test_webhook_token_becomes_bearer(monkeypatch, seeded_db, settings):
    settings = replace(settings, webhook_url="https://hooks.example.test/discovery")
    seen = {}

    class Response:
        status = 200

        def read(self, _size=-1):
            return b"ok"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        seen["request"] = request
        return Response()

    import app.delivery.webhook as webhook

    monkeypatch.setattr(webhook.urllib.request, "urlopen", fake_urlopen)
    send_webhook(settings, build_digest(seeded_db, settings, limit=2), token="sk_live_123")
    assert seen["request"].get_header("Authorization") == "Bearer sk_live_123"

    seen.clear()
    send_webhook(settings, build_digest(seeded_db, settings, limit=2))
    assert seen["request"].get_header("Authorization") is None


def test_feishu_config_from_panel(seeded_db, settings):
    from app.delivery import panel

    panel.save_config(
        seeded_db,
        "feishu",
        True,
        {"app_id": "cli_a1", "app_secret": "sec_a1", "chat_id": "oc_group"},
    )
    scoped = panel._settings_for(seeded_db, settings, "feishu")
    assert scoped.feishu_app_id == "cli_a1"
    assert scoped.feishu_chat_id == "oc_group"
    # the enablement property follows the panel config, not the process env
    assert scoped.feishu_enabled is True


def test_dingtalk_signature(monkeypatch, seeded_db, settings):
    from app.delivery import panel

    captured = {}

    class Response:
        status = 200

        def read(self, _size=-1):
            return b'{"errcode":0}'

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        return Response()

    monkeypatch.setattr(panel.urllib.request, "urlopen", fake_urlopen)
    panel.save_config(
        seeded_db, "dingtalk", True, {"webhook": "https://oapi.dingtalk.com/robot/send?access_token=t", "secret": "SECabc"}
    )
    result = panel.send(seeded_db, settings, "dingtalk", "test")
    assert result["status"] == "ok"
    assert "timestamp=" in captured["url"] and "sign=" in captured["url"]
    assert captured["url"].startswith("https://oapi.dingtalk.com/robot/send?access_token=t&timestamp=")

    # without a secret the URL goes out unsigned (clear it in the row directly:
    # save_config keeps a stored secret when the field is omitted)
    panel.save_config(seeded_db, "dingtalk", True, {"webhook": "https://oapi.dingtalk.com/robot/send?access_token=t2"})
    seeded_db.update(
        "delivery_config",
        {"channel": "dingtalk"},
        {"config": '{"webhook": "https://oapi.dingtalk.com/robot/send?access_token=t2"}'},
    )
    captured.clear()
    assert panel.send(seeded_db, settings, "dingtalk", "test")["status"] == "ok"
    assert "sign=" not in captured["url"]
