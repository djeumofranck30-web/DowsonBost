"""Import CV text from PDF, DOCX or plain text without extra heavy parsers."""

from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree as ET

from constants import MIN_CV_TEXT_LENGTH

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# Word writes text boxes twice: the second copy is for old versions.
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_MAX_DOCX_XML_BYTES = 20 * 1024 * 1024


def detect_document_kind(data: bytes, filename: str = "") -> str:
    """Return ``pdf``, ``docx``, ``txt`` or ``unknown``."""
    name = (filename or "").strip().lower()
    if name.endswith(".docx"):
        return "docx"
    if name.endswith(".pdf"):
        return "pdf"
    if name.endswith(".txt"):
        return "txt"
    head = bytes(data or b"")[:8]
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK") and _zip_has_word_document(data):
        return "docx"
    try:
        sample = bytes(data or b"")[:4000].decode("utf-8")
    except UnicodeDecodeError:
        return "unknown"
    if sample.strip():
        return "txt"
    return "unknown"


def _zip_has_word_document(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return "word/document.xml" in archive.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def _collect_paragraphs(node: ET.Element, lines: list[str]) -> None:
    """Append one line per paragraph; text boxes inside a paragraph get their own lines."""
    if node.tag == _FALLBACK:
        return
    if node.tag == f"{_W_NS}p":
        lines.append("")
        own, boxes = len(lines) - 1, []

        def walk(element: ET.Element) -> None:
            for child in element:
                if child.tag == _FALLBACK:
                    continue
                if child.tag == f"{_W_NS}p":
                    boxes.append(child)
                elif child.tag == f"{_W_NS}t":
                    lines[own] += child.text or ""
                elif child.tag in (f"{_W_NS}tab", f"{_W_NS}br"):
                    lines[own] += " " if child.tag.endswith("tab") else "\n"
                else:
                    walk(child)

        walk(node)
        for box in boxes:
            _collect_paragraphs(box, lines)
        return
    for child in node:
        _collect_paragraphs(child, lines)


def extract_docx_text(data: bytes) -> str:
    """Read paragraph text from a Word .docx (Office Open XML)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            # Name and contact details are often in the page header.
            headers = sorted(n for n in archive.namelist() if re.fullmatch(r"word/header\d*\.xml", n))
            names = [*headers, "word/document.xml"]
            if sum(archive.getinfo(name).file_size for name in names) > _MAX_DOCX_XML_BYTES:
                raise RuntimeError("Fichier DOCX trop volumineux.")
            roots = [ET.fromstring(archive.read(name)) for name in names]
    except (KeyError, OSError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise RuntimeError("Fichier DOCX illisible.") from exc
    paragraphs: list[str] = []
    for root in roots:
        _collect_paragraphs(root, paragraphs)
    paragraphs = list(filter(None, (line.strip() for line in paragraphs)))
    from cv_layout import normalize_extracted_cv_text

    return normalize_extracted_cv_text("\n".join(paragraphs))


def extract_plain_text(data: bytes) -> str:
    from cv_layout import normalize_extracted_cv_text

    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return normalize_extracted_cv_text(data.decode(encoding))
        except UnicodeDecodeError:
            continue
    return normalize_extracted_cv_text(data.decode("utf-8", errors="ignore"))


def extract_document_text(data: bytes, filename: str = "") -> tuple[str, str]:
    """Extract candidate text and the method used (``docx``, ``txt``, or empty).

    PDF extraction stays in ``app.extract_cv_text`` (native + OCR).
    """
    kind = detect_document_kind(data, filename)
    if kind == "docx":
        text = extract_docx_text(data)
        if len(text) < MIN_CV_TEXT_LENGTH:
            raise RuntimeError(
                "Impossible d'extraire suffisamment de texte du DOCX."
            )
        return text, "docx"
    if kind == "txt":
        text = extract_plain_text(data)
        if len(text) < MIN_CV_TEXT_LENGTH:
            raise RuntimeError("Le fichier texte du CV est trop court.")
        return text, "txt"
    return "", kind
