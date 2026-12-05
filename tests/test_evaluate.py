from __future__ import annotations

from app import llm
from app.scoring import evaluate
from tests.conftest import make_settings


def test_complete_accuracy_counts_failures_as_wrong(tmp_path):
    settings = make_settings(tmp_path, llm_base_url="http://llm.local", llm_model="test-model")
    gold = [
        {"caseId": "a", "title": "select me", "body": "", "cat": "article", "sourceTier": "official", "gold": "select"},
        {"caseId": "b", "title": "reject me", "body": "", "cat": "article", "sourceTier": "unknown-tier", "gold": "reject"},
        {"caseId": "c", "title": "fail me", "body": "", "cat": "article", "sourceTier": "official", "gold": "select"},
        {"caseId": "d", "title": "either case", "body": "", "cat": "article", "sourceTier": "official", "gold": "either"},
    ]

    def fake(messages, settings, **kwargs):
        text = messages[-1]["content"]
        if "fail me" in text:
            return None
        if "reject me" in text:
            return {"attentionScore": 40}
        return {"attentionScore": 80}

    original = llm.complete_json
    llm.complete_json = fake
    try:
        report = evaluate.evaluate(settings, gold, split=None)
    finally:
        llm.complete_json = original

    metrics = report["metrics"]
    assert metrics["cases"] == 4
    assert metrics["coverage"] == 0.75
    assert metrics["accuracy"] == 1.0
    assert metrics["completeAccuracy"] == 0.5
    assert len(report["sweep"]) == 26
    assert report["sweep"][0]["threshold"] == 40


def test_gold_example_loads():
    gold = evaluate.load_gold("seeds/gold.example.jsonl")
    assert len(gold) >= 6
    assert {case["gold"] for case in gold} <= {"select", "reject", "either"}
