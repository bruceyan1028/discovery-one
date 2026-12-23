from __future__ import annotations

import json

from app.channels.engine import match_signal


def make_channel(**overrides):
    channel = {
        "channel_id": "c1",
        "name": "C1",
        "description": "",
        "status": "active",
        "regions": [],
        "mounts": [],
        "dedicated_sources": set(),
        "rules": [],
    }
    channel.update(overrides)
    return channel


def make_signal(**overrides):
    signal = {
        "signal_id": "s1",
        "source_id": "src-a",
        "source_tier": "media",
        "title": "EU opens consultation on AI regulation",
        "summary": "The European Commission published a compliance checklist.",
        "content_type": "policy",
        "topics": json.dumps([{"id": "regulation", "label": "AI Governance"}]),
        "entities": json.dumps([{"id": "eu", "name": "European Union"}]),
        "regions": ",eu,",
        "relevance": 0.5,
    }
    signal.update(overrides)
    return signal


def rule(rule_id, mode, conditions, priority=10, require_include=None, source_ids=None):
    return {
        "rule_id": rule_id,
        "name": rule_id,
        "mode": mode,
        "priority": priority,
        "conditions": conditions,
        "require_include": require_include or [],
        "source_ids": source_ids or [],
    }


def test_dedicated_source_membership():
    channel = make_channel(dedicated_sources={"src-a"})
    via = match_signal(channel, make_signal())
    assert via and via[0]["kind"] == "dedicated"


def test_keyword_rule_membership_records_hits():
    channel = make_channel(rules=[rule("r1", "include", {"type": "keyword", "any": ["consultation"]})])
    via = match_signal(channel, make_signal())
    assert via and via[0]["kind"] == "rule"
    assert "consultation" in via[0]["details"][0]["hits"]


def test_exclude_rule_wins_over_dedicated():
    channel = make_channel(
        dedicated_sources={"src-a"},
        rules=[rule("no", "exclude", {"type": "keyword", "any": ["consultation"]}, priority=1)],
    )
    assert match_signal(channel, make_signal()) == []


def test_conditions_inside_a_rule_are_anded():
    conditions = [
        {"type": "region", "any": ["eu"]},
        {"type": "topic", "any": ["funding"]},
    ]
    channel = make_channel(rules=[rule("r", "include", conditions)])
    assert match_signal(channel, make_signal()) == []
    signal = make_signal(topics=json.dumps([{"id": "funding"}, {"id": "regulation"}]))
    assert match_signal(channel, signal)


def test_channel_region_gate_blocks_shared_pool_but_not_dedicated():
    channel = make_channel(
        regions=["us"],
        rules=[rule("r", "include", {"type": "topic", "any": ["regulation"]})],
    )
    assert match_signal(channel, make_signal()) == []
    dedicated = make_channel(
        regions=["us"],
        dedicated_sources={"src-a"},
        rules=[rule("r", "include", {"type": "topic", "any": ["regulation"]})],
    )
    assert match_signal(dedicated, make_signal())


def test_require_include_gate_for_noisy_media():
    gate = [{"type": "region", "any": ["us"]}]
    channel = make_channel(
        dedicated_sources={"src-a"},
        rules=[
            rule("gate", "exclude", None, priority=1, require_include=gate, source_ids=["src-a"]),
            rule("topic", "include", {"type": "topic", "any": ["regulation"]}, priority=10),
        ],
    )
    # EU-only signal fails the US gate for this source.
    assert match_signal(channel, make_signal()) == []
    us_signal = make_signal(
        title="White House publishes an AI policy memo",
        summary="The US federal government outlined compliance expectations.",
        regions=",us,",
    )
    assert match_signal(channel, us_signal)


def test_dedicated_gate_keeps_only_in_scope_items():
    gate = rule(
        "gate",
        "exclude",
        None,
        priority=2,
        require_include=[{"type": "keyword", "any": ["AI", "人工智能"]}],
    )
    channel = make_channel(dedicated_sources={"src-a"}, rules=[gate])

    water = make_signal(
        title="Kazakhstan aims to cut water losses in half",
        summary="Irrigation upgrades across the region.",
        topics="[]",
        entities="[]",
        regions="",
    )
    assert match_signal(channel, water) == []

    policy = make_signal(
        signal_id="s2",
        title="Kazakhstan adopts a national AI strategy",
        summary="The government approved a strategy for artificial intelligence.",
        topics="[]",
        entities="[]",
        regions="",
    )
    via = match_signal(channel, policy)
    assert via and via[0]["kind"] == "dedicated"


def test_limited_recompute_preserves_archived_memberships_and_rolls_back(seeded_db):
    import sqlite3

    import pytest

    from app.channels import recompute_channels

    def members():
        return seeded_db.query("SELECT channel_id, signal_id FROM channel_entries ORDER BY channel_id, signal_id")

    before = members()
    assert len(before) > 1
    assert recompute_channels(seeded_db, limit=1)["signals"] == 1
    assert members() == before
    assert recompute_channels(seeded_db, limit=0)["signals"] == 0
    assert members() == before

    seeded_db.execute(
        "CREATE TRIGGER abort_insert BEFORE INSERT ON channel_entries "
        "BEGIN SELECT RAISE(ABORT, 'interrupted recompute'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="interrupted recompute"):
        recompute_channels(seeded_db)
    assert members() == before
