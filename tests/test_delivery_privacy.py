import json

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.delivery import panel, storage
from app.delivery.errors import DeliveryError
from app.delivery.migrate import migrate
from app.snapshot import _delivery


@pytest.mark.parametrize("channel,field", [
    ("feishu", "app_secret"), ("wecom", "webhook"), ("dingtalk", "secret"),
    ("dingtalk", "webhook"), ("email", "smtp_password"), ("webhook", "endpoint"),
    ("webhook", "token"),
])
def test_private_delivery(db, settings, channel, field):
    value = "private-" + field
    panel.save_config(db, channel, True, {field: value})
    for empty in ("", "••••"):
        panel.save_config(db, channel, None, {field: empty})
    assert panel.get_config(db, channel)["config"][field] == value
    assert value not in str(db.query("SELECT * FROM delivery_config"))
    assert value not in str(panel.panel_view(db))
    assert all(set(row) == {"id", "name", "enabled"} for row in _delivery(db, settings)["channels"])
    for path in storage.directory().iterdir():
        assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(DeliveryError):
        panel.save_config(db, channel, True, {"unknown": value})


def test_migrate_legacy_and_hide_logs(db, settings):
    cfg = {"app_secret": "legacy-fixture"}
    db.insert("delivery_config", {"channel": "feishu", "config": json.dumps(cfg), "enabled": 1, "updated_at": 0})
    db.insert("delivery_logs", dict(log_id="one", channel="feishu", status="ok", kind="test",
                                    detail=cfg["app_secret"], created_at=1))
    client = TestClient(create_app(settings, database=db))
    for route in ("/api/delivery", "/api/delivery/logs"):
        assert client.get(route).status_code == 401
        res = client.get(route, headers={"Authorization": "Bearer test-token"})
        assert res.status_code == 200 and cfg["app_secret"] not in res.text
    assert migrate(db) == {"legacy_channels": 1, "log_details": 1}
    for _ in range(2):
        assert migrate(db, True) == {"legacy_channels": 0, "log_details": 0}
    assert panel.get_config(db, "feishu")["config"] == cfg
    assert cfg["app_secret"].encode() not in db.options["path"].read_bytes()
    with pytest.raises(DeliveryError):
        storage.load("feishu", '{"private_ref":"../other"}')
