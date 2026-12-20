"""Parse uploaded requirements documents, architecture JSON files, and diagram images."""

from __future__ import annotations

import base64
import io
import json
import os
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from pypdf import PdfReader

from agents.architecture_agent import coerce_architecture
from models.schemas import ArchitectureGraph

MAX_FILES = 5
MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB per file
MAX_EXTRACTED_CHARS = 30_000

TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".csv", ".yaml", ".yml", ".xml", ".html",
    ".mmd", ".mermaid", ".ts", ".tsx", ".js", ".jsx", ".py", ".sql",
}
IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

_DOCX_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass
class UploadedImage:
    filename: str
    mime_type: str
    base64_data: str


@dataclass
class ParsedUpload:
    extracted_text: str = ""
    uploaded_architecture: Optional[ArchitectureGraph] = None
    images: List[UploadedImage] = field(default_factory=list)
    file_names: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def extract_docx_text(raw: bytes) -> str:
    """Extract paragraph text from a .docx file using only Python stdlib."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValueError("Missing word/document.xml in DOCX archive.")
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError) as exc:
        raise ValueError(f"Invalid or corrupted DOCX file: {exc}") from exc

    paragraphs: List[str] = []
    for para in root.iter(f"{_DOCX_NS}p"):
        runs = [t.text for t in para.iter(f"{_DOCX_NS}t") if t.text]
        line = "".join(runs).strip()
        if line:
            paragraphs.append(line)
    return "\n".join(paragraphs)


def extract_pdf_text(raw: bytes) -> str:
    """Extract text from all pages of a PDF document."""
    try:
        reader = PdfReader(io.BytesIO(raw))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except Exception as exc:
        raise ValueError(f"Invalid or unreadable PDF file: {exc}") from exc
    return "\n\n".join(p for p in pages if p)


def try_parse_architecture_json(raw_text: str) -> Optional[ArchitectureGraph]:
    """Return an ArchitectureGraph if raw_text is a JSON object with nodes[] and edges[]."""
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get("nodes"), list) or not data["nodes"]:
        return None
    if not isinstance(data.get("edges"), list):
        return None
    arch = coerce_architecture(data)
    return arch if len(arch.nodes) >= 1 else None


def _decode_text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def parse_uploaded_files(files: Sequence[Tuple[str, bytes]]) -> ParsedUpload:
    """Validate and extract text, architecture JSON, and diagram images from uploaded files."""
    if len(files) > MAX_FILES:
        raise ValueError(f"Too many files ({len(files)}). Maximum is {MAX_FILES} files per upload.")

    sections: List[str] = []
    result = ParsedUpload()

    for filename, raw in files:
        safe_name = os.path.basename(filename or "upload").strip() or "upload"
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError(f"File '{safe_name}' exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MB limit.")

        ext = os.path.splitext(safe_name)[1].lower()
        result.file_names.append(safe_name)

        if ext == ".json":
            text = _decode_text(raw).strip()
            arch = try_parse_architecture_json(text)
            if arch is not None and result.uploaded_architecture is None:
                result.uploaded_architecture = arch
                summary = ", ".join(n.name for n in arch.nodes[:10])
                sections.append(
                    f"--- File: {safe_name} (architecture graph) ---\n"
                    f"Student uploaded an architecture JSON with {len(arch.nodes)} nodes and {len(arch.edges)} edges: {summary}."
                )
            else:
                sections.append(f"--- File: {safe_name} ---\n{text}")
        elif ext == ".pdf":
            text = extract_pdf_text(raw)
            if not text:
                result.warnings.append(
                    f"'{safe_name}' contained no extractable text — upload as an image (PNG/JPG) if it's a scanned diagram."
                )
            else:
                sections.append(f"--- File: {safe_name} ---\n{text}")
        elif ext == ".docx":
            text = extract_docx_text(raw)
            if not text:
                result.warnings.append(f"'{safe_name}' contained no extractable text.")
            else:
                sections.append(f"--- File: {safe_name} ---\n{text}")
        elif ext in IMAGE_MIME:
            b64 = base64.b64encode(raw).decode("ascii")
            result.images.append(UploadedImage(filename=safe_name, mime_type=IMAGE_MIME[ext], base64_data=b64))
        elif ext in TEXT_EXTENSIONS:
            text = _decode_text(raw).strip()
            if text:
                sections.append(f"--- File: {safe_name} ---\n{text}")
        else:
            raise ValueError(f"Unsupported file type '{ext or '(none)'}' for '{safe_name}'.")

    combined = "\n\n".join(sections)
    if len(combined) > MAX_EXTRACTED_CHARS:
        combined = combined[:MAX_EXTRACTED_CHARS] + "\n...[truncated]"
        result.warnings.append(f"Extracted text was truncated to {MAX_EXTRACTED_CHARS:,} characters.")
    result.extracted_text = combined
    return result
