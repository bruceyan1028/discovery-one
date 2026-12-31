from app import livefeed


def test_country_media_stay_out_of_daily_and_other_channels():
    keys, channels = livefeed._seed_dedicated_rules()
    for sid, name, host in (
        ("en-trend-az-azerbaijan", "Trend News Agency (Azerbaijan)", "trend.az"),
        ("tengrinews-kz-news-rss", "Главные новости Казахстана - Tengrinews.kz", "tengrinews.kz"),
        ("news-az-rss-xml", "Economic news", "news.az"),
        ("asiaplus-news-feed", "Азия-Плюс", "asiaplus.news"),
        ("maghrebemergent-news-fr-feed", "Maghreb Émergent", "maghrebemergent.news"),
        ("gazeta-uz-en-rss", "Gazeta.uz", "gazeta.uz"),
        ("kz-kursiv-media-feed", "Kursiv Media Казахстан", "kz.kursiv.media"),
        ("informburo-kz-rss-pubsubhubbub-feed-xml", "Informburo.kz: Cвежие новости Казахстана и мира", "informburo.kz"),
    ):
        for row in ({"sid": sid}, {"source": name}, {"url": f"https://www.{host}/article"}):
            assert livefeed._in_sources(row, set(keys))
            assert livefeed._dedicated_channels(row, keys, channels) == ["country"]
            card = livefeed._baked_dedicated_article(
                dict(row, id="old", dedicated=["other"]), keys, channels
            )
            assert card["dedicated"] == ["country"]
    assert not livefeed._in_sources({"source": "Global Economic News Weekly"}, set(keys))
