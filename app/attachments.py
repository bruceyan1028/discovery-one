"""Small, per-turn uploads. Never save user-provided filenames as paths."""

import base64
import io
import zipfile
from pathlib import PurePath
from xml.etree import ElementTree

from pydantic import BaseModel, ConfigDict, Field

MAX_BYTES = 6 * 1024 * 1024
TEXT = {".txt", ".md", ".csv", ".json", ".py", ".log", ".js", ".ts", ".yml", ".yaml", ".html", ".xml"}
IMAGES = {
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".webp": ("image/webp", b"RIFF"),
}
IMAGES[".jpeg"] = IMAGES[".jpg"]


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=180, pattern=r"^[^/\\\x00-\x1f]+$")
    data: str = Field(min_length=1, max_length=MAX_BYTES * 4 // 3)


def _document(ext, raw):
    if ext in TEXT:
        return raw.decode("utf-8-sig")
    if ext == ".docx":
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_BYTES:
                raise ValueError()
            xml = archive.read(info)
            if b"<!DOCTYPE" in xml.upper():
                raise ValueError()
            return "\n".join(
                n.text for n in ElementTree.fromstring(xml).iter() if n.tag.endswith("}t") and n.text
            )
    if ext == ".pdf":
        from pypdf import PdfReader

        pdf = PdfReader(io.BytesIO(raw))
        if pdf.is_encrypted or len(pdf.pages) > 60:
            raise ValueError()
        parts = []
        for page in pdf.pages:
            stream = page.get_contents()
            if stream and len(stream.get_data()) > 8_000_000:
                raise ValueError()
            parts.append(page.extract_text() or "")
            if sum(map(len, parts)) > 60000:
                raise ValueError()
        return "\n".join(parts)
    raise ValueError()


def unpack(files):
    docs, images = [], []
    size = chars = 0
    for item in files:
        try:
            raw = base64.b64decode(item.data, validate=True)
            size += len(raw)
            if not raw or size > MAX_BYTES:
                raise ValueError()
            ext = PurePath(item.name).suffix.lower()
            if ext in IMAGES:
                mime, magic = IMAGES[ext]
                if not raw.startswith(magic) or (ext == ".webp" and raw[8:12] != b"WEBP"):
                    raise ValueError()
                images.append((mime, item.data))
            else:
                text = _document(ext, raw)
                chars += len(text)
                if not text.strip() or "\0" in text or chars > 60000:
                    raise ValueError()
                docs.append({"name": item.name, "text": text})
        except Exception:
            raise ValueError("请检查附件格式、大小或可提取的文字") from None
    return docs, images
