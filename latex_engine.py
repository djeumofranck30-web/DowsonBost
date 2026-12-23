"""Turn LaTeX sources into PDF files: escape what people typed, then run pdflatex."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import unicodedata
from pathlib import Path
from typing import Any

from observability import get_logger

logger = get_logger(__name__)

# The free host has 0.1 CPU: half a second here takes many seconds there.
LATEX_TIMEOUT_SECONDS = 90
# One compilation holds about 60 MB: the free host has 512 MB for everything.
_SLOTS = threading.Semaphore(2)

_PREAMBLE = r"""\documentclass[10pt]{article}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{lmodern}
\usepackage{color,graphicx}
\usepackage[a4paper,margin=0pt]{geometry}
\input{glyphtounicode}
\pdfgentounicode=1
\pagestyle{empty}
\frenchspacing
"""


class LatexError(RuntimeError):
    """The PDF could not be produced."""


_ESCAPES = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "%": r"\%",
    "_": r"\_",
    "^": r"\textasciicircum{}",
    "~": r"\textasciitilde{}",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
    "|": r"\textbar{}",
    '"': r"\textquotedbl{}",
    "`": r"\textasciigrave{}",
    # Two in a row would become a dash or a quotation mark.
    "-": "-{}",
    ",": ",{}",
    "'": "'{}",
    "€": r"\texteuro{}",
    "•": r"\textbullet{}",
    "·": r"\textperiodcentered{}",
    "°": r"\textdegree{}",
    "²": r"\texttwosuperior{}",
    "³": r"\textthreesuperior{}",
    "¹": r"\textonesuperior{}",
    "©": r"\textcopyright{}",
    "®": r"\textregistered{}",
    "™": r"\texttrademark{}",
    "±": r"\textpm{}",
    "×": r"\texttimes{}",
    "÷": r"\textdiv{}",
    "µ": r"\textmu{}",
    "§": r"\S{}",
    "\u00a0": "~",
    "…": r"\dots{}",
    "→": r"\textrightarrow{}",
    "←": r"\textleftarrow{}",
}
# Letters and punctuation that the T1 fonts draw as they are.
_T1_CHARS = frozenset(
    "ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖØŒÙÚÛÜÝÞŸàáâãäåæçèéêëìíîïðñòóôõöøœùúûüýþÿß"
    "ĂĄĆČĎĐĘĚĞĹĽŁŃŇŊŐŔŘŚŠŞŤŢŰŮŹŽŻİăąćčďđęěğĺľłńňŋőŕřśšşťţűůźžżı"
    "–—‘’‚“”„«»‹›¡¿"
)
_REPLACEMENTS = {
    **dict.fromkeys("‐‑‒−", "-"),
    **dict.fromkeys("‣⁃∙●○■□▪▫►▶▸➢➤✓✔☑◆◇", "•"),
    "ª": "a",
    "º": "°",
}
# French puts a space before these marks: a line must not start with one of them.
_STUCK_SPACE_RE = re.compile(r" (?=[%€:;!?»](?:[ .,)]|$))|(?<=«) ")
_LONG_WORD_RE = re.compile(r"\S{41,}")


def _escape_char(char: str) -> str:
    if escaped := _ESCAPES.get(char):
        return escaped
    if (char.isascii() and char.isprintable()) or char in _T1_CHARS:
        return char
    base = "".join(c for c in unicodedata.normalize("NFKD", char) if not unicodedata.combining(c))
    if base and base != char:
        return "".join(map(_escape_char, base))
    # A letter the fonts do not have leaves a mark; an emoji or an icon only leaves.
    return "?" if unicodedata.category(char)[0] == "L" else ""


def tex_escape(value: Any) -> str:
    """Text as LaTeX prints it. Nothing a candidate or an AI wrote can become a command."""
    text = unicodedata.normalize("NFC", str(value if value is not None else ""))
    text = "".join(_REPLACEMENTS.get(char, char) for char in " ".join(text.split()))
    text = _STUCK_SPACE_RE.sub("\u00a0", text)

    def _word(word: str) -> str:
        return "".join(map(_escape_char, word))

    # A long address or key would run off the page: it may be cut every 20 characters.
    parts, start = [], 0
    for found in _LONG_WORD_RE.finditer(text):
        word = found.group()
        parts.append(_word(text[start : found.start()]))
        parts.append(r"\allowbreak{}".join(_word(word[i : i + 20]) for i in range(0, len(word), 20)))
        start = found.end()
    return "".join(parts) + _word(text[start:])


def fitted_page(attempts: list[str], *, height_mm: float) -> str:
    """Source of a one-page A4 document: the first attempt no higher than ``height_mm``.

    LaTeX measures them all in one run. The last one is shrunk when none fits.
    """
    tries = "\n".join(
        "\\iffits\\else\n"
        f"\\setbox\\sheet\\vbox{{\\hsize=210mm \\parindent=0pt \\parskip=0pt \\sloppy\n"
        f"\\hyphenpenalty=10000 \\topskip=0pt\n{attempt}\n}}%\n"
        f"\\ifdim\\dimexpr\\ht\\sheet+\\dp\\sheet\\relax>{height_mm}mm \\else\\fitstrue\\fi\n"
        "\\fi"
        for attempt in attempts
    )
    return (
        f"{_PREAMBLE}\\newif\\iffits \\newbox\\sheet\n"
        "\\begin{document}\n\\parindent=0pt \\topskip=0pt \\offinterlineskip\n"
        f"{tries}\n"
        "\\vbox to 297mm{\\iffits\\box\\sheet\\else"
        f"\\hbox to 210mm{{\\hss\\resizebox{{!}}{{{height_mm}mm}}{{\\box\\sheet}}\\hss}}\\fi\\vss}}\n"
        "\\end{document}\n"
    )


def compile_latex(source: str) -> bytes:
    """PDF of a LaTeX source, compiled alone in a temporary folder."""
    engine = shutil.which("pdflatex")
    if not engine:
        raise LatexError("pdflatex is not installed (packages texlive-latex-base and lmodern)")
    with _SLOTS, tempfile.TemporaryDirectory(prefix="latex-") as folder:
        Path(folder, "document.tex").write_text(source, encoding="utf-8")
        try:
            run = subprocess.run(
                [engine, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "document.tex"],
                cwd=folder,
                # No server key in there; files outside the folder stay out of reach.
                env={
                    "PATH": os.environ.get("PATH", ""),
                    "HOME": folder,
                    "openin_any": "p",
                    "openout_any": "p",
                },
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=LATEX_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise LatexError("pdflatex took too long") from exc
        pdf = Path(folder, "document.pdf")
        if run.returncode or not pdf.exists():
            log = run.stdout.decode("utf-8", errors="replace")
            # Only the error line: the rest of the log quotes the candidate's document.
            error = next((line for line in log.splitlines() if line.startswith("!")), "no PDF")
            logger.error("pdflatex failed: %s", error)
            raise LatexError(f"pdflatex: {error}")
        return pdf.read_bytes()
