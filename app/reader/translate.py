"""Paragraph translation for extracted bodies, done once at extraction time.

The reader renders whatever ``text_zh`` the blocks carry, so translation never
waits on a user click; paragraphs already Chinese (or already translated) are
left alone, and any model failure just leaves the original text. The model is
preferred when its budget allows it; the rest falls back to Google Translate so
a stateless daily build still ships a translated page.
"""

from __future__ import annotations

import re
from typing import Any

from .. import gtranslate, llm
from ..config import Settings
from ..model_settings import effective as effective_model
from ..model_settings import models as model_choices
from ..util import map_concurrent

CJK = re.compile(r"[一-鿿]")
MAX_BATCH_CHARS = 2200
MAX_PARAGRAPH_CHARS = 1200
TRANSLATABLE = {"p", "h", "quote"}


def needs_zh(text: str) -> bool:
    letters = [c for c in text if c.strip()]
    if not letters:
        return False
    return len(CJK.findall(text)) / len(letters) < 0.3


def _has_inline_code(block: dict[str, Any]) -> bool:
    # A paragraph translation is one string. Never substitute a translated
    # prefix for a longer original, or submit inline code to a service.
    spans = block.get("inlines")
    return isinstance(spans, list) and any(
        isinstance(span, dict) and span.get("code") is True for span in spans
    )


def untranslated(blocks: list[dict[str, Any]]) -> list[int]:
    """Indexes of foreign text blocks that carry no Chinese yet."""
    return [
        index
        for index, block in enumerate(blocks)
        if isinstance(block, dict)
        and isinstance(block.get("t"), str)
        and block["t"] in TRANSLATABLE
        and not _has_inline_code(block)
        and isinstance(block.get("text"), str)
        and len(block["text"]) <= MAX_PARAGRAPH_CHARS
        and not str(block.get("text_zh") or "").strip()
        and needs_zh(block["text"])
    ]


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


def _translate_with_model(blocks: list[dict[str, Any]], indexes: list[int], settings: Settings) -> None:
    def _one_batch(batch: list[int]) -> tuple[list[int], dict[str, Any]]:
        lines = [f'{n}. {blocks[i]["text"]}' for n, i in enumerate(batch)]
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
        for model_name in model_choices(settings) or [effective_model(settings)["model"]]:
            parsed = llm.complete_json(
                messages, settings, temperature=0, max_tokens=3000, timeout=90, model=model_name
            )
            if parsed:
                break
        raw = (parsed or {}).get("translations")
        return batch, raw if isinstance(raw, dict) else {}

    for batch, raw in map_concurrent(_one_batch, _batches(indexes, blocks), settings.llm_concurrency):
        for n, idx in enumerate(batch):
            zh = str(raw.get(str(n)) or "").strip()
            if zh:
                blocks[idx]["text_zh"] = zh


def translate_blocks(
    blocks: list[dict[str, Any]],
    settings: Settings,
    *,
    use_llm: bool = True,
) -> bool:
    """Fill ``text_zh`` on eligible whole paragraphs; True when something changed.

    ``use_llm`` lets the caller spend its bounded model budget on the first
    views of a run; anything the model does not cover goes through Google
    Translate, so coverage no longer depends on that budget.
    """
    todo = untranslated(blocks)
    if not todo:
        return False
    changed = False

    if use_llm and effective_model(settings)["enabled"]:
        _translate_with_model(blocks, todo, settings)
        if any(str(blocks[index].get("text_zh") or "").strip() for index in todo):
            changed = True
        todo = [index for index in todo if not str(blocks[index].get("text_zh") or "").strip()]

    if todo and getattr(settings, "google_translate", True):
        translated = gtranslate.translate_texts([str(blocks[index].get("text") or "") for index in todo])
        for index, zh in zip(todo, translated, strict=False):
            if zh:
                blocks[index]["text_zh"] = zh
                changed = True

    return changed
