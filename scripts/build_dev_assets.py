"""Rebuild the dev workbench without publishing preview data or replacing the site."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

_BUNDLE = re.compile(r"(.+)-[A-Za-z0-9_-]{8}\.(js|css)")
_ROOT = Path(__file__).resolve().parents[1]
_LOGOS = _ROOT / "app" / "board_logos"
# InsightsBoard's three fixed marks. Dynamic marks are served by the board API.
_FIXED_MARKS = ("artificialanalysis.ai.png", "github.com.svg", "huggingface.co.svg")


def _bundle_history(target: Path, files: dict[Path, Path]) -> tuple[dict[str, list[str]], set[str]]:
    """Allow a Pages tab to lazy-load after an intervening dev release and the next mirror."""
    history = target.parent / "workbench-bundles.json"
    saved = json.loads(history.read_text(encoding="utf-8")) if history.is_file() else {}
    current = sorted(rel.name for rel in files if rel.parent == Path("assets") and _BUNDLE.fullmatch(rel.name))
    last = saved.get("current", [])
    older = saved.get("previous", [])
    oldest = saved.get("twoBack", [])
    for names in (last, older, oldest):
        if not isinstance(names, list) or not all(
            isinstance(name, str) and Path(name).name == name and _BUNDLE.fullmatch(name) for name in names
        ):
            raise ValueError("Invalid workbench bundle history")
    # Rebuilding the same assets for a data-only update must not age the old tab out.
    previous, two_back = (older, oldest) if last == current else (last, older)
    return {"current": current, "previous": previous, "twoBack": two_back}, set(last + older + oldest)


def sync_assets(build: Path, target: Path, *, logos: Path = _LOGOS) -> None:
    """Copy Vite outputs and packaged board logos, leaving all other public files alone."""
    manifest = json.loads((build / ".vite/manifest.json").read_text(encoding="utf-8"))
    if not manifest["index.html"].get("isEntry"):
        raise ValueError("Missing Vite entry point")
    files: dict[Path, Path] = {}
    for entry in manifest.values():
        for name in [entry["file"], *entry.get("css", []), *entry.get("assets", [])]:
            rel = Path(name)
            if rel.parent != Path("assets") or rel.name.startswith("."):
                raise ValueError(f"Unexpected build asset: {name}")
            files[rel] = build / rel

    # public/ also contains a fallback snapshot and may carry local overrides.
    # Only the packaged marks and the stock roster are authoritative outside Vite's manifest.
    for name in _FIXED_MARKS:
        files[Path("assets/board-logos") / name] = logos / name
    roster = json.loads((_ROOT / "app/stock_symbols.json").read_text(encoding="utf-8"))
    for market in roster.values():
        for symbol in market:
            rel = Path(symbol["logo"])
            if rel.parent != Path("logos") or rel.name.startswith("."):
                raise ValueError(f"Unexpected stock logo: {rel}")
            files[rel] = _ROOT / "web/public" / rel
    files[Path("index.html")] = build / "index.html"
    for source in files.values():
        if not source.is_file() or source.is_symlink():
            raise ValueError(f"Missing or invalid build file: {source}")
    assets = target / "assets"
    if any(path.is_symlink() for path in (target, assets, assets / "board-logos", target / "logos")):
        raise ValueError("Refusing to publish through a symlink")
    history, managed = _bundle_history(target, files)

    # Copy chunks first and switch the HTML entry point last. Replacing from
    # the same filesystem also prevents readers seeing partially written files.
    target.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target, prefix=".dev-assets-") as temp:
        for rel, source in files.items():
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            staged = Path(temp) / rel.name
            shutil.copyfile(source, staged)
            staged.replace(dest)
        record = Path(temp) / "workbench-bundles.json"
        record.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")
        record.replace(target.parent / record.name)

    # Only remove managed assets or superseded chunks of the same name and type.
    # Custom files, fonts and media stay untouched.
    chunks = {match.groups() for rel in files if (match := _BUNDLE.fullmatch(rel.name))}
    keep = {name for names in history.values() for name in names}
    for old in assets.iterdir():
        match = _BUNDLE.fullmatch(old.name)
        if match and old.name not in keep and (old.name in managed or match.groups() in chunks) and old.is_file():
            old.unlink()
    print(f"Published {len(files)} frontend files to {target}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web", type=Path, default=Path("web"))
    parser.add_argument("--site", type=Path, default=Path("site"))
    args = parser.parse_args()
    with TemporaryDirectory(prefix="discovery-one-vite-") as temp:
        subprocess.run(
            ["npm", "run", "build", "--", "--outDir", temp, "--emptyOutDir", "--manifest"],
            cwd=args.web,
            check=True,
        )
        sync_assets(Path(temp), args.site / "app")


if __name__ == "__main__":
    main()
