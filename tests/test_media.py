from __future__ import annotations

import io

from PIL import Image

from app.reader import media
from tests.conftest import make_settings


def _jpeg(width: int = 2000, height: int = 3000) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), "#c96a2e").save(buf, "JPEG")
    return buf.getvalue()


def test_cache_note_media_bakes_images_and_keeps_gradients(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    app_dir = settings.site_dir / "app"
    app_dir.mkdir(parents=True)
    stale = app_dir / "media" / "xhs" / "gone" / "1.webp"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")

    monkeypatch.setattr(media, "_download", lambda url, settings: _jpeg())
    article = {
        "id": "note1",
        "view": {
            "kind": "note",
            "images": ["https://sns.example/1.jpg", "linear-gradient(160deg, #000, #fff)"],
        },
    }
    stats = media.cache_note_media([article], settings)

    images = article["view"]["images"]
    assert images[0] == "media/xhs/note1/1.webp"
    assert images[1].startswith("linear-gradient")
    baked = app_dir / images[0]
    assert baked.is_file()
    with Image.open(baked) as img:
        assert img.format == "WEBP"
        assert img.width == media.MAX_WIDTH
    # media for notes no longer on the board is removed
    assert not stale.parent.exists()
    assert stats["notes"] == 1


def test_cache_note_media_keeps_remote_url_when_download_fails(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    (settings.site_dir / "app").mkdir(parents=True)
    monkeypatch.setattr(media, "_download", lambda url, settings: None)
    article = {"id": "note2", "view": {"kind": "note", "images": ["https://sns.example/x.jpg"]}}

    media.cache_note_media([article], settings)

    assert article["view"]["images"] == ["https://sns.example/x.jpg"]
