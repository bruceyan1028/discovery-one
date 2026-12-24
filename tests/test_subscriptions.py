from __future__ import annotations

from fastapi.testclient import TestClient

from app import subscriptions
from app.api import create_app
from app.delivery import panel
from app.delivery.errors import DeliveryError
from tests.conftest import make_settings

AUTH = {"Authorization": "Bearer test-token"}


def test_source_switch_persists(seeded_db):
    source_id = seeded_db.query_one("SELECT source_id FROM sources LIMIT 1")["source_id"]
    subscriptions.set_source(seeded_db, source_id, False)
    assert subscriptions.state(seeded_db)["sources"][source_id] is False
    subscriptions.set_source(seeded_db, source_id, True)
    assert subscriptions.state(seeded_db)["sources"][source_id] is True


def test_unknown_ids_are_rejected(seeded_db):
    try:
        subscriptions.set_source(seeded_db, "nope", True)
    except subscriptions.SubscriptionError:
        pass
    else:
        raise AssertionError("expected SubscriptionError")
    try:
        subscriptions.set_channel(seeded_db, "nope", True)
    except subscriptions.SubscriptionError:
        pass
    else:
        raise AssertionError("expected SubscriptionError")


def test_bulk_by_platform(seeded_db):
    from app.query import list_sources
    from app.snapshot import _platform

    group = [s["source_id"] for s in list_sources(seeded_db) if _platform(s) == "article"]
    others = [s["source_id"] for s in list_sources(seeded_db) if _platform(s) != "article"]
    before = subscriptions.state(seeded_db)["sources"]

    result = subscriptions.set_sources(seeded_db, False, platform="article")
    assert result["changed"] == len(group) > 0
    after = subscriptions.state(seeded_db)["sources"]
    assert all(after[sid] is False for sid in group)
    # sources outside the platform are untouched
    assert all(after[sid] == before[sid] for sid in others)


def test_source_platform_override(seeded_db):
    from app.query import list_sources
    from app.snapshot import _platform

    source_id = seeded_db.query_one("SELECT source_id FROM sources LIMIT 1")["source_id"]
    auto = _platform(next(s for s in list_sources(seeded_db) if s["source_id"] == source_id))

    target = "paper" if auto != "paper" else "video"
    result = subscriptions.set_platform(seeded_db, source_id, target)
    assert result["platform"] == target
    assert result["effective"] == target
    moved = next(s for s in list_sources(seeded_db) if s["source_id"] == source_id)
    assert _platform(moved) == target
    assert moved["config"]["platform"] == target

    cleared = subscriptions.set_platform(seeded_db, source_id, None)
    assert cleared["platform"] is None
    assert cleared["effective"] == auto
    back = next(s for s in list_sources(seeded_db) if s["source_id"] == source_id)
    assert "platform" not in back["config"]


def test_source_platform_rejects_unknown(seeded_db):
    source_id = seeded_db.query_one("SELECT source_id FROM sources LIMIT 1")["source_id"]
    for bad in ("bogus", "ARTICLE"):
        try:
            subscriptions.set_platform(seeded_db, source_id, bad)
        except subscriptions.SubscriptionError:
            pass
        else:
            raise AssertionError(f"expected SubscriptionError for {bad}")
    try:
        subscriptions.set_platform(seeded_db, "nope", "paper")
    except subscriptions.SubscriptionError:
        pass
    else:
        raise AssertionError("expected SubscriptionError for an unknown source")


def test_platform_api_and_source_rows(tmp_path, seeded_db):
    settings = make_settings(tmp_path, admin_token="test-token")
    client = TestClient(create_app(settings, database=seeded_db))

    rows = client.get("/api/sources").json()["sources"]
    assert rows and all("platform" in row and "platform_override" in row for row in rows)
    source_id = rows[0]["source_id"]
    assert rows[0]["platform_override"] is None

    assert client.post(f"/api/sources/{source_id}/platform", json={"platform": "paper"}).status_code == 401
    ok = client.post(
        f"/api/sources/{source_id}/platform", json={"platform": "paper"}, headers=AUTH
    )
    assert ok.status_code == 200 and ok.json()["effective"] == "paper"
    updated = next(r for r in client.get("/api/sources").json()["sources"] if r["source_id"] == source_id)
    assert updated["platform"] == "paper" and updated["platform_override"] == "paper"

    clear = client.post(f"/api/sources/{source_id}/platform", json={"platform": None}, headers=AUTH)
    assert clear.status_code == 200 and clear.json()["platform"] is None

    bad = client.post(f"/api/sources/{source_id}/platform", json={"platform": "bogus"}, headers=AUTH)
    assert bad.status_code == 400
    missing = client.post("/api/sources/nope/platform", json={"platform": "paper"}, headers=AUTH)
    assert missing.status_code == 404


