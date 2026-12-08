"""PDF text for paper sources (arXiv abs links point at the paper, not its text).

arXiv's abs page only carries metadata and the abstract; the actual sections
live in the PDF. This module rewrites abs/links to the PDF, fetches it with the
same SSRF-safe client (a larger byte budget), and turns the text into reading
blocks with simple heading detection.
"""

from __future__ import annotations

import io
import re
from typing import Any

from ..config import Settings
from ..fetch import FetchError, safe_get
from ..util import truncate

ARXIV = re.compile(r"^https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/([^?#]+?)(?:v\d+)?(?:\.pdf)?/?$", re.IGNORECASE)
HEADING = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+\S.{0,90}|(?:abstract|introduction|related work|background|method|methods|"
    r"approach|experiments?|results?|evaluation|analysis|discussion|conclusion|limitations|future work|"
    r"references|acknowledg\w*))$",
    re.IGNORECASE,
)
REFERENCES = re.compile(r"^(references|bibliography|acknowledg\w*)\b", re.IGNORECASE)
MAX_BYTES = 40 * 1024 * 1024


def arxiv_pdf_url(url: str) -> str | None:
    match = ARXIV.match((url or "").strip())
    if not match:
        return None
    return f"https://arxiv.org/pdf/{match.group(1)}.pdf"


def _clean_lines(pages: list[str]) -> list[str]:
    lines = [line.strip() for page in pages for line in page.splitlines()]
    counts: dict[str, int] = {}
    for line in lines:
        if 0 < len(line) <= 120:
            counts[line] = counts.get(line, 0) + 1
    noise = {line for line, n in counts.items() if n >= 3}
    return [line for line in lines if line and line not in noise]


def extract_pdf_blocks(url: str, settings: Settings, *, max_blocks: int = 40) -> list[dict[str, Any]] | None:
    target = arxiv_pdf_url(url)
    if not target:
        return None
    try:
        result = safe_get(target, settings=settings, max_bytes=MAX_BYTES, accept="application/pdf")
    except FetchError:
        return None
    if not result.body[:1024].lstrip().startswith(b"%PDF"):
        return None
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(result.body))
        pages = [(page.extract_text() or "") for page in reader.pages[:60]]
    except Exception:
        return None

    blocks: list[dict[str, Any]] = []
    para: list[str] = []
    in_refs = False

    def flush() -> None:
        text = " ".join(para).strip()
        para.clear()
        if len(text) < 60:
            return
        # figure axes and table dumps are mostly digits
        digits = sum(1 for ch in text if ch.isdigit())
        if digits / max(1, len(text)) > 0.4:
            return
        # figure legends end without sentence punctuation; prose does not
        if len(text) < 100 and not text.rstrip().endswith((".", "。", "!", "?", "”")):
            return
        words = text.split()
        alpha_words = sum(1 for w in words if sum(ch.isalpha() for ch in w) >= 3)
        if len(words) >= 3 and alpha_words / len(words) < 0.35:
            return
        blocks.append({"t": "p", "text": truncate(text, 2000)})

    for line in _clean_lines(pages):
        if REFERENCES.match(line):
            flush()
            in_refs = True
            continue
        if in_refs:
            continue
        length = len(line)
        if 3 <= length <= 96 and HEADING.match(line) and sum(ch.isalpha() for ch in line) >= 5:
            flush()
            blocks.append({"t": "h", "text": line})
            continue
        if length < 12 and not para:
            continue  # page numbers and stray headers
        para.append(line)
        if len(blocks) >= max_blocks:
            break
    flush()
    if len(blocks) < 3:
        return None
    return blocks[:max_blocks]
