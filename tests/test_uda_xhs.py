from __future__ import annotations

import hashlib
import json

from app.pipeline import uda_xhs


class _FakeDb:
    def __init__(self):
        self.rows = {}
        self.updates = []

    def query_one(self, sql, params=()):
        return self.rows.get(params[0])

    def insert(self, table, values):
        self.rows[values["source_id"]] = dict(values)

    def update(self, table, keys, values):
        self.updates.append((keys, values))
        row = self.rows.get(keys["source_id"])
        if row is not None:
            row.update(values)


def _payload(rows):
    return ("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n").encode()


def _record(**overrides):
    record = {
        "content_id": "0123456789abcdef01234567",
        "title": "小红书上的 AI 笔记",
        "text": "这是一篇关于模型实测的笔记",
        "published_at": "2026-12-08T03:00:00Z",
        "author": {"nickname": "硅基观察", "user_id": "u1"},
        "metrics": {"likes": 12, "comments": 3},
        "tags": ["AI", "模型"],
    }
    record.update(overrides)
    return record


def test_row_to_item_maps_uda_record():
    item = uda_xhs.row_to_item(_record(), {"source_id": "discovery-one-xhs-a", "display_name": "A"})
    assert item is not None
    assert item.guid == "xhs:0123456789abcdef01234567"
    assert item.url == "https://www.xiaohongshu.com/explore/0123456789abcdef01234567"
    assert item.title == "小红书上的 AI 笔记"
    assert item.summary.startswith("这是一篇关于模型实测的笔记")
    assert "话题：AI、模型" in item.summary
    assert item.extra["likes"] == 12
    assert item.extra["author"] == "硅基观察"


def test_note_reader_keeps_ordered_public_media_and_metrics(settings):
    from app.reader.view import build_view

    record = _record(media=[
        {"media_type": "image", "order": 2, "url": "http://images.xhscdn.com/last"},
        {"media_type": "image", "order": 1, "url": "https://images.xhscdn.com/first"},
        {"media_type": "image", "order": 3, "url": "https://example.org/photo?signature=temporary"},
        {"media_type": "video", "url": "https://media.xhscdn.com/movie.mp4", "duration_ms": 32000},
    ], metrics={"likes": "1.2万", "comments": 0})
    note = uda_xhs.row_to_item(record, {})
    row = {"title": note.title, "url": note.url, "analysis": json.dumps(note.extra)}
    view = build_view(row, [], cat="xhs", source={"name": "小红书"}, settings=settings)
    assert view["kind"] == "note" and view["author"] == "硅基观察"
    assert view["images"] == ["https://images.xhscdn.com/first", "https://images.xhscdn.com/last"]
    assert view["video"] == {"src": "https://media.xhscdn.com/movie.mp4", "duration": 32,
                             "poster": view["images"][0]}
    assert (view["likes"], view["comments"], view["saves"]) == ("12000", "0", "")
    assert view["caption"] == record["text"] and view["tags"] == ["AI", "模型"]


def test_row_to_item_requires_note_id_or_content():
    assert uda_xhs.row_to_item({"title": "x", "text": "y", "published_at": "2026-12-08T03:00:00Z"}, {}) is None
    assert (
        uda_xhs.row_to_item(
            _record(content_id="", url="", title="", text="", published_at="2026-12-08T03:00:00Z"), {}
        )
        is None
    )


def test_row_to_item_derives_note_id_from_url():
    row = _record(content_id="", url="https://www.xiaohongshu.com/explore/0123456789abcdef01234567?xsec_token=x")
    item = uda_xhs.row_to_item(row, {})
    assert item is not None
    assert item.guid == "xhs:0123456789abcdef01234567"


def test_ensure_source_registers_uda_account():
    db = _FakeDb()
    source = uda_xhs.ensure_source(
        db, {"source_id": "discovery-one-xhs-a", "name": "小红书 · A", "display_name": "A"}
    )
    assert source["type"] == "uda_xhs"
    assert source["config"]["platform"] == "xhs"
    assert source["config"]["cadence_minutes"] == 1440
    assert db.rows["discovery-one-xhs-a"]["enabled"] == 1


