"""Export the same decorated public boards and images for an offline Vite build."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from app import assets
from app.board_feed import media_files, public_board
from app.boards import PACKAGED_SNAPSHOTS, SNAPSHOT_FILES
from app.config import Settings


def export(public: Path) -> None:
    target = public / "data" / "boards"
    media = target / "media"
    media.mkdir(parents=True, exist_ok=True)
    logos = public / "assets" / "board-logos"
    logos.mkdir(parents=True, exist_ok=True)
    for name in ("artificialanalysis.ai.png", "github.com.svg", "huggingface.co.svg"):
        shutil.copyfile(assets.LOCAL_LOGOS / name, logos / name)

    def local(name: str) -> str:
        path, _ = media_files()[name]
        shutil.copyfile(path, media / name)
        return f"./data/boards/media/{name}"

    settings = Settings.from_env()
    for kind, filename in SNAPSHOT_FILES.items():
        raw = json.loads((PACKAGED_SNAPSHOTS / filename).read_text(encoding="utf-8"))
        data = public_board(kind, raw, settings, local)
        stem = "products" if kind == "software" else kind
        (target / f"{stem}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    export(Path(sys.argv[1]))
