from __future__ import annotations

from app.onboarding.robots import is_allowed

ROBOTS = """
User-agent: *
Disallow: /private/
Allow: /private/public/
Disallow: /*.pdf$

User-agent: DiscoveryLiteBot
Disallow: /

User-agent: OtherBot
Allow: /
"""


def test_wildcard_group_blocks_private():
    assert is_allowed(ROBOTS, "SomeCrawler/1.0", "/private/page") is False
    assert is_allowed(ROBOTS, "SomeCrawler/1.0", "/private/public/page") is True
    assert is_allowed(ROBOTS, "SomeCrawler/1.0", "/news") is True


def test_wildcard_suffix_rule():
    assert is_allowed(ROBOTS, "SomeCrawler/1.0", "/docs/report.pdf") is False
    assert is_allowed(ROBOTS, "SomeCrawler/1.0", "/docs/report.html") is True


def test_specific_agent_wins():
    assert is_allowed(ROBOTS, "DiscoveryLiteBot/0.1 (+https://example.invalid)", "/news") is False
    assert is_allowed(ROBOTS, "OtherBot/1.0", "/news") is True


def test_no_rules_allows():
    assert is_allowed("", "AnyBot", "/") is True
    assert is_allowed("User-agent: *\nCrawl-delay: 10", "AnyBot", "/") is True


def test_longest_match_wins():
    text = "User-agent: *\nDisallow: /a/\nAllow: /a/b/\n"
    assert is_allowed(text, "Bot", "/a/b/c") is True
    assert is_allowed(text, "Bot", "/a/c") is False
