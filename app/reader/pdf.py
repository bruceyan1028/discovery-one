"""Layout-aware PDF parsing for papers (pdfplumber chars + pypdfium2 crops).

LaTeX PDFs place glyphs individually, so naive word extraction loses spaces and
mis-detects headings. This module rebuilds lines from characters using gap
analysis, detects sections by size/keyword, keeps math lines as `eq` blocks,
extracts tables with their bounding boxes (and removes their text from the
prose), and crops figures as the region above each "Figure N" caption — vector
figures have no embedded image object to pull out.

A heavy-formula backend (Docling / MinerU) can replace ``extract_pdf_blocks``
later; the view layer only cares about the block dicts.
"""

from __future__ import annotations

import io
import re
import threading
from pathlib import Path
from typing import Any

from ..config import Settings
from ..fetch import FetchError, safe_get
from ..util import truncate

# PDFium (pypdfium2) is not thread-safe, and ``extract_pending`` runs page
# extraction on several threads; two renders at once segfault the process.
_PDFIUM_LOCK = threading.Lock()

ARXIV = re.compile(r"^https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/([^?#]+?)(?:v\d+)?(?:\.pdf)?/?$", re.IGNORECASE)
SECTION = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+[A-Za-z].{0,80}|(?:abstract|introduction|related work|background|method|methods|"
    r"approach|experiments?|results?|evaluation|analysis|discussion|conclusion|limitations|future work))$",
    re.IGNORECASE,
)
REFERENCES = re.compile(r"^(references|bibliography)\b", re.IGNORECASE)
CAPTION = re.compile(r"^(figure|fig\.?|table)\s*\d+", re.IGNORECASE)
MATH = set("=+−±∑∏∫√≈≤≥∞∂αβγδεθλμσπφψωΔΩ∇⋅×÷∈∉⊂⊆∪∩→←↔⟨⟩")
MAX_BYTES = 40 * 1024 * 1024
MAX_PAGES = 24
MAX_BLOCKS = 80
PAGE_SCALE = 2.0


def arxiv_pdf_url(url: str) -> str | None:
    match = ARXIV.match((url or "").strip())
    if not match:
        return None
    return f"https://arxiv.org/pdf/{match.group(1)}.pdf"