def test_process_batch_stores_then_acks(monkeypatch, settings, db):
    settings = settings.__class__(**{**settings.__dict__, "uda_api_token": "t"})
    payload = _payload([_record()])
    batch = {
        "batch_id": "b1",
        "state": "produced",
        "object_path": "discovery-one/xhs/b1",
        "record_count": 1,
        "checksum": hashlib.sha256(payload).hexdigest(),
    }
    acked: list[dict] = []
    monkeypatch.setattr(uda_xhs, "fetch_object", lambda *args, **kwargs: payload)
    monkeypatch.setattr(uda_xhs, "ack_batch", lambda *args, **kwargs: acked.append(args[2]) or {"cursor_advanced": True})
    monkeypatch.setattr(uda_xhs, "replay_batch", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("no replay")))

    source = uda_xhs.ensure_source(db, {"source_id": "discovery-one-xhs-a", "name": "小红书 · A"})
    result = uda_xhs.process_batch(db, settings, source, batch)

    assert result["status"] == "ok"
    assert result["new"] == 1
    assert acked == [batch]
    row = db.query_one("SELECT COUNT(*) AS n FROM signals")
    assert row["n"] == 1


def test_process_batch_rejects_checksum_mismatch(monkeypatch, settings, db):
    settings = settings.__class__(**{**settings.__dict__, "uda_api_token": "t"})
    payload = _payload([_record()])
    batch = {
        "batch_id": "b1",
        "state": "produced",
        "object_path": "discovery-one/xhs/b1",
        "record_count": 1,
        "checksum": "0" * 64,
    }
    replayed: list[str] = []
    monkeypatch.setattr(uda_xhs, "fetch_object", lambda *args, **kwargs: payload)
    monkeypatch.setattr(uda_xhs, "ack_batch", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("no ack")))
    monkeypatch.setattr(uda_xhs, "replay_batch", lambda _s, _sid, bid, reason, **kwargs: replayed.append(bid))

    source = uda_xhs.ensure_source(db, {"source_id": "discovery-one-xhs-a", "name": "小红书 · A"})
    result = uda_xhs.process_batch(db, settings, source, batch)

    assert result["status"] == "rejected"
    assert replayed == ["b1"]
    assert db.query_one("SELECT COUNT(*) AS n FROM signals")["n"] == 0


def test_process_batch_checksum_fallback_ingests_and_discards(monkeypatch, settings, db):
    settings = settings.__class__(**{**settings.__dict__, "uda_api_token": "t", "uda_checksum_fallback": True})
    payload = _payload([_record()])
    batch = {
        "batch_id": "b1",
        "state": "produced",
        "object_path": "discovery-one/xhs/b1",
        "record_count": 1,
        "checksum": "0" * 64,
    }
    discarded: list[str] = []
    monkeypatch.setattr(uda_xhs, "fetch_object", lambda *args, **kwargs: payload)
    monkeypatch.setattr(uda_xhs, "ack_batch", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("no ack")))
    monkeypatch.setattr(uda_xhs, "discard_batch", lambda _s, _sid, bid, reason, **kwargs: discarded.append(bid))

    source = uda_xhs.ensure_source(db, {"source_id": "discovery-one-xhs-a", "name": "小红书 · A"})
    result = uda_xhs.process_batch(db, settings, source, batch)

    assert result["status"] == "ok"
    assert result["checksum_fallback"] is True
    assert discarded == ["b1"]
    assert db.query_one("SELECT COUNT(*) AS n FROM signals")["n"] == 1


def test_ingest_without_token_is_a_noop(settings, db):
    assert uda_xhs.ingest_uda_xhs(db, settings) == {
        "enabled": False,
        "reason": "UDA_API_TOKEN 未配置",
    }


def test_collect_all_defers_uda_sources(db, settings, monkeypatch):
    import app.pipeline.collect as collect_module

    fetched: list[str] = []
    monkeypatch.setattr(
        collect_module,
        "collect",
        lambda source, settings: fetched.append(source["source_id"]) or [],
    )
    uda_xhs.ensure_source(db, {"source_id": "discovery-one-xhs-a", "name": "小红书 · A"})
    result = collect_module.collect_all(db, settings)
    assert result["deferred_sources"] == ["discovery-one-xhs-a"]
    assert fetched == []
