#!/usr/bin/env python3
"""Evaluate channel membership against a human-labelled sample.

Labels file format (either wrapper is accepted):

    {"labels": {"demo-001": ["legal", "agents"], "demo-002": []}}

    {"demo-001": ["legal"], "demo-002": []}

Usage:
    python scripts/eval-channels.py --labels labels.json
    python scripts/eval-channels.py --labels labels.json --json
    python scripts/eval-channels.py --dump > labels.todo.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db import init_database  # noqa: E402
from app.query import list_channels  # noqa: E402


def load_labels(path: Path) -> dict[str, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("labels"), dict):
        data = data["labels"]
    if not isinstance(data, dict):
        raise SystemExit("labels file must contain a mapping of signal_id -> [channel_id]")
    return {str(key): [str(value) for value in (values or [])] for key, values in data.items()}


def predictions(db) -> dict[str, set[str]]:
    predicted: dict[str, set[str]] = {}
    for row in db.query("SELECT signal_id, channel_id FROM channel_entries"):
        predicted.setdefault(row["signal_id"], set()).add(row["channel_id"])
    return predicted


def evaluate(labels: dict[str, list[str]], predicted: dict[str, set[str]], channel_ids: list[str]) -> dict:
    per_channel = {}
    for channel_id in channel_ids:
        tp = fp = fn = 0
        for signal_id, expected in labels.items():
            expected_set = set(expected)
            got = predicted.get(signal_id, set())
            if channel_id in expected_set and channel_id in got:
                tp += 1
            elif channel_id in got:
                fp += 1
            elif channel_id in expected_set:
                fn += 1
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_channel[channel_id] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
        }
    total_tp = sum(item["tp"] for item in per_channel.values())
    total_fp = sum(item["fp"] for item in per_channel.values())
    total_fn = sum(item["fn"] for item in per_channel.values())
    precision = total_tp / (total_tp + total_fp) if total_tp + total_fp else 0.0
    recall = total_tp / (total_tp + total_fn) if total_tp + total_fn else 0.0
    return {
        "signals_labelled": len(labels),
        "memberships_predicted": sum(len(value) for value in predicted.values()),
        "per_channel": per_channel,
        "micro": {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "noise_rate": round(total_fp / max(1, total_tp + total_fp), 3),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, help="JSON file with signal_id -> channel ids")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    parser.add_argument("--dump", action="store_true", help="print current predictions as a label template")
    args = parser.parse_args(argv)

    settings = get_settings()
    db = init_database(settings)
    channels = list_channels(db)
    channel_ids = [channel["channel_id"] for channel in channels]
    predicted = predictions(db)

    if args.dump:
        rows = db.query("SELECT signal_id, title FROM signals ORDER BY published_at DESC")
        template = {row["signal_id"]: sorted(predicted.get(row["signal_id"], set())) for row in rows}
        print(json.dumps(template, ensure_ascii=False, indent=2))
        return 0

    if not args.labels:
        parser.error("--labels is required unless --dump is used")
    labels = load_labels(args.labels)
    unknown = sorted({channel_id for values in labels.values() for channel_id in values} - set(channel_ids))
    if unknown:
        print(f"warning: labels reference unknown channels: {', '.join(unknown)}", file=sys.stderr)
    result = evaluate(labels, predicted, channel_ids)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print(f"labelled signals: {result['signals_labelled']}")
    print(f"{'channel':<16}{'TP':>5}{'FP':>5}{'FN':>5}{'P':>8}{'R':>8}{'F1':>8}")
    for channel_id, item in result["per_channel"].items():
        print(
            f"{channel_id:<16}{item['tp']:>5}{item['fp']:>5}{item['fn']:>5}"
            f"{item['precision']:>8.3f}{item['recall']:>8.3f}{item['f1']:>8.3f}"
        )
    micro = result["micro"]
    print(
        f"\nmicro precision={micro['precision']:.3f} recall={micro['recall']:.3f} "
        f"noise={micro['noise_rate']:.3f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
