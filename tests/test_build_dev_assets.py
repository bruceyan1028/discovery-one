from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.build_dev_assets import sync_assets


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture(root: Path) -> tuple[Path, Path, Path]:
    build, app, logos = root / "build", root / "site/app", root / "logos"
    manifest = {
        "index.html": {"isEntry": True, "file": "assets/index-12345678.js", "css": ["assets/index-12228888.css"]},
        "src/Reader.tsx": {
            "file": "assets/Reader-new0123_.js",
            "css": ["assets/Reader-new8-hs_.css"],
            "assets": ["assets/Math-BQhdFMY1.woff2"],
        },
    }
    _write(build / ".vite/manifest.json", json.dumps(manifest))
    _write(build / "index.html", '<script src="./assets/index-12345678.js"></script>')
    for entry in manifest.values():
        for name in [entry["file"], *entry["css"], *entry.get("assets", [])]:
            _write(build / name, name)
    for name in ("artificialanalysis.ai.png", "github.com.svg", "huggingface.co.svg", "unused.svg"):
        _write(logos / name, "official")
    _write(app / "index.html", "old html")
    _write(app / "assets/Reader-old00000.js", "obsolete")
    _write(app / "assets/Reader-01234567.css", "obsolete")
    return build, app, logos


def test_sync_uses_only_manifest_and_packaged_logos_and_preserves_site_data(tmp_path):
    build, app, logos = _fixture(tmp_path)
    keep = ["data/discovery-one.json", "media/notes/picture.jpg", "assets/custom.js", "assets/widget-12345678.css"]
    for rel in keep:
        _write(app / rel, "keep")
        _write(build / rel, "preview")
    excluded = ["data/live-views/preview.json", ".local/test.txt", "assets/preview.js", "assets/board-logos/local.svg"]
    for rel in excluded:
        _write(build / rel, "preview")
    for _ in range(2):
        sync_assets(build, app, logos=logos)
        assert (app / "logos/ubtech.png").read_bytes() == Path("web/public/logos/ubtech.png").read_bytes()
        assert (app / "logos/unitree.png").is_file() and (app / "logos/anthropic.svg").is_file()
        assert all((app / rel).read_text() == "keep" for rel in keep)
        assert not any((app / rel).exists() for rel in excluded)
        assert not (app / "assets/Reader-old00000.js").exists()
        assert not (app / "assets/Reader-01234567.css").exists()
        assert (app / "index.html").read_bytes() == (build / "index.html").read_bytes()
        assert (app / "assets/Reader-new0123_.js").is_file()
        assert (app / "assets/Reader-new8-hs_.css").is_file()
        assert (app / "assets/Math-BQhdFMY1.woff2").is_file()
        assert (app / "assets/board-logos/github.com.svg").read_text() == "official"
        assert not (app / "assets/board-logos/unused.svg").exists()


@pytest.mark.parametrize("bad", ["data/discovery-one.json", "assets/../media/notes/file.jpg", "assets/missing.js"])
def test_sync_rejects_bad_manifest_before_switching_entrypoint(tmp_path, bad):
    build, app, logos = _fixture(tmp_path)
    manifest = build / ".vite/manifest.json"
    _write(manifest, json.dumps({"index.html": {"isEntry": True, "file": bad}}))
    with pytest.raises(ValueError):
        sync_assets(build, app, logos=logos)
    assert (app / "index.html").read_text() == "old html"
    assert (app / "assets/Reader-old00000.js").read_text() == "obsolete"
