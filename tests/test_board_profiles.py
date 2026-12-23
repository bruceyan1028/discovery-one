"""Public and static boards must carry the same detail without a network connection."""

import json
import re

from app import board_feed, board_profiles, boards, databoard


def packaged(kind, settings):
    raw = json.loads((boards.PACKAGED_SNAPSHOTS / boards.SNAPSHOT_FILES[kind]).read_text(encoding="utf-8"))
    return board_feed.public_board(kind, raw, settings)


def test_entire_pack_has_distinct_bilingual_descriptions(settings, monkeypatch):
    monkeypatch.setattr(board_profiles.gtranslate, "translate_texts", lambda *args, **kwargs: 1 / 0)
    dashboard = packaged("dashboard", settings)
    board = packaged("industry", settings)
    items = board["funding"]["items"]
    assert len(items) >= 507
    assert all("profileUrl" not in item for item in items)
    repos = [row for period in board["github"]["periods"] for row in period["rows"]]
    fresh = [row for section in board["hfNew"]["periods"] for p in section["periods"] for row in p["items"]]
    weekly = [row for section in dashboard["hfTrending"]["sections"] for row in section["items"]]
    for row in items + repos + fresh + weekly:
        assert re.search("[a-zA-Z]", row["description"])
        assert not re.search("[一-鿿]", row["description"])
        assert re.search("[一-鿿]", row["descriptionCn"])
        assert "announced funding" not in row["description"]
    assert all("Hugging Face 发布的" not in row["descriptionCn"] for row in fresh + weekly)


def test_profile_lookup_requires_identity_and_keeps_unknown_project_readable():
    other = {"company": "Other", "profileUrl": "https://example.org/companies/clickhouse", "amountDisplay": "$9M"}
    board_profiles.describe("funding", other)
    assert "Other" in other["description"] and "$9M" in other["descriptionCn"]
    github = {"name": "other/NOCA", "language": "Rust", "description": "A new repository."}
    board_profiles.describe("github", github)
    assert github["description"] == "A new repository." and "Rust" in github["descriptionCn"]
    changed = {"id": "ph-aureum-3", "url": "https://www.producthunt.com/products/aureum-3", "name": "Other"}
    assert board_profiles.product_detail(changed) == {}


def test_public_summaries_translate_once_across_periods_and_keep_both_languages(monkeypatch):
    calls = []

    def translate(texts, *, target, **kwargs):
        calls.append((target, texts))
        return ["搜索工具" if target == "zh-CN" else "A search tool."]

    monkeypatch.setattr(board_profiles.gtranslate, "translate_texts", translate)
    items = [{"name": "x/tool", "description": value} for value in ["A search tool.", "A search tool.", "搜索工具"]]
    board_profiles.translate_public("github", items)
    assert calls == [("zh-CN", ["A search tool."]), ("en", ["搜索工具"])]
    assert all(item["description"] == "A search tool." and item["descriptionCn"] == "搜索工具" for item in items)
    assert databoard._hf_intro("spaces", {"cardData": {"short_description": "Space"}})["description"] == "Space"
    assert "image" in databoard._hf_intro("datasets", {"tags": ["modality:image"]})["description"]
    assert "text generation" in databoard._hf_intro("models", {"pipeline_tag": "text-generation"})["description"]


def test_packaged_galleries_and_real_sources(settings):
    apps = packaged("software", settings)["products"]
    devices = packaged("hardware", settings)["products"]
    assert all(p["tagline"] and p["publishedAt"] and p["useCase"] and p["sources"] for p in apps)
    assert any(src.get("specs") and src.get("highlights") for p in devices for src in p["sources"])
    assert sum(bool(p.get("gallery")) for p in apps + devices) >= 35
    for p in apps + devices:
        for url in p.get("gallery", []):
            assert url.startswith("./data/boards/media/") and url != p["imageSrc"]
            assert url.rsplit("/", 1)[1] in board_feed.media_files()
