from __future__ import annotations

from app.taxonomy import load_taxonomy, tag_text


def test_tags_topics_entities_regions_and_evidence():
    taxonomy = load_taxonomy()
    result = tag_text(
        "EU opens consultation on AI copyright licensing for foundation model providers",
        "The European Commission wants evidence on licensing markets and compliance duties.",
        taxonomy,
    )
    topic_ids = {topic["id"] for topic in result["topics"]}
    entity_ids = {entity["id"] for entity in result["entities"]}
    assert "regulation" in topic_ids
    assert "models" in topic_ids
    assert "eu" in entity_ids
    assert "eu" in result["regions"]
    assert result["relevance"] > 0.3
    assert result["evidence"]
    assert result["lang"] == "en"


def test_chinese_text_uses_substring_matching():
    taxonomy = load_taxonomy()
    result = tag_text("工信部就生成式人工智能服务管理征求意见", "监管范围覆盖内容标识与备案。", taxonomy)
    topic_ids = {topic["id"] for topic in result["topics"]}
    assert "regulation" in topic_ids
    assert result["lang"] == "zh"


def test_no_match_has_zero_relevance():
    taxonomy = load_taxonomy()
    result = tag_text("A quiet afternoon in the garden", "Nothing about technology happened.", taxonomy)
    assert result["topics"] == []
    assert result["entities"] == []
    assert result["relevance"] == 0.0
