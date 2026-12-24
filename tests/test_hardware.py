"""Real launches, measured interactions and the old price catalog are separate facts."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from threading import Event
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from app import assets, board_feed, gtranslate, livefeed
from app import hardware as market
from app import hardware_sources as sources
from app.api import create_app
from app.hardware_media import HardwareMedia

NOW = datetime(2026, 12, 24, 18, 0, tzinfo=market.CN)
PHOTO = "https://img.ithome.com/newsuploadfiles/2026/12/device.jpg"
GF_PHOTO = "https://images.greenfunding.jp/store/abc"
STAMP = NOW.isoformat()


def _event(key="it", index=1, name="Vision 3", *, age=1, **values):
    root = {"it": "www.ithome.com", "ph": "www.producthunt.com", "gf": "greenfunding.jp"}[key]
    event = dict(
        id=f"{key}-{index}", name=name, url=f"https://{root}/products/{index}", category="智能眼镜",
        event="新品报道", headline="最新 AI 眼镜上市", verifiedAt=STAMP, image=PHOTO,
    )
    if key == "gf":
        event.update(backers=23, event="在筹项目", expiresAt=(NOW + timedelta(hours=1)).isoformat())
    else:
        event.update(publishedAt=(NOW - timedelta(days=age)).isoformat(), comments=19)
    return {**event, **values}


def _block(*items):
    return {"items": list(items), "updatedAt": STAMP}


def _report(title, index, date=STAMP):
    return f"""<li><img data-original="{PHOTO}"><div class="c" data-ot="{date}">
         <a class="title" href="https://www.ithome.com/1/000/{index:03d}.htm">{title}</a>
         <p class="m">新品介绍</p></div></li>"""


def _launch(post_id=42, name="Vision 3", **fields):
    data = {
        "id": post_id, "name": name, "featuredAt": "2026-12-23T00:01:00",
        "votesCount": 65, "commentsCount": 2, "topics": [{"name": "Artificial Intelligence"}],
        "media": [{"type": "image", "url": "https://ph-files.imgix.net/abc?auto=format"},
                  {"type": "image", "url": "https://another.example/logo"}],
        **fields,
    }
    payload = json.dumps({"props": {"pageProps": {"post": data}}})
    return f'<script id="__NEXT_DATA__" type="application/json">{payload}</script>'.encode()


def _atom(post_id=42, *, tagline="AI glasses", published="2026-12-23T10:32:11Z", url=None):
    return f"""<entry><title>Vision 3</title><id>/posts/{post_id}</id>
      <link href="{url or 'https://www.producthunt.com/products/vision'}" />
      <published>{published}</published><updated>{STAMP}</updated>
      <content>&lt;p&gt;{tagline}&lt;/p&gt;</content></entry>"""


def test_provider_releases_parsed_cards_without_waiting_for_gc():
    with sources._html(b"<html><article><h1>New device</h1></article></html>") as document:
        heading = document.find("h1")
        assert heading.get_text() == "New device"
    assert heading.decomposed


def test_post_id_featured_date_and_physical_device_are_required():
    entries = [
        _atom(), _atom(43, published="2026-01-02T10:32:11Z"),
        _atom(44, tagline="A new SDK for AI glasses"), _atom(45, tagline="AI browser plugin for a camera"),
        _atom(46, url="https://other.example/products/vision"),
        _atom(47, tagline="A training app for wearable AI"), _atom(48, published="2027-01-01T00:00:00Z"),
    ]
    feed = ('<feed xmlns="http://www.w3.org/2005/Atom">' + "".join(entries) + "</feed>").encode()
    candidates = sources._post_candidates(feed, NOW, "hardware")
    assert set(candidates) == {"42"}
    candidate = candidates["42"]
    assert sources._launch(_launch(23), "42", candidate, NOW) is None  # another release, same product URL
    assert sources._launch(_launch(name="Other"), "42", candidate, NOW) is None
    assert sources._launch(_launch(votesCount=True), "42", candidate, NOW) is None
    assert sources._launch(_launch(featuredAt="2026-11-01T00:00:00"), "42", candidate, NOW) is None
    calls = []

    def get(url):
        calls.append(url)
        return feed if "producthunt.com/feed" in url else _launch()

    rows = sources.product_hunt(get, NOW)
    assert len(rows) == 1 and calls.count("https://hunted.space/dashboard/42") == 1
    assert rows[0]["votes"] == 65 and rows[0]["comments"] == 2
    assert rows[0]["publishedAt"] == "2026-12-23T00:01:00-08:00"
    assert rows[0]["gallery"] == ["https://ph-files.imgix.net/abc?auto=format&w=960&fit=max"]


def test_china_reports_filter_sales_rumors_and_generic_hardware():
    titles = [
        "星光发布 AI 眼镜 Pro，支持同声翻译", "X1 AI 录音鼠标开启预售", "影驰发布 AI 智能体主机",
        "星光 AI 眼镜发布新固件", "即将发布 AI 眼镜", "语音耳机降价促销，开售",
        "AI 机器人软件框架发布", "XX 发布 AI 耳机功率放大器", "荣耀推出手表，提供趋势追踪",
        "无人机发售日期曝光", "智能眼镜推出限量配色", "概念机 AI 眼镜正式发布",
    ]
    doc = "".join(_report(title, i) for i, title in enumerate(titles))
    doc += _report("全新 AI 耳机发售", 88, "2025-04-01T12:00:00+08:00")
    rows = sources._reports(doc.encode(), NOW)
    assert set(rows) == {"1000000", "1000001", "1000002"}
    assert rows["1000001"]["event"] == "预售报道"

    def get(url):
        if "cmt.ithome.com" in url:
            return b"count.innerHTML = '0';"
        if "digi.ithome.com/geek" in url:
            return doc.encode()
        if url.endswith(".htm"):
            return f'<div class="post_content"><img data-original="{PHOTO}"></div>'.encode()
        raise TimeoutError

    fetched = sources.ithome(get, NOW)
    assert len(fetched) == 3 and all(r["gallery"] == [PHOTO] and r["comments"] == 0 for r in fetched)


def test_robot_topics_find_devices_without_counting_software_or_guidelines():
    titles = [
        "北京人形发布最新款轮式人形机器人天轶 3.0，平均无故障工作时间达千小时级",
        "身高 2.05 米，全球最高全尺寸双足人形机器人“鸿鹄贰号”发布",
        "优必选发布 Thinker-RSI 人形机器人自进化框架",
        "我国发布伦理指引规范智能机器人研发",
        "机器人将有数字身份，《机器人产品标识码》国标正式发布",
        "机器人也会转笔：银河通用发布 RoboPSer 技术，宣称攻克世界级难题",
    ]
    doc = "".join(_report(title, i) for i, title in enumerate(titles)).encode()
    visited = set()

    def get(url):
        visited.add(url)
        if url in {sources._topic_urls("人形机器人")[1], sources._topic_urls("具身智能")[0]}:
            return doc
        if url == sources._topic_urls("眼镜")[0]:
            raise HTTPError(url, 429, "rate limited", {}, None)
        raise HTTPError(url, 404, "not found", {}, None)

    devices = sources.ithome(get, NOW)
    assert sorted(row["name"] for row in devices) == ["北京人形 轮式人形机器人天轶 3.0", "鸿鹄贰号"]
    assert "https://www.ithome.com/tags/%e5%a4%a7%e7%96%86/" in visited
    assert "https://www.ithome.com/tags/%E6%99%BA%E8%83%BD%E7%A1%AC%E4%BB%B6" in visited
    assert {sources._topic_urls(tag)[0] for tag in ("人形机器人", "具身智能", "眼镜")} <= visited
    assert sources._topic_urls("人形机器人")[1] in visited
    assert sources._topic_urls("人形机器人")[2] not in visited
    assert sources._topic_urls("具身智能")[1] not in visited
    assert sources._topic_urls("眼镜")[1] not in visited


def _campaign(stats="1,045 人 8 日"):
    return f"""
      <a href="/maker/projects/121">
        <div class="m-projects__card__image"><img src="{GF_PHOTO}"></div>
        <div class="m-projects__card__about-title">AIスマートリング「Spark」</div>
        <div class="m-projects__card__image-ribbon">NEW</div>
        <div class="m-projects__card__information-amount">42,121,931 円</div>
        <div class="m-projects__card__information-footer">{stats}</div>
      </a>""".encode()


def test_active_campaign_not_a_new_release_or_retail_price():
    def get(url):
        if url == sources.GREEN_FEED:
            return _campaign()
        if url.endswith("/activities"):
            return """<div class="project_activity"><h2 class="title">
              <a href="/maker/projects/121/activities/7">目標達成！</a></h2>
              <div class="project_activity-created_at">2026/12/24 00:20</div></div>""".encode()
        return b"<html></html>"

    rows = sources.green_funding(get, NOW)
    assert len(rows) == 1 and rows[0]["name"] == "Spark"
    assert rows[0]["backers"] == 1045 and rows[0]["pledgedJpy"] == 42121931
    assert "publishedAt" not in rows[0] and "priceLabel" not in rows[0]
    assert rows[0]["event"] == "新上架众筹"
    assert not market._current(rows[0], NOW + timedelta(days=1))

    def launch(url):
        return get(url).replace("目標達成".encode(), "本日より公開".encode())

    event = sources.green_funding(launch, NOW)[0]
    assert event["publishedAt"] == "2026-12-24T00:20:00+09:00"
    assert event["event"] == "众筹启动"
    assert sources.green_funding(lambda _: _campaign("98 人 終了"), NOW) == []
    with pytest.raises(ValueError):
        sources.green_funding(lambda _: _campaign("new format"), NOW)


def test_signal_ranking_dedup_freshness_and_independent_catalog(settings):
    groups = {
        "ph": _block(_event("ph", name="VisiON-3", votes=45), _event("ph", 2, "Past", age=31, votes=9999)),
        "it": _block(_event(), _event(index=2, name="Recent", age=0, comments=14),
                     _event(index=3, name="Last month", age=23, comments=79),
                     _event(index=4, name="Zero", age=0, comments=0),
                     _event(index=5, name="Future", age=-2)),
        "gf": _block(_event("gf", name="Vision 3", backers=12, pledgedJpy=2000),
                     _event("gf", 2, "Other", backers=80_000), _event("gf", 3, "Ended", expiresAt=STAMP)),
    }
    catalog = {"products": [{"id": "store", "name": "Vision 3", "priceLabel": "$12", "verifiedAt": STAMP}]}
    board = market.market_board(catalog, groups, NOW)
    rows = board["products"]
    assert len(rows) == 6
    assert rows[0]["heatRank"] == 1 and len(rows[0]["sources"]) == 3
    assert rows[-1] == catalog["products"][0] and "heatRank" not in rows[-1]
    assert rows[-2]["name"] == "Zero" and rows[-2]["heatRank"] is None
    rank = {r["name"]: r.get("heatRank") for r in rows}
    assert rank["Recent"] < rank["Last month"]
    assert not any(name in rank for name in ("Future", "Ended", "Past"))
    public = board_feed.public_board("hardware", board, settings)
    assert "priceLabel" not in public["products"][0]
    assert public["products"][0]["sources"][-1]["pledgedJpy"] == 2000
    assert public["coverage"] == board["coverage"]
    assert "heatRank" not in public["products"][-2]


def test_partial_refresh_discovers_new_devices_without_changing_failed_feed_dates(monkeypatch):
    first = _event(index=10, gallery=[PHOTO])
    old = {"it": _block(first), "ph": _block(_event("ph")), "gf": _block(_event("gf"))}
    next_time = NOW + timedelta(minutes=30)
    saved = _event(index=10, gallery=[PHOTO + "?banner"])
    for key in ("comments", "verifiedAt"):
        saved.pop(key)
    newcomer = _event(index=11, name="A completely new device", age=0, comments=68)
    newcomer.pop("verifiedAt")
    monkeypatch.setattr(sources, "ithome", lambda *a: [saved, newcomer])
    monkeypatch.setattr(sources, "green_funding", lambda *a: [])
    monkeypatch.setattr(sources, "product_hunt", lambda *a: (_ for _ in ()).throw(TimeoutError()))
    monkeypatch.setattr(gtranslate, "translate_texts", lambda texts, **kw: ["新款 AI 眼镜"] * len(texts))
    updated = market.refresh_market(old, next_time)
    assert updated["it"]["updatedAt"] == next_time.isoformat()
    assert updated["gf"]["items"] == []
    assert updated["ph"] == old["ph"]
    assert old["it"] == _block(_event(index=10, gallery=[PHOTO]))
    current, retained = updated["it"]["items"]
    assert current["id"] == "it-11" and current["summary"] == "新款 AI 眼镜"
    assert retained["gallery"] == [PHOTO] and retained["comments"] == 19 and retained["verifiedAt"] == STAMP
    subsequent = _event(index=12, name="Next", age=0, comments=2)
    monkeypatch.setattr(sources, "ithome", lambda *a: [subsequent])
    assert len(market.refresh_market(updated, NOW + timedelta(hours=2))["it"]["items"]) == 3
    assert market.market_board({}, updated, NOW + timedelta(days=31))["products"] == []


def test_specific_post_link_survives_atom_switching_back_to_the_product(monkeypatch):
    post = _event("ph", 88, votes=70, gallery=[PHOTO], summary="新设备")
    launch = {**post, "url": post["url"] + "/launches/vision-3"}
    newer = {**post, "votes": 80, "gallery": []}
    monkeypatch.setattr(sources, "ithome", lambda *args: [])
    monkeypatch.setattr(sources, "green_funding", lambda *args: [])
    monkeypatch.setattr(sources, "product_hunt", lambda *args: [newer])
    data = market.refresh_market({"ph": _block(launch)}, NOW)
    item, = data["ph"]["items"]
    assert item["votes"] == 80 and item["url"] == launch["url"] and item["gallery"] == [PHOTO]


def test_market_cache_survives_restart_and_partial_corruption(tmp_path):
    path = tmp_path / market.FILENAME
    valid = _block(_event())
    valid["updatedAt"] = "2030-01-01T08:00:00+08:00"
    invalid = _block(_event("ph", votes="most"))
    invalid["updatedAt"] = "2030-01-01T08:00:00+08:00"
    market.save_market(path, {"it": valid, "ph": invalid})
    baseline = market.load_market()
    assert set(baseline) == set(sources.PROVIDERS)
    assert market.load_market(path) == {**baseline, "it": valid}
    path.write_bytes(b"invalid")
    assert market.load_market(path) == baseline
    assert market.HardwareMarket(tmp_path).data == baseline


def test_new_photos_are_mirrored_on_dev_without_client_supplied_paths(settings, seeded_db, monkeypatch):
    photo = next(path for name, (path, _) in board_feed.media_files().items() if name.endswith(".jpg"))
    payload = photo.read_bytes()
    stamp = datetime.now(market.CN).isoformat()
    group = _block(_event(index=171, image=PHOTO, publishedAt=stamp, gallery=[PHOTO]))
    group["updatedAt"] = stamp
    market.save_market(settings.data_dir / market.FILENAME, {"it": group})

    def download(url, **kw):
        assert url == PHOTO
        return payload, "image/jpeg"

    monkeypatch.setattr(assets, "_download", download)
    mirror = HardwareMedia(settings.data_dir / "hardware-media")
    mirror.warm({"it": _block(group["items"][0], _event(image="https://fake.invalid/x"))})
    digest = hashlib.sha256(PHOTO.encode()).hexdigest() + ".jpg"
    assert list(mirror.files) == [digest] and list(mirror.urls) == [PHOTO]
    monkeypatch.setattr(assets, "_download", lambda *a, **kw: pytest.fail("no fetch on request"))
    monkeypatch.setattr(livefeed, "connect", lambda: None)
    monkeypatch.setattr(market, "load_market", lambda cache: {"it": group})
    client = TestClient(create_app(settings, database=seeded_db))
    result = client.get("/data/live-boards/hardware.json")
    product = result.json()["products"][0]
    assert product["imageSrc"] == "./data/boards/media/" + digest
    assert product["gallery"] == [product["imageSrc"]]
    assert client.get("/app/data/boards/media/" + digest).content == payload
    assert client.get("/app/data/boards/media/" + "0" * 64 + ".jpg").status_code == 404
    assert client.get("/data/live-boards/hardware.json", headers={"If-None-Match": result.headers["etag"]}).status_code == 304


def test_read_only_gallery_uses_bounded_bytes_for_known_photos(settings, seeded_db, monkeypatch):
    from app import hardware_media

    photo = next(path for name, (path, _) in board_feed.media_files().items() if name.endswith(".jpg"))
    content = photo.read_bytes()
    calls = []

    def download(url, **kwargs):
        calls.append(url)
        return content, "image/jpeg"

    def read_only(*args):
        raise PermissionError("read-only mount")

    monkeypatch.setattr(assets, "_download", download)
    monkeypatch.setattr(HardwareMedia, "_write", read_only)
    monkeypatch.setattr(hardware_media, "MAX_MEMORY", len(content))
    monkeypatch.setattr(livefeed, "connect", lambda: None)
    mirror = HardwareMedia(settings.data_dir / "hardware-media")
    stamp = datetime.now(market.CN).isoformat()
    row = _event(index=172, image=PHOTO, publishedAt=stamp, gallery=[GF_PHOTO])
    group = {"it": _block(row)}
    mirror.warm(group)
    name = hashlib.sha256(PHOTO.encode()).hexdigest() + ".jpg"
    assert calls == [PHOTO, GF_PHOTO] and mirror.urls == {PHOTO: name}
    assert len(mirror.files) == 1
    row["gallery"] = [PHOTO]
    mirror.warm(group)
    assert calls == [PHOTO, GF_PHOTO]
    monkeypatch.setattr(market, "load_market", lambda cache: group)
    monkeypatch.setattr(market, "HardwareMedia", lambda folder: mirror)
    client = TestClient(create_app(settings, database=seeded_db))
    product = client.get("/data/live-boards/hardware.json").json()["products"][0]
    assert product["gallery"] == [product["imageSrc"]] == ["./data/boards/media/" + name]
    assert client.get("/app/data/boards/media/" + name).content == content
    mirror.warm({})
    assert not mirror.files and not mirror.urls
    assert client.get("/data/boards/media/" + name).status_code == 404
    assert calls == [PHOTO, GF_PHOTO]


def test_campaign_files_require_approved_host_and_signature():
    assert sources._image("https://images.greenfunding.jp/store/abc") == GF_PHOTO
    for bad in ("https://images.greenfunding.jp:444/store/abc", "http://img.ithome.com/file.png",
                "https://images.greenfunding.jp/store/../secret", "https://example.org/other",
                "https://ph-files.imgix.net@another.example/image"):
        assert not sources._image(bad)
    assert not assets._campaign_image_type(b"<svg onload=bad>")
    assert not assets._campaign_image_type(b"<html>not an image</html>")
    assert assets._campaign_image_type(b"\xff\xd8\xff") == "image/jpeg"


def test_app_lifespan_refreshes_even_before_board_is_open(settings, seeded_db, monkeypatch):
    started = Event()
    recovered = Event()

    def refresh(self):
        if started.is_set():
            recovered.set()
            return True
        started.set()
        return False

    monkeypatch.setattr(market.HardwareMarket, "refresh", refresh)
    monkeypatch.setattr(market, "RETRY_SECONDS", 0.02)
    monkeypatch.delenv("MYSQL_HOST", raising=False)
    with TestClient(create_app(settings, database=seeded_db)):
        assert not started.is_set()
    monkeypatch.setenv("MYSQL_HOST", "test.example")
    with TestClient(create_app(settings, database=seeded_db)):
        assert started.wait(1)
        assert recovered.wait(1)
