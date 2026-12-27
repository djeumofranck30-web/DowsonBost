"""Text read from a PDF."""

from __future__ import annotations

import fitz

from services.cv_extraction import extract_text_native


def test_narrow_spaces_of_a_justified_line_are_kept() -> None:
    """A justified CV has gaps under 3 points: the words must not be stuck together."""
    pdf = fitz.open()
    page = pdf.new_page()
    x = 50.0
    for word in ("Assistante", "administrative", "avec", "six", "ans"):
        page.insert_text((x, 100), word, fontsize=10)
        x += fitz.get_text_length(word, fontsize=10) + 2.2
    assert "Assistante administrative avec six ans" in extract_text_native(pdf.tobytes())
