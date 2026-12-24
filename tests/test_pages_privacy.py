import json

import pytest

from scripts.pages_privacy import protect


def test_pages_redaction_and_rejection(tmp_path):
    (tmp_path / "index.html").write_text("ok")
    (tmp_path / "data").mkdir()
    path = tmp_path / "data/discovery-one.json"
    path.write_text(json.dumps({"delivery": {"channels": [
        {"id": "feishu", "config": {"app_secret": "private"}, "last": {"detail": "private"}}
    ]}}))
    protect(tmp_path)
    assert json.loads(path.read_text())["delivery"]["channels"] == [{"id": "feishu", "enabled": False}]
    for name in ("conversations.json", "db.sqlite", ".env", "backup.sql", "source.js.map"):
        bad = tmp_path / name
        bad.write_text("{}")
        with pytest.raises(ValueError):
            protect(tmp_path)
        bad.unlink()
    path.write_text(json.dumps({"extra": [{"app_secret": "private"}]}))
    with pytest.raises(ValueError):
        protect(tmp_path)
