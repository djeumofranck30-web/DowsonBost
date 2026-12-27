"""CV text extraction from PDF/DOCX: native text, then OCR through vision models.

Extracted from ``app.py``; ``app`` re-exports these names for compatibility.
"""

from __future__ import annotations

import base64
import hashlib
import io
from config import (
    get_secret,
)
from constants import (
    MAX_OCR_PAGES,
    MIN_CV_TEXT_LENGTH,
)

from i18n import t
from services.llm import (  # noqa: F401
    _gemini_generate_content,
    call_openai_vision,
    configured_llm_backends,
)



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
    """OCR fallback using Gemini vision, or OpenAI vision if Gemini fails."""
    import fitz

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page_count = min(len(doc), MAX_OCR_PAGES)
    text_parts: list[str] = []

    ocr_prompt = (
        "Tu es un OCR expert. Extrais l'intégralité du texte visible de ce CV. "
        "Conserve la structure (sections, listes). "
        "Retourne uniquement le texte brut, sans commentaire ni markdown."
    )

    gemini_failed = False
    for page_index in range(page_count):
        page = doc[page_index]
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        image_b64 = base64.standard_b64encode(pixmap.tobytes("png")).decode("ascii")

        page_text = ""
        if configured_llm_backends().get("gemini") and not gemini_failed:
            try:
                page_text = _gemini_generate_content(
                    parts=[
                        {"text": ocr_prompt},
                        {"inline_data": {"mime_type": "image/png", "data": image_b64}},
                    ],
                )
            except RuntimeError:
                gemini_failed = True

        if not page_text and get_secret("OPENAI_API_KEY"):
            page_text = call_openai_vision(ocr_prompt, image_b64)

        if page_text:
            text_parts.append(page_text.strip())

    doc.close()

    if not text_parts and not get_secret("OPENAI_API_KEY") and not get_secret("GEMINI_API_KEY"):
        raise RuntimeError("OCR requis — configurez GEMINI_API_KEY ou OPENAI_API_KEY.")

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

