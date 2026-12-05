"""Relevance gating for what the workbench lists (AIHOT-style, two stages).

Stage 1 is a cheap lexicon + taxonomy pass; stage 2 asks the model about the
ambiguous middle (0.15 – 0.6) only, so an obviously AI story or an obviously
general-news story never costs a call. The result is written to
``signals.relevance``; the snapshot keeps items at or above the floor.
"""

from __future__ import annotations

import json
import re
from typing import Any

from . import llm
from .config import Settings
from .db import Database
from .model_settings import effective as effective_model
from .model_settings import models as model_choices
from .util import load_json

FLOOR = 0.35          # what the snapshot keeps
KEEP = 0.6            # rule score that needs no model check
DROP = 0.15           # rule score that needs no model check
BATCH = 12

# title hits weigh double; these are unambiguous AI-industry words
STRONG = [
    "人工智能", "大模型", "大语言模型", "生成式", "机器学习", "深度学习", "神经网络",
    "智能体", "多模态", "算力", "推理", "预训练", "微调", "向量数据库", "推荐系统",
    "具身智能", "人形机器人", "自动驾驶", "计算机视觉", "语音识别", "芯片",
    "英伟达", "nvidia", "openai", "anthropic", "deepseek", "qwen", "gemini",
    "claude", "gpt", "llm", "aigc", "rag", "transformer", "diffusion", "agent",
    "阶跃", "智谱", "通义", "文心", "豆包", "kimi", "商汤", "科大讯飞", "月之暗面",
    "neural", "deep learning", "machine learning", "embedding", "recommender",
    "recommendation system", "fine-tun", "large language model", "generative",
    "transformer", "diffusion model", "reinforcement learning", "inference",
    "computer vision", "speech recognition", "foundation model", "text-to-image",
]
# broad words that only hint at AI and never decide alone
WEAK = ["智能", "模型", "算法", "机器人", "自动化", "数据"]

TERM_STRONG = [(term, re.compile(re.escape(term), re.IGNORECASE)) for term in STRONG]
TERM_WEAK = [(term, re.compile(re.escape(term), re.IGNORECASE)) for term in WEAK]


def rule_score(title: str, summary: str, topics: Any, entities: Any) -> float:
    """0–1 from the lexicon; title hits count double."""
    t = (title or "").lower()
    s = (summary or "").lower()
    strong_title = sum(1 for _, rx in TERM_STRONG if rx.search(t))
    strong_body = sum(1 for _, rx in TERM_STRONG if rx.search(s))
    weak_title = sum(1 for _, rx in TERM_WEAK if rx.search(t))
    weak_body = sum(1 for _, rx in TERM_WEAK if rx.search(s))
    score = strong_title * 0.35 + strong_body * 0.15 + weak_title * 0.08 + weak_body * 0.03
    # taxonomy entities/topics already proved the text mentions AI players
    entity_hits = 0
    for raw in (topics, entities):
        try:
            items = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            items = []
        if isinstance(items, list):
            entity_hits += len(items)
    score += min(0.3, entity_hits * 0.08)
    return round(min(1.0, score), 3)


def _llm_batch(items: list[dict[str, Any]], settings: Settings) -> dict[str, float]:
    if not items or not effective_model(settings)["enabled"]:
        return {}
    lines = [
        f'{i}. 标题：{item["title"][:120]}\n   摘要：{(item["summary"] or "")[:200]}'
        for i, item in enumerate(items)
    ]
    messages = [
        {
            "role": "system",
            "content": (
                "判断每条新闻是否以 AI 为核心议题（模型、AI 产品、AI 公司、AI 监管、AI 落地），"
                "而不是只顺带提到或与 AI 无关的普通商业/消费新闻。返回严格 JSON："
                '{"verdicts": {"0": 0.9, "1": 0.1}}，数值 0-1 表示是 AI 新闻的把握。覆盖每个下标。'
            ),
        },
        {"role": "user", "content": "\n".join(lines)},
    ]
    for name in model_choices(settings):
        parsed = llm.complete_json(messages, settings, temperature=0, max_tokens=900, timeout=90, model=name)
        raw = (parsed or {}).get("verdicts") if isinstance(parsed, dict) else None
        if isinstance(raw, dict):
            out = {}
            for idx, item in enumerate(items):
                try:
                    out[item["signal_id"]] = max(0.0, min(1.0, float(raw.get(str(idx)))))
                except (TypeError, ValueError):
                    continue
            return out
    return {}


def recompute(db: Database, settings: Settings, *, days: int = 30, use_llm: bool = True) -> dict[str, Any]:
    import time

    since = int(time.time() * 1000) - days * 86400000
    rows = db.query(
        "SELECT s.signal_id, s.title, s.summary, s.topics, s.entities, "
        "src.url AS src_url, src.config AS src_config FROM signals s "
        "LEFT JOIN sources src ON src.source_id = s.source_id "
        "WHERE s.published_at >= ?",
        (since,),
    )
    ambiguous: list[dict[str, Any]] = []
    kept = dropped = 0
    for row in rows:
        score = rule_score(row.get("title") or "", row.get("summary") or "", row.get("topics"), row.get("entities"))
        # per-platform prior: an arXiv/paper feed is AI research by definition,
        # whatever language its title is in
        config = load_json(row.get("src_config"), {})
        platform = str(config.get("platform") or "").strip() if isinstance(config, dict) else ""
        if platform == "paper" or "arxiv.org" in str(row.get("src_url") or ""):
            score = max(score, 0.9)
        if score >= KEEP:
            db.update("signals", {"signal_id": row["signal_id"]}, {"relevance": score})
            kept += 1
        elif score <= DROP:
            db.update("signals", {"signal_id": row["signal_id"]}, {"relevance": score})
            dropped += 1
        else:
            ambiguous.append({"signal_id": row["signal_id"], "title": row.get("title") or "", "summary": row.get("summary") or "", "rule": score})

    verified = 0
    if use_llm:
        for start in range(0, len(ambiguous), BATCH):
            chunk = ambiguous[start : start + BATCH]
            verdicts = _llm_batch(chunk, settings)
            for item in chunk:
                value = verdicts.get(item["signal_id"])
                if value is None:
                    db.update("signals", {"signal_id": item["signal_id"]}, {"relevance": item["rule"]})
                    continue
                db.update("signals", {"signal_id": item["signal_id"]}, {"relevance": round(value, 3)})
                verified += 1
    else:
        for item in ambiguous:
            db.update("signals", {"signal_id": item["signal_id"]}, {"relevance": item["rule"]})

    return {
        "signals": len(rows),
        "auto_keep": kept,
        "auto_drop": dropped,
        "ambiguous": len(ambiguous),
        "llm_checked": verified,
        "floor": FLOOR,
    }
