from __future__ import annotations

from app.collectors import RawItem
from app.social import cap_for, filter_items, keep_item, score_item
from tests.conftest import make_settings


def post(text: str, title: str | None = None) -> RawItem:
    return RawItem(
        title=title or text.splitlines()[0][:120],
        summary=text,
        url="https://x.com/acct/status/1",
        content_type="social",
        guid="1",
    )


def source(config: dict | None = None) -> dict:
    return {"source_id": "x-a", "type": "x_api", "config": config or {}}


def test_short_small_talk_is_dropped(tmp_path):
    settings = make_settings(tmp_path)
    assert not keep_item(post("lol this is wild"), settings)
    assert not keep_item(post("哈哈哈哈太强了"), settings)


def test_short_post_with_link_or_number_survives(tmp_path):
    settings = make_settings(tmp_path)
    assert keep_item(post("benchmark now live https://example.com/report"), settings)
    assert keep_item(post("context window doubled to 2M tokens"), settings)


def test_noise_without_an_event_word_is_dropped(tmp_path):
    settings = make_settings(tmp_path)
    assert not keep_item(post("giveaway time, retweet to win a GPU"), settings)
    assert keep_item(post("we released the new open-source model today"), settings)


def test_event_posts_outscore_chatter():
    assert score_item(post("We released a new open-source model"), "p0") > score_item(
        post("Thinking about the future of alignment research"), "p0"
    )


def test_cap_prefers_priority_and_honors_config(tmp_path):
    settings = make_settings(tmp_path)
    items = [
        post(f"We shipped model v{i} with https://example.com/{i} and 3x speedup")
        for i in range(8)
    ]
    kept = filter_items(items, source(), settings)
    assert len(kept) == settings.x_daily_cap_p0

    kept = filter_items(items, source({"daily_cap": 1}), settings)
    assert len(kept) == 1
    assert cap_for(source({"priority": "p1"}), settings) == settings.x_daily_cap