def test_channel_pause_keeps_memberships(seeded_db):
    before = seeded_db.query_one("SELECT COUNT(*) AS n FROM channel_entries")["n"]
    subscriptions.set_channel(seeded_db, "legal", False)
    assert subscriptions.state(seeded_db)["channels"]["legal"] is False
    assert seeded_db.query_one("SELECT COUNT(*) AS n FROM channel_entries")["n"] == before
    subscriptions.set_channel(seeded_db, "legal", True)
    assert subscriptions.state(seeded_db)["channels"]["legal"] is True


def test_subscription_api_needs_admin(tmp_path, seeded_db):
    settings = make_settings(tmp_path, admin_token="test-token")
    client = TestClient(create_app(settings, database=seeded_db))

    assert client.get("/api/subscriptions").status_code == 200
    denied = client.post("/api/channels/legal/subscribe", json={"enabled": False})
    assert denied.status_code == 401

    ok = client.post("/api/channels/legal/subscribe", json={"enabled": False}, headers=AUTH)
    assert ok.status_code == 200
    assert client.get("/api/subscriptions").json()["channels"]["legal"] is False

    missing = client.post("/api/sources/nope/toggle", json={"enabled": True}, headers=AUTH)
    assert missing.status_code == 404

    bulk = client.post("/api/sources/bulk", json={"enabled": False, "platform": "article"}, headers=AUTH)
    assert bulk.status_code == 200
    assert bulk.json()["changed"] > 0
    bad = client.post("/api/sources/bulk", json={"enabled": True}, headers=AUTH)
    assert bad.status_code == 400


def test_delivery_config_masks_secrets_and_keeps_them(seeded_db):
    panel.save_config(seeded_db, "webhook", True, {"endpoint": "https://hooks.example.com/x", "token": "secret-token-123456"})
    view = {item["id"]: item for item in panel.panel_view(seeded_db)}
    assert view["webhook"]["enabled"] is True
    assert "secret-token-123456" not in str(view["webhook"])

    # an empty secret keeps the stored one
    panel.save_config(seeded_db, "webhook", None, {"endpoint": "https://hooks.example.com/y", "token": ""})
    stored = panel.get_config(seeded_db, "webhook")
    assert stored["config"]["token"] == "secret-token-123456"
    assert stored["config"]["endpoint"] == "https://hooks.example.com/y"


def test_unknown_delivery_channel(seeded_db):
    try:
        panel.save_config(seeded_db, "sms", True, {})
    except DeliveryError:
        pass
    else:
        raise AssertionError("expected DeliveryError")


def test_failed_send_is_logged(tmp_path, seeded_db):
    settings = make_settings(tmp_path, admin_token="test-token")
    client = TestClient(create_app(settings, database=seeded_db))

    # dingtalk without a webhook cannot send: the failure must still be recorded
    response = client.post("/api/delivery/dingtalk/test", headers=AUTH)
    assert response.status_code == 200
    assert response.json()["status"] == "failed"

    logs = client.get("/api/delivery/logs", headers=AUTH).json()["logs"]
    assert logs and logs[0]["channel"] == "dingtalk" and logs[0]["status"] == "failed"

    channels = {item["id"]: item for item in client.get("/api/delivery", headers=AUTH).json()["channels"]}
    assert channels["dingtalk"]["last"]["status"] == "failed"

    assert client.post("/api/delivery/sms/test", headers=AUTH).status_code == 400
    assert client.post("/api/delivery/dingtalk/test").status_code == 401