def _chars_to_lines(page: Any) -> list[dict[str, Any]]:
    chars = [c for c in page.chars if (c.get("text") or "").strip()]
    if not chars:
        return []
    chars.sort(key=lambda c: (round(c["top"], 1), c["x0"]))
    rows: list[list[dict[str, Any]]] = []
    for char in chars:
        if rows and abs(rows[-1][0]["top"] - char["top"]) <= 2.5:
            rows[-1].append(char)
        else:
            rows.append([char])

    lines: list[dict[str, Any]] = []
    for row in rows:
        row.sort(key=lambda c: c["x0"])
        pieces: list[str] = []
        prev = None
        for char in row:
            size = float(char.get("size") or 10)
            if prev is not None:
                gap = float(char["x0"]) - float(prev["x1"])
                if gap > size * 0.14:
                    pieces.append(" ")
            pieces.append(char["text"])
            prev = char
        text = " ".join("".join(pieces).split())
        if not text:
            continue
        lines.append(
            {
                "text": text,
                "top": float(min(c["top"] for c in row)),
                "bottom": float(max(c["bottom"] for c in row)),
                "x0": float(min(c["x0"] for c in row)),
                "x1": float(max(c["x1"] for c in row)),
                "size": sorted(float(c.get("size") or 10) for c in row)[len(row) // 2],
            }
        )
    return lines


def _is_math(text: str) -> bool:
    marks = sum(1 for ch in text if ch in MATH)
    letters = sum(ch.isalpha() for ch in text)
    return marks >= 4 and letters < max(3, len(text) * 0.5)


def _is_heading(text: str, size: float, body_size: float) -> bool:
    words = text.split()
    letters = sum(ch.isalpha() for ch in text)
    if letters < 10 or len(text) > 90 or not 1 <= len(words) <= 12:
        return False
    if text.rstrip().endswith(("-", "‐", "–")):
        return False
    clean = re.sub(r"^[a-z]?\s*", "", text)
    if SECTION.match(clean):
        return True
    return size >= body_size * 1.2 and len(words) <= 8


def _two_columns(lines: list[dict[str, Any]], width: float) -> tuple[list, list]:
    mid = width / 2
    left = [ln for ln in lines if ln["x1"] <= mid + 10]
    right = [ln for ln in lines if ln["x0"] >= mid - 10]
    spanning = [ln for ln in lines if ln not in left and ln not in right]
    if len(left) >= 6 and len(right) >= 6 and len(spanning) <= max(2, len(lines) // 6):
        return left, right
    return lines, []


def _figure_boxes(page: Any, table_boxes: list[tuple[float, float, float, float]]) -> list[tuple[float, float, float, float]]:
    """Vector art (curves/lines/rects) clusters into figures; captions are only hints."""
    prims = [*getattr(page, "curves", []), *getattr(page, "lines", []), *getattr(page, "rects", [])]
    clusters: list[list[float]] = []
    for prim in prims:
        box = [float(prim["x0"]), float(prim["top"]), float(prim["x1"]), float(prim["bottom"])]
        if box[2] - box[0] < 0.5 and box[3] - box[1] < 0.5:
            continue
        merged = False
        for cluster in clusters:
            if not (box[0] > cluster[2] + 25 or cluster[0] > box[2] + 25 or box[1] > cluster[3] + 25 or cluster[1] > box[3] + 25):
                cluster[0] = min(cluster[0], box[0])
                cluster[1] = min(cluster[1], box[1])
                cluster[2] = max(cluster[2], box[2])
                cluster[3] = max(cluster[3], box[3])
                merged = True
                break
        if not merged:
            clusters.append(box)
    out = []
    for cluster in clusters:
        width, height = cluster[2] - cluster[0], cluster[3] - cluster[1]
        if height < 80 or width < 100:
            continue
        if any(cluster[0] < b[2] and cluster[2] > b[0] and cluster[1] < b[3] and cluster[3] > b[1] for b in table_boxes):
            continue
        out.append(tuple(round(v, 1) for v in cluster))
    out.sort(key=lambda b: b[1])
    return out[:4]


def _crop(pdf_bytes: bytes, page_index: int, box: tuple[float, float, float, float], out: Path) -> bool:
    """box is pdfplumber's (x0, top, x1, bottom), origin top-left."""
    try:
        import pypdfium2 as pdfium

        with _PDFIUM_LOCK:
            pdf = pdfium.PdfDocument(io.BytesIO(pdf_bytes))
            page = pdf[page_index]
            height = page.get_height()
            left, top, right, bottom = box
            crop = (left, height - bottom, right, height - top)  # pdfium wants bottom-left origin
            bitmap = page.render(scale=PAGE_SCALE, crop=crop)
            image = bitmap.to_pil()
            out.parent.mkdir(parents=True, exist_ok=True)
            image.save(out)
            return image.width >= 80 and image.height >= 60
    except Exception:
        return False


def extract_pdf_blocks(
    url: str,
    settings: Settings,
    *,
    signal_id: str = "",
    max_blocks: int = MAX_BLOCKS,
) -> list[dict[str, Any]] | None:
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
        import pdfplumber
    except ImportError:
        from .pdf_legacy import extract_pdf_blocks as legacy

        return legacy(url, settings, signal_id=signal_id, max_blocks=max_blocks)

    blocks: list[dict[str, Any]] = []
    media_dir = Path(settings.site_dir) / "media" / "papers"
    para: list[str] = []

    def flush() -> None:
        text = " ".join(para).strip()
        para.clear()
        if len(text) < 60:
            return
        words = text.split()
        alpha = sum(1 for w in words if sum(ch.isalpha() for ch in w) >= 3)
        if len(words) >= 3 and alpha / len(words) < 0.3:
            return
        if _is_math(text):
            blocks.append({"t": "eq", "text": truncate(text, 400)})
            return
        blocks.append({"t": "p", "text": truncate(text, 2000)})

    in_refs = False
    try:
        with pdfplumber.open(io.BytesIO(result.body)) as pdf:
            for page_index, page in enumerate(pdf.pages[:MAX_PAGES]):
                if in_refs or len(blocks) >= max_blocks:
                    break
                lines = _chars_to_lines(page)
                if not lines:
                    continue
                width = float(page.width)
                left, right = _two_columns(lines, width)
                ordered = left + right
                body_size = max(9.0, sum(ln["size"] for ln in ordered) / len(ordered))

                # tables first, so their prose copy can be removed
                table_boxes: list[tuple[float, float, float, float]] = []
                try:
                    for table in page.find_tables():
                        rows = [
                            [" ".join((cell or "").split()) for cell in row]
                            for row in table.extract()
                            if row
                        ]
                        rows = [row for row in rows if any(row)]
                        if len(rows) >= 2:
                            flush()
                            blocks.append(
                                {"t": "table", "head": rows[0][:8], "rows": [row[:8] for row in rows[1:14]], "caption": ""}
                            )
                            table_boxes.append(tuple(float(v) for v in table.bbox))
                except Exception:
                    table_boxes = [] if not table_boxes else table_boxes

                def in_table(line: dict[str, Any], boxes: list[tuple[float, float, float, float]] = table_boxes) -> bool:
                    cx = (line["x0"] + line["x1"]) / 2
                    cy = (line["top"] + line["bottom"]) / 2
                    return any(b[0] - 2 <= cx <= b[2] + 2 and b[1] - 2 <= cy <= b[3] + 2 for b in boxes)

                # figures: clusters of vector primitives (captions are hints only)
                figures: list[dict[str, Any]] = []
                captions = [ln for ln in ordered if CAPTION.match(ln["text"]) and len(ln["text"]) <= 200]
                for box in _figure_boxes(page, table_boxes):
                    caption = ""
                    for cap in captions:
                        if box[1] - 30 <= cap["top"] <= box[3] + 60:
                            caption = cap["text"][:200]
                            break
                    name = f"{signal_id or 'paper'}-p{page_index + 1}-{len(figures) + 1}.png"
                    if _crop(result.body, page_index, (box[0] - 4, box[1] - 4, box[2] + 4, box[3] + 4), media_dir / name):
                        figures.append({"t": "img", "src": f"../media/papers/{name}", "caption": caption, "top": box[1]})

                emitted = set()
                for line in ordered:
                    text = line["text"]
                    if not text or in_table(line):
                        continue
                    if REFERENCES.match(text):
                        flush()
                        in_refs = True
                        break
                    if CAPTION.match(text) and len(text) <= 200:
                        flush()
                        figure = next((f for f in figures if f["top"] == line["top"]), None)
                        if figure and figure["top"] not in emitted:
                            emitted.add(figure["top"])
                            blocks.append({k: v for k, v in figure.items() if k != "top"})
                        else:
                            blocks.append({"t": "p", "text": truncate(text, 400)})
                        continue
                    for figure in figures:
                        if figure["top"] <= line["bottom"] and figure["top"] not in emitted:
                            emitted.add(figure["top"])
                            flush()
                            blocks.append({k: v for k, v in figure.items() if k != "top"})
                    if _is_math(text):
                        flush()
                        blocks.append({"t": "eq", "text": truncate(text, 400)})
                        continue
                    if _is_heading(text, line["size"], body_size):
                        flush()
                        blocks.append({"t": "h", "text": truncate(text, 160)})
                        continue
                    para.append(text)
                flush()
    except Exception:
        return None

    if len(blocks) < 3:
        return None
    return blocks[:max_blocks]
