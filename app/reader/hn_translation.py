"""Build-time Chinese for public HN submissions and the displayed discussion excerpts."""
from __future__ import annotations

import re
import textwrap

from .. import gtranslate
from .translate import CJK, needs_zh

_PREFIX = re.compile(r"^(Show|Ask|Launch|Tell) HN\s*[:：]\s*", re.I)
_PROJECT = re.compile(r"^([A-Z][\w.+-]*(?: [\w.+-]+){0,2})(?:\s*[:：]\s*|\s+[–—-]\s+)(?=\S)")
_COMPARISON = re.compile(r"([A-Z][\w.+-]*(?: [A-Z][\w.+-]*){0,2}) for ([A-Z][\w.+-]*)")
_LABELS = {"show": "展示", "ask": "提问", "launch": "发布", "tell": "分享"}
_LITERAL = re.compile(r"https?://[^\s<>]+|[\w.+-]+@[\w.-]+\.\w+|`[^`\n]+`")
_TOKEN = re.compile(r"D1HN\d+QXZ", re.I)


def _prepare(text: str) -> tuple[str, dict[str, str]]:
    literals: dict[str, str] = {}

    def save(match: re.Match[str]) -> str:
        key = f"D1HN{len(literals)}QXZ"
        literals[key] = match[0]
        return key

    return _LITERAL.sub(save, text), literals


def _restore(text: str, literals: dict[str, str]) -> str:
    tokens = [t.upper() for t in _TOKEN.findall(text)]
    if sorted(tokens) != sorted(literals) or re.search(r"D1TERM\d+QXZ", text, re.I):
        return ""
    return _TOKEN.sub(lambda m: literals[m[0].upper()], text).strip()


def translate(view: dict) -> dict:
    """Key the result by exact source text. Missing and repeated paragraphs never shift a pair."""
    title = view["ask"]
    stored = view.get("titleZh") or ""
    result: dict[str, str] = {}
    if stored.strip() != title and CJK.search(stored):
        result[title] = stored
    paragraphs = [title, *view["body"]]
    for pick in view.get("picks", []):
        paragraphs.extend(p.strip() for p in pick["text"].split("\n\n") if p.strip())

    pieces: list[str] = []
    slots = []
    partial = False
    # Ingest caps submissions at 15k characters plus three 600-character replies.
    remaining = 18000
    for source in dict.fromkeys(paragraphs):
        if source in result or not needs_zh(source):
            continue
        prefix = _PREFIX.match(source) if source == title else None
        text = source[prefix.end():] if prefix else source
        label = f"HN {_LABELS[prefix[1].lower()]} · " if prefix else ""
        # A launch title often starts with a product name and a separator.
        # Translate the description on its own so the name cannot be rewritten.
        if prefix and prefix[1].lower() in {"show", "launch"}:
            if project := _PROJECT.match(text):
                label += project[1] + " · "
                text = text[project.end():]
                # Keep both names in the common "Product: X for Y" pitch.
                if comparison := _COMPARISON.fullmatch(text):
                    result[source] = f"{label}{comparison[2]} 版 {comparison[1]}"
                    continue
            elif re.fullmatch(r"[A-Z][\w.+-]*", text):
                result[source] = label + text
                continue
        if not re.search(r"[a-zA-Z]", _LITERAL.sub("", text)):
            continue
        if len(text) > remaining or len(slots) >= 128:
            partial = True
            continue
        remaining -= len(text)
        protected, literals = _prepare(text)
        parts = textwrap.wrap(protected, width=1200, break_on_hyphens=False)
        slots.append((source, label, literals, len(pieces), len(parts)))
        pieces.extend(parts)

    if pieces:
        translated = gtranslate.translate_texts(pieces, preserve_terms=True, budget=10)
        for source, label, literals, start, count in slots:
            parts = translated[start:start + count]
            # Never replace a long paragraph with a translated prefix.
            if len(parts) == count and all(parts):
                zh = _restore(" ".join(parts), literals)
                if zh and (CJK.search(zh) or label) and zh != source:
                    result[source] = label + zh
                    continue
                if zh == source:
                    continue
            partial = True
    return {"translations": result, "partial": partial}
