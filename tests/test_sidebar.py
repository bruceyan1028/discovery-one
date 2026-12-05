"""The site's left sidebar: rendered into every page, wired by assets/sidebar.js."""

from __future__ import annotations

from app.site import build_site

ROWS = ("signals", "sources", "channels", "briefs", "api")


def _rail(html: str) -> str:
    return html[html.index('<aside class="sb"') : html.index("</aside>")]


def _active_row(rail: str) -> str | None:
    """The row the rail marks as the current page, read off its tag."""
    for tag in rail.split("<")[1:]:
        opening = tag.split(">", 1)[0]
        if opening.startswith(("a ", "div ")) and 'class="sb-row is-active"' in opening:
            marker = 'data-row="'
            if marker in opening:
                return opening.split(marker, 1)[1].split('"', 1)[0]
    return None


def test_every_page_carries_the_rail(seeded_db, settings):
    build_site(seeded_db, settings)
    site = settings.site_dir
    pages = [
        site / "index.html",
        site / "api.html",
        site / "briefs" / "index.html",
        site / "channels" / "legal.html",
        site / "signals" / "demo-003.html",
        site / "sources.html",
        site / "channels.html",
    ]
    for page in pages:
        html = page.read_text(encoding="utf-8")
        assert 'class="shell has-sidebar"' in html, page.name
        assert "data-sidebar" in html, page.name
        assert "assets/sidebar.css" in html, page.name
        assert "assets/sidebar.js" in html, page.name


def test_rail_carries_links_counts_and_the_queue(seeded_db, settings):
    build_site(seeded_db, settings)
    rail = _rail((settings.site_dir / "index.html").read_text(encoding="utf-8"))

    # the menu: a row per page, with the counts the database holds
    for row in ROWS:
        assert f'data-row="{row}"' in rail
    assert 'class="sb-badge"' in rail
    assert "Sources" in rail and "Channels" in rail

    # Rolls carries the channels; the rail's rings stand for the lab queue
    assert "AI 法律与合规" in rail
    assert 'class="sb-rings"' in rail
    assert rail.count('class="sb-ring"') >= 2

    # the call to action and the collapse key
    assert "Load a new roll" in rail
    assert "data-collapse" in rail


def test_active_row_follows_the_page(seeded_db, settings):
    build_site(seeded_db, settings)
    site = settings.site_dir
    cases = {
        "index.html": "signals",
        "api.html": "api",
        "briefs/index.html": "briefs",
        "sources.html": "sources",
        "channels.html": "channels",
        "channels/legal.html": "signals",
        "signals/demo-003.html": "signals",
    }
    for name, row in cases.items():
        html = (site / name).read_text(encoding="utf-8")
        assert _active_row(_rail(html)) == row, name


def test_sidebar_assets_are_copied(seeded_db, settings):
    build_site(seeded_db, settings)
    assets = settings.site_dir / "assets"
    for name in ("sidebar.js", "sidebar.css", "source-manager.js", "channel-studio.js"):
        assert (assets / name).is_file(), name
        assert (assets / name).read_text(encoding="utf-8").strip(), name
