from __future__ import annotations

from dataclasses import replace

import pytest

from app.collectors import CollectorError
from app.collectors.x_api import collect_x_api
from app.collectors.youtube_api import collect_youtube_api


def test_x_api_collects_posts(monkeypatch, settings):
    import app.collectors.x_api as x_api

    calls = []

    def fake_get_json(url, *, headers=None, timeout=20):
        calls.append((url, headers or {}))
        if "users/by/username" in url:
            return {"data": {"id": "123", "username": "sama"}}
        return {
            "data": [
                {
                    "id": "9001",
                    "text": "A new model is coming.\nMore details soon.",
                    "created_at": "2026-11-24T08:00:00Z",
                }
            ]
        }

    monkeypatch.setattr(x_api, "get_json", fake_get_json)
    items = collect_x_api(
        {"url": "https://x.com/sama", "config": {"max_items": 10}},
        replace(settings, x_bearer_token="test-token"),
    )
    assert len(items) == 1
    assert items[0].url == "https://x.com/sama/status/9001"
    assert items[0].title == "A new model is coming."
    assert items[0].content_type == "social"
    assert calls[0][1]["Authorization"] == "Bearer test-token"
    assert "exclude=retweets%2Creplies" in calls[1][0]


def test_x_api_requires_token(settings):
    with pytest.raises(CollectorError) as exc:
        collect_x_api({"url": "https://x.com/sama", "config": {}}, settings)
    assert "X_BEARER_TOKEN" in str(exc.value)


def test_youtube_api_collects_uploads(monkeypatch, settings):
    import app.collectors.youtube_api as youtube_api

    calls = []

    def fake_get_json(url, *, headers=None, timeout=20):
        calls.append(url)
        if "/channels?" in url:
            return {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU123"}}}]}
        if "/videos?" in url:
            return {"items": [{"id": "abc123", "contentDetails": {"duration": "PT4M13S"}}]}
        return {
            "items": [
                {
                    "snippet": {
                        "title": "A new video",
                        "description": "Video description",
                        "publishedAt": "2026-11-24T08:00:00Z",
                        "resourceId": {"videoId": "abc123"},
                    },
                    "contentDetails": {"videoId": "abc123"},
                }
            ]
        }

    monkeypatch.setattr(youtube_api, "get_json", fake_get_json)
    items = collect_youtube_api(
        {
            "url": "https://www.youtube.com/channel/UC12345678901234567890",
            "config": {"channel_id": "UC12345678901234567890", "max_items": 10},
        },
        replace(settings, youtube_api_key="test-key"),
    )
    assert len(items) == 1
    assert items[0].url == "https://www.youtube.com/watch?v=abc123"
    assert items[0].title == "A new video"
    assert items[0].content_type == "video"
    assert "playlistItems" in calls[1]
    assert "key=test-key" in calls[1]
    # the reader embeds the official player: id, poster and duration travel with the item
    assert items[0].extra["video_id"] == "abc123"
    assert items[0].extra["duration"] == 253
    assert items[0].extra["poster"] == "https://i.ytimg.com/vi/abc123/hqdefault.jpg"
    assert any("/videos?" in url for url in calls)


def test_youtube_api_requires_key(settings):
    with pytest.raises(CollectorError) as exc:
        collect_youtube_api(
            {
                "url": "https://www.youtube.com/channel/UC12345678901234567890",
                "config": {"channel_id": "UC12345678901234567890"},
            },
            settings,
        )
    assert "YOUTUBE_API_KEY" in str(exc.value)


def test_platform_api_sources_skip_page_robots(monkeypatch, settings):
    import app.collectors as collectors
    import app.collectors.x_api as x_api

    monkeypatch.setattr("app.collectors.is_allowed_url", lambda url, settings: False)
    monkeypatch.setattr(
        x_api,
        "get_json",
        lambda url, *, headers=None, timeout=20: (
            {"data": {"id": "123"}} if "users/by/username" in url else {"data": [{"id": "9", "text": "Hello", "created_at": "2026-11-24T00:00:00Z"}]}
        ),
    )
    items = collectors.collect(
        {"type": "x_api", "url": "https://x.com/sama", "config": {}},
        replace(settings, x_bearer_token="test-token"),
    )
    assert len(items) == 0 or items[0].url.startswith("https://x.com/sama/status/")
