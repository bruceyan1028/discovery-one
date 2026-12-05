"""Offline calibration for the attention scorer (a SelectBench-lite).

Gold cases live as JSONL: one {caseId, title, body, cat, sourceTier, gold}
per line, where gold is select | reject | either. ``either`` is never scored
right or wrong, but a failed call still counts against completeAccuracy.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable

from .. import llm
from ..config import Settings, get_settings
from . import rubric

CALLS = 2


def load_gold(path: str | Path) -> list[dict[str, Any]]:
    cases = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            cases.append(json.loads(line))
    return cases


def score_case(case: dict[str, Any], settings: Settings) -> float | None:
    totals = []
    for _ in range(CALLS):
        parsed = llm.complete_json(
            rubric.build_messages(
                case.get("title") or "",
                case.get("body") or "",
                case.get("publishedAt") or "",
                case.get("cat") or "article",
            ),
            settings,
            temperature=0.2,
            max_tokens=2048,
            timeout=120,
        )
        try:
            total = int(float((parsed or {}).get("attentionScore")))
        except (TypeError, ValueError):
            return None
        totals.append(max(0, min(100, total)))
    return sum(totals) / len(totals)


def metrics(
    results: list[dict[str, Any]],
    threshold: Callable[[dict[str, Any]], int],
) -> dict[str, Any]:
    total = len(results)
    answered = [r for r in results if r["score"] is not None]
    decisive = [r for r in answered if r["gold"] != "either"]
    correct = [
        r
        for r in decisive
        if (r["score"] >= threshold(r)) == (r["gold"] == "select")
    ]
    return {
        "cases": total,
        "coverage": round(len(answered) / total, 4) if total else 0.0,
        "accuracy": round(len(correct) / len(decisive), 4) if decisive else 0.0,
        # a failed call is wrong, never a reason to shrink the denominator
        "completeAccuracy": round(len(correct) / total, 4) if total else 0.0,
        "selectRate": round(
            sum(1 for r in answered if r["score"] >= threshold(r)) / len(answered), 4
        )
        if answered
        else 0.0,
    }


def evaluate(
    settings: Settings,
    gold: list[dict[str, Any]],
    *,
    split: str | None = None,
    sweep: tuple[int, int, int] = (40, 90, 2),
) -> dict[str, Any]:
    cases = [c for c in gold if not split or c.get("split", "development") == split]
    results = []
    for case in cases:
        results.append({**case, "score": score_case(case, settings)})

    base = metrics(
        results,
        lambda r: rubric.threshold(r.get("sourceTier") or "", r.get("cat") or "article"),
    )
    low, high, step = sweep
    rows = [
        {"threshold": t, **metrics(results, lambda r, t=t: t)}
        for t in range(low, high + 1, step)
    ]
    return {"split": split or "all", "metrics": base, "sweep": rows, "results": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate the attention scorer on a gold set")
    parser.add_argument("--gold", default="seeds/gold.example.jsonl")
    parser.add_argument("--split", default="development")
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)

    settings = get_settings()
    report = evaluate(settings, load_gold(args.gold), split=args.split or None)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    print(json.dumps({k: report[k] for k in ("split", "metrics")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
