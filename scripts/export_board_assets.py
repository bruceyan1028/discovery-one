"""Export the same decorated public boards and images for an offline Vite build."""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from app import assets
from app.board_feed import media_files, public_board
from app.boards import PACKAGED_SNAPSHOTS, SNAPSHOT_FILES
from app.config import Settings
from app.hardware import CN, HardwareMarket, market_board


def export(public: Path) -> None:
    target = public / "data" / "boards"
    media = target / "media"
    media.mkdir(parents=True, exist_ok=True)
    logos = public / "assets" / "board-logos"
    logos.mkdir(parents=True, exist_ok=True)
    for name in ("artificialanalysis.ai.png", "github.com.svg", "huggingface.co.svg"):
        shutil.copyfile(assets.LOCAL_LOGOS / name, logos / name)

    settings = Settings.from_env()
    hardware = HardwareMarket(settings.data_dir)
    if os.getenv("D1_REFRESH_HARDWARE") == "1":
        hardware.refresh()

    def local(name: str) -> str:
        path, _ = media_files().get(name) or hardware.media.files[name]
        if isinstance(path, bytes):
            (media / name).write_bytes(path)
        else:
            shutil.copyfile(path, media / name)
        return f"./data/boards/media/{name}"

    for kind, filename in SNAPSHOT_FILES.items():
        raw = json.loads((PACKAGED_SNAPSHOTS / filename).read_text(encoding="utf-8"))
        if kind == "hardware":
            raw = market_board(raw, hardware.data, datetime.now(CN))
        data = public_board(kind, raw, settings, local)
        if kind == "hardware":
            hardware.media.localize(data, local)
        stem = "products" if kind == "software" else kind
        (target / f"{stem}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    export(Path(sys.argv[1]))
