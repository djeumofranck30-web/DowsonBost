"""CV text extraction from PDF/DOCX: native text, then OCR through vision models.

Extracted from ``app.py``; ``app`` re-exports these names for compatibility.
"""

from __future__ import annotations

import base64
import hashlib
import io
from constants import (
    MAX_OCR_PAGES,
    MIN_CV_TEXT_LENGTH,
)

from i18n import t
from services.llm import can_read_images, read_image



def pdf_fingerprint(pdf_bytes: bytes) -> str:
    """Stable hash for cache keys based on PDF content."""
    return hashlib.sha256(pdf_bytes).hexdigest()


# ---------------------------------------------------------------------------
# PDF extraction (native text + OCR fallback)
# ---------------------------------------------------------------------------


def extract_text_native(pdf_bytes: bytes, *, max_pages: int | None = None) -> str:
    """Extract plain text from a PDF using pdfplumber."""
    import pdfplumber

    text_parts: list[str] = []
    pages = list(range(1, max_pages + 1)) if max_pages else None
    with pdfplumber.open(io.BytesIO(pdf_bytes), pages=pages) as pdf:
        for page in pdf.pages:
            # Relative to the font size: with the default (3 points), the narrow spaces of a justified text are lost.
            page_text = page.extract_text(x_tolerance_ratio=0.15)
            if page_text:
                text_parts.append(page_text)
    from cv_layout import normalize_extracted_cv_text

    return normalize_extracted_cv_text("\n".join(text_parts))


def extract_text_ocr(pdf_bytes: bytes) -> str:
    """OCR fallback, with the AI service in use."""
    import fitz

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page_count = min(len(doc), MAX_OCR_PAGES)
    text_parts: list[str] = []

    ocr_prompt = (
        "Tu es un OCR expert. Extrais l'intégralité du texte visible de ce CV. "
        "Conserve la structure (sections, listes). "
        "Retourne uniquement le texte brut, sans commentaire ni markdown."
    )

    if not can_read_images():
        doc.close()
        raise RuntimeError(t("api.cv.scanned"))

    for page_index in range(page_count):
        pixmap = doc[page_index].get_pixmap(matrix=fitz.Matrix(2, 2))
        page_text = read_image(ocr_prompt, base64.standard_b64encode(pixmap.tobytes("png")).decode("ascii"))
        if page_text:
            text_parts.append(page_text.strip())

    doc.close()
    return "\n".join(text_parts).strip()


def extract_text_ocr_gemini(pdf_bytes: bytes) -> str:
    """Backward-compatible alias."""
    return extract_text_ocr(pdf_bytes)


def extract_cv_text(pdf_bytes: bytes, filename: str = "") -> tuple[str, str]:
    """
    Extract CV text: DOCX / plain text, or PDF native then OCR.
    Returns (text, method) where method is 'native', 'ocr', 'docx' or 'txt'.
    """
    from services.cv_import import detect_document_kind, extract_document_text

    kind = detect_document_kind(pdf_bytes, filename)
    if kind in {"docx", "txt"}:
        return extract_document_text(pdf_bytes, filename)

    native_text = extract_text_native(pdf_bytes)
    if len(native_text) >= MIN_CV_TEXT_LENGTH:
        return native_text, "native"

    ocr_text = extract_text_ocr_gemini(pdf_bytes)
    if len(ocr_text) >= MIN_CV_TEXT_LENGTH:
        return ocr_text, "ocr"

    raise RuntimeError(t("api.cv.no_text"))

