from __future__ import annotations

from app import audio


def test_enclosure_url_plays_without_fetching(monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("a media URL should not be fetched")

    monkeypatch.setattr(audio, "safe_get", fail)
    url = "https://cdn.example.com/2026/episode.m4a?token=1"
    assert audio.resolve(url, None)["audio"] == url
    # the second call is served from the in-memory cache
    assert audio.resolve(url, None) == {"audio": url, "cached": True}


def test_audio_content_type_returns_the_final_url(monkeypatch):
    class Result:
        status = 200
        url = "https://cdn.example.com/final.mp3"
        content_type = "audio/mpeg"
        body = b""

    monkeypatch.setattr(audio, "safe_get", lambda *_args, **_kwargs: Result())
    assert audio.resolve("https://show.example.com/download/123", None)["audio"] == Result.url


def test_og_audio_is_resolved_against_the_page():
    html = '<meta property="og:audio" content="/media/episode.mp3">'
    assert audio._from_html("https://show.example.com/episodes/1", html) == (
        "https://show.example.com/media/episode.mp3"
    )


def test_click_tracker_jt_query_is_unwrapped(monkeypatch):
    monkeypatch.setattr(
        audio,
        "safe_get",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("should not fetch")),
    )
    real = "https://aod.example.com/storages/episode.m4a"
    tracker = f"https://jt.example.com//episode.m4a?channel=rss&album_id=1&jt={real}"
    assert audio.resolve(tracker, None)["audio"] == real
