"""Paragraph translation for extracted bodies, done once at extraction time.

The reader renders whatever ``text_zh`` the blocks carry, so translation never
waits on a user click; paragraphs already Chinese (or already translated) are
left alone, and any model failure just leaves the original text.
"""

from __future__ import annotations

import re
from typing import Any

from .. import llm
from ..config import Settings
from ..model_settings import effective as effective_model
from ..model_settings import models as model_choices
from ..util import map_concurrent

CJK = re.compile(r"[一-鿿]")
MAX_BATCH_CHARS = 2200
TRANSLATABLE = {"p", "h", "quote"}


def needs_zh(text: str) -> bool:
    letters = [c for c in text if c.strip()]
    if not letters:
        return False
    return len(CJK.findall(text)) / len(letters) < 0.3


def _batches(indexes: list[int], blocks: list[dict[str, Any]]) -> list[list[int]]:
    out: list[list[int]] = []
    current: list[int] = []
    size = 0
    for idx in indexes:
        length = len(str(blocks[idx].get("text") or ""))
        if current and size + length > MAX_BATCH_CHARS:
            out.append(current)
            current, size = [], 0
        current.append(idx)
        size += length
    if current:
        out.append(current)
    return out


def translate_blocks(blocks: list[dict[str, Any]], settings: Settings) -> bool:
    """Fill ``text_zh`` on every foreign paragraph; True when something changed."""
    eff = effective_model(settings)
    if not eff["enabled"]:
        return False
    todo = [
        i
        for i, block in enumerate(blocks)
        if block.get("t") in TRANSLATABLE
        and str(block.get("text") or "").strip()
        and not str(block.get("text_zh") or "").strip()
        and needs_zh(str(block.get("text") or ""))
    ]
    if not todo:
        return False

    def _one_batch(batch: list[int]) -> tuple[list[int], dict[str, Any]]:
        lines = [f'{n}. {str(blocks[i].get("text") or "")[:1200]}' for n, i in enumerate(batch)]
        messages = [
            {
                "role": "system",
                "content": (
                    "Translate each numbered paragraph into natural, faithful Chinese. "
                    "Keep numbers, code, citations and product/company names (Qwen4-35B-A3B, "
                    'OpenAI, GPT-5) in their usual form. Return strict JSON '
                    '{"translations": {"0": "中文", "1": "..."}} covering every index.'
                ),
            },
            {"role": "user", "content": "\n".join(lines)},
        ]
        parsed = None
        for model_name in model_choices(settings) or [eff["model"]]:
            parsed = llm.complete_json(
                messages, settings, temperature=0, max_tokens=3000, timeout=90, model=model_name
            )
            if parsed:
                break
        raw = (parsed or {}).get("translations")
        return batch, raw if isinstance(raw, dict) else {}

    # batches are independent network calls; the blocks are written back here
    changed = False
    for batch, raw in map_concurrent(_one_batch, _batches(todo, blocks), settings.llm_concurrency):
        for n, idx in enumerate(batch):
            zh = str(raw.get(str(n)) or "").strip()
            if zh:
                blocks[idx]["text_zh"] = zh[:2000]
                changed = True
    return changed
