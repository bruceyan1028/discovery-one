import pytest

from scripts import pages_assets, pages_stocks
from scripts.pages_assets import read, save


def test_source_icon_in_split_feed_and_daily(tmp_path):
    logo = "logos/sources/jmlr.ico"
    (tmp_path / logo).parent.mkdir(parents=True)
    (tmp_path / logo).touch()
    card = {"source": "JMLR", "url": "https://www.jmlr.org/", "logo": ""}
    feed = tmp_path / "data/articles/paper.json"
    index = tmp_path / "data/discovery-one.json"
    save(feed, [card])
    save(index, {"articles": [card], "daily": {"top": [{"sources": [{"name": "JMLR"}]}]}})
    day = tmp_path / "data/daily/2026-01-31.json"
    save(day, {"date": "2026-01-31", "top": [{"id": "", "source": "JMLR", "logo": ""}, {"source": "Other"}]})
    pages_assets.sources(tmp_path)
    assert read(feed)[0]["logo"] == logo
    assert read(index)["articles"][0]["logo"] == logo
    assert read(index)["daily"]["top"][0]["sources"][0]["logo"] == logo
    assert read(day)["top"][0]["logo"] == logo
    assert read(day)["top"][1]["logo"] == ""


def test_market_snapshot_and_failed_refresh(tmp_path, monkeypatch):
    index = tmp_path / "discovery-one.json"
    save(index, {"daily": {"top": [1]}})
    monkeypatch.setattr(
        pages_stocks,
        "market_quotes",
        lambda m: {
            "stocks": [{"code": m}],
            "updated_at": "20261224160000",
        },
    )
    pages_stocks.capture(index)
    published = read(index)
    assert published["daily"]["top"] == [1]
    assert set(published["stocks"]) == {"cn", "us", "hk"}
    assert all(board["snapshot"] for board in published["stocks"].values())
    monkeypatch.setattr(pages_stocks, "market_quotes", lambda m: {"stocks": []})
    with pytest.raises(ValueError):
        pages_stocks.capture(index)
    assert read(index) == published


def test_unmatched_news_does_not_fetch():
    assert pages_assets.news_images({"id": "it-1234567", "url": "https://www.ithome.com/1/234/568.htm"}) == []
