"""Turn LaTeX sources into PDF files: escape what people typed, then run LaTeX.

pdflatex and its light fonts serve the languages of western and central Europe. A text with
any other letter goes through xelatex and the Noto fonts, which know every alphabet below
and write Arabic and Hebrew from right to left.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from observability import get_logger

logger = get_logger(__name__)

# The free host has 0.1 CPU: half a second here takes many seconds there.
LATEX_TIMEOUT_SECONDS = 90
# The free host has 512 MB for everything: pdflatex holds about 60 MB, xelatex up to 190.
_SLOTS = {"pdflatex": threading.Semaphore(2), "xelatex": threading.Semaphore(1)}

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

_FONTS = "/usr/share/fonts"
_NOTO = f"{_FONTS}/truetype/noto"
# Name of the font, files without "-Regular.ttf", script given to the shaper, letters.
_SCRIPTS: tuple[tuple[str, str, str, str], ...] = (
    ("arabic", "NotoSansArabic", "arab", "\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff"),
    ("hebrew", "NotoSansHebrew", "hebr", "\u0590-\u05ff\ufb1d-\ufb4f"),
    ("devanagari", "NotoSansDevanagari", "dev2", "\u0900-\u097f"),
    ("bengali", "NotoSansBengali", "bng2", "\u0980-\u09ff"),
    ("tamil", "NotoSansTamil", "tml2", "\u0b80-\u0bff"),
    ("thai", "NotoSansThai", "thai", "\u0e00-\u0e7f"),
    ("georgian", "NotoSansGeorgian", "geor", "\u10a0-\u10ff"),
    ("armenian", "NotoSansArmenian", "armn", "\u0530-\u058f"),
    ("ethiopic", "NotoSansEthiopic", "ethi", "\u1200-\u137f"),
    ("cjk", "", "", "\u1100-\u11ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef"),
)
_RIGHT_TO_LEFT = frozenset({"arabic", "hebrew"})
_SCRIPT_RE = re.compile("|".join(f"(?P<{name}>[{letters}])" for name, _file, _tag, letters in _SCRIPTS))
# Latin, Greek and Cyrillic: the main font of the document.
_MAIN_FONT_RE = re.compile("[\u00c0-\u052f\u1c80-\u1c8f\u1d00-\u1fff\u2de0-\u2dff\ua640-\ua69f]")


def _font_shapes(family: str, path: str, options: str, *, italic: bool = False, index: str = "") -> str:
    # Noto spaces are narrow: software reading the PDF of a CV may join the words.
    space = r"{\fontdimen2\font=1.3\fontdimen2\font}"

    def shape(series: str, style: str, face: str) -> str:
        file = f"{path}-{face}.{'ttc' if index else 'ttf'}{index}"
        return rf'\DeclareFontShape{{TU}}{{{family}}}{{{series}}}{{{style}}}{{<-> "[{file}]{options}"}}{space}'

    slanted = ("Italic", "BoldItalic") if italic else ("Regular", "Bold")
    return "\n".join(
        (
            rf"\DeclareFontFamily{{TU}}{{{family}}}{{}}",
            shape("m", "n", "Regular"),
            shape("bx", "n", "Bold"),
            shape("m", "it", slanted[0]),
            shape("bx", "it", slanted[1]),
        )
    )


def _world_preamble(source: str, *, right_to_left: bool) -> str:
    """Preamble for xelatex, with the fonts the source uses."""
    used = {match.lastgroup for match in _SCRIPT_RE.finditer(source)}
    fonts = [
        _font_shapes("notosans", f"{_NOTO}/NotoSans", "", italic=True),
        _font_shapes("notoserif", f"{_NOTO}/NotoSerif", "", italic=True),
        *(
            _font_shapes(name, f"{_NOTO}/{file}", f":script={tag}")
            for name, file, tag, _letters in _SCRIPTS
            if file and name in used
        ),
    ]
    if "cjk" in used:
        # Faces of the collection: Japanese, Korean, simplified Chinese.
        face = 1 if re.search("[\uac00-\ud7af]", source) else 0 if re.search("[\u3040-\u30ff]", source) else 2
        fonts.append(_font_shapes("cjk", f"{_FONTS}/opentype/noto/NotoSansCJK", "", index=f":{face}"))
    # These two are written without spaces: XeTeX finds where a line may end.
    breaks = {"cjk": "zh", "thai": "th"}
    fonts += [
        rf"\newcommand\script{name}{{\fontfamily{{{name}}}\selectfont"
        + (
            rf'\XeTeXlinebreaklocale "{breaks[name]}"\XeTeXlinebreakskip=0pt plus 0.5pt\relax' if name in breaks else ""
        )
        + "}"
        for name, *_ in _SCRIPTS
    ]
    return "\n".join(
        (
            r"\documentclass[10pt]{article}",
            r"\usepackage{color,graphicx}",
            r"\usepackage[a4paper,margin=0pt]{geometry}",
            *fonts,
            r"\renewcommand\sfdefault{notosans}\renewcommand\rmdefault{notoserif}",
            r"\pagestyle{empty}\frenchspacing",
            r"\TeXXeTstate=1",
            # Text copied out of the PDF is the text typed, not the shapes of its letters.
            # PDF readers would turn Arabic and Hebrew words around.
            "" if used & _RIGHT_TO_LEFT else r"\XeTeXgenerateactualtext=1",
            r"\newcommand\righttoleft[1]{\beginR #1\endR}",
            r"\newcommand\lefttoright[1]{\beginL #1\endL}",
            _DIRECTION[right_to_left],
            "",
        )
    )


# What the page templates call, for each reading direction.
_DIRECTION = {
    False: r"""
\newcommand\startside{\raggedright}\newcommand\farside{\raggedleft}
\newcommand\hangbullet[1]{\hangindent=#1\hangafter=1 }
\newcommand\startbox[1]{\hbox{#1}}
\newcommand\keeporder[1]{#1}
\newcommand\oneline[1]{#1}
\newcommand\wholeparagraph[1]{#1}
""",
    # TeX adds the glue ending the last line on the right: \wholeparagraph moves it inside.
    # It also prints everything inside a line backwards, colour changes included: \keeporder.
    True: r"""
\newcommand\startside{\raggedleft}\newcommand\farside{\raggedright\parfillskip=0pt }
\newcommand\hangbullet[1]{\hangindent=-#1\hangafter=1 }
\newcommand\startbox[1]{\hbox to\hsize{\hss #1}}
\newcommand\keeporder[1]{\beginL{#1}\endL}
\newcommand\oneline[1]{\beginR #1\endR}
\newcommand\wholeparagraph[1]{\ifnum\gluestretchorder\parfillskip>0
  \parfillskip=0pt \beginR #1\hfil\endR \else \beginR #1\endR \fi}
""",
}

_right_to_left: ContextVar[bool] = ContextVar("latex_right_to_left", default=False)


@contextmanager
def reading_direction(text: str) -> Iterator[None]:
    """Direction of the document made inside: right to left when ``text`` is mostly so.

    Skills and company names stay in Latin letters: a third is enough.
    """
    letters = sum(char.isalpha() for char in text)
    rtl = sum(match.lastgroup in _RIGHT_TO_LEFT for match in _SCRIPT_RE.finditer(text))
    token = _right_to_left.set(rtl * 3 > letters)
    try:
        yield
    finally:
        _right_to_left.reset(token)


def _needs_world_fonts(source: str) -> bool:
    return bool(_SCRIPT_RE.search(source)) or any(char not in _T1_CHARS for char in _MAIN_FONT_RE.findall(source))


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
_LONG_WORD_RE = re.compile("[!-\u009f\u00a1-\u024f]{41,}")
_JOINERS = "\u200c\u200d"
_MIRROR = str.maketrans("()[]{}<>«»‹›", ")(][}{><»«›‹")
# Marks around a word that follow the direction of the sentence, not of the word.
_NEUTRAL = " ,.;:!?()[]{}«»\"'“”‘’-–—/•·|&"
_NEUTRAL_AFTER = "".join(char for char in _NEUTRAL if char not in ")]}»")


def _escape_char(char: str) -> str:
    if escaped := _ESCAPES.get(char):
        return escaped
    if (char.isascii() and char.isprintable()) or char in _T1_CHARS or _MAIN_FONT_RE.match(char):
        return char
    base = "".join(c for c in unicodedata.normalize("NFKD", char) if not unicodedata.combining(c))
    if base and base != char:
        return "".join(map(_escape_char, base))
    # A letter no font has leaves a mark; an emoji or an icon only leaves.
    return "?" if unicodedata.category(char)[0] == "L" else ""


def _escape_words(text: str) -> str:
    """One stretch in the main font. A long address or key may be cut every 20 characters."""
    parts, start = [], 0
    for found in _LONG_WORD_RE.finditer(text):
        word = found.group()
        parts.append("".join(map(_escape_char, text[start : found.start()])))
        parts.append(
            r"\allowbreak{}".join("".join(map(_escape_char, word[i : i + 20])) for i in range(0, len(word), 20))
        )
        start = found.end()
    return "".join(parts) + "".join(map(_escape_char, text[start:]))


def _script_runs(text: str) -> list[tuple[str, str]]:
    """The text cut by font: (script, stretch), with an empty script for the main font."""
    runs: list[list[str]] = []
    for char in text:
        match = _SCRIPT_RE.match(char)
        script = str(match.lastgroup) if match else ""
        if char in _JOINERS:
            if not runs or not runs[-1][0]:
                continue
            script = runs[-1][0]
        if runs and runs[-1][0] == script:
            runs[-1][1] += char
        elif script and len(runs) > 1 and runs[-1] == ["", " "] and runs[-2][0] == script:
            # Words of the same script: one stretch, spaces included.
            runs.pop()
            runs[-1][1] += f" {char}"
        else:
            runs.append([script, char])
    return [(script, part) for script, part in runs]


def _lone_bracket(text: str) -> int:
    """Position of the first bracket without its partner, or the length of the text."""
    opened: list[int] = []
    for index, char in enumerate(text):
        if char in "([{«":
            opened.append(index)
        elif char in ")]}»":
            if not opened:
                return index
            opened.pop()
    return opened[0] if opened else len(text)


def _latin_and_marks(text: str) -> tuple[str, str, str]:
    """Words, the marks after them, and the rest.

    A bracket without its partner ends the words: "SQL (12" → "SQL", " (", "12".
    """
    end = _lone_bracket(text)
    words = text[:end].rstrip(_NEUTRAL_AFTER)
    rest = text[end:].lstrip(_NEUTRAL)
    return words, text[len(words) : len(text) - len(rest)], rest


def _print_backwards(marks: str) -> str:
    """Punctuation of a right-to-left sentence: each mark turned, and placed on its own."""
    return " ".join(
        r"\kern0pt ".join(map(_escape_char, word)) for word in marks.translate(_MIRROR).split(" ")
    )


def _escape_directed(text: str) -> str:
    """Text with several alphabets: each stretch gets its font and its reading direction."""
    page_rtl = _right_to_left.get()
    # (right to left? None for punctuation, script, stretch)
    pieces: list[tuple[bool | None, str, str]] = []
    for script, part in _script_runs(text):
        if script:
            pieces.append((script in _RIGHT_TO_LEFT, script, part))
            continue
        while part:
            start = len(part) - len(part.lstrip(_NEUTRAL))
            words, after, rest = _latin_and_marks(part[start:])
            pieces += [(kind, "", text) for kind, text in ((None, part[:start]), (False, words), (None, after)) if text]
            part = rest

    def _print(items: list[tuple[bool | None, str, str]], rtl: bool) -> str:
        return "".join(
            rf"{{\script{script} {part}}}"
            if script
            else _print_backwards(part)
            if rtl and direction is None
            else _escape_words(part)
            for direction, script, part in items
        )

    out, index = [], 0
    while index < len(pieces):
        direction = pieces[index][0]
        end = index + 1
        if direction is not None and direction != page_rtl:
            # The punctuation between two stretches of this direction goes with them,
            # except a bracket closed further on in the sentence.
            stretch = pieces[index][2]
            for after in range(index + 1, len(pieces)):
                if pieces[after][0] == page_rtl:
                    break
                stretch += pieces[after][2]
                if pieces[after][0] == direction and _lone_bracket(stretch) == len(stretch):
                    end = after + 1
            command = r"\righttoleft" if direction else r"\lefttoright"
            out.append(f"{command}{{{_print(pieces[index:end], direction)}}}")
        else:
            out.append(_print(pieces[index:end], page_rtl))
        index = end
    return "".join(out)


def tex_escape(value: Any) -> str:
    """Text as LaTeX prints it. Nothing a candidate or an AI wrote can become a command."""
    text = unicodedata.normalize("NFC", str(value if value is not None else ""))
    text = "".join(_REPLACEMENTS.get(char, char) for char in " ".join(text.split()))
    text = _STUCK_SPACE_RE.sub("\u00a0", text)
    if _right_to_left.get() or _SCRIPT_RE.search(text):
        return _escape_directed(text)
    return _escape_words(text)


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
    rtl = _right_to_left.get()
    preamble = (
        _world_preamble(tries, right_to_left=rtl)
        if rtl or _needs_world_fonts(tries)
        else _PREAMBLE + _DIRECTION[False]
    )
    return (
        f"{preamble}\\newif\\iffits \\newbox\\sheet\n"
        "\\begin{document}\n\\parindent=0pt \\topskip=0pt \\offinterlineskip\n"
        f"{tries}\n"
        "\\vbox to 297mm{\\iffits\\box\\sheet\\else"
        f"\\hbox to 210mm{{\\hss\\resizebox{{!}}{{{height_mm}mm}}{{\\box\\sheet}}\\hss}}\\fi\\vss}}\n"
        "\\end{document}\n"
    )


def flowing_document(body: str, *, footer: str = "") -> str:
    """Source of a document of several pages, written as ordinary paragraphs."""
    preamble = _world_preamble(body, right_to_left=False) if _needs_world_fonts(body) else _PREAMBLE + _DIRECTION[False]
    return (
        f"{preamble}\\makeatletter\\def\\ps@flow{{\\def\\@oddfoot{{\\footnotesize {footer}\\hfil\\thepage}}}}\\makeatother\n"
        "\\begin{document}\n\\newgeometry{margin=20mm,bottom=22mm}\\pagestyle{flow}\n"
        "\\parindent=0pt \\parskip=5pt plus 1pt \\sloppy\n"
        f"{body}\n\\end{{document}}\n"
    )


def compile_latex(source: str) -> bytes:
    """PDF of a LaTeX source, compiled alone in a temporary folder."""
    name, packages = (
        ("xelatex", "texlive-xetex, fonts-noto-core and fonts-noto-cjk")
        if r"\TeXXeTstate" in source
        else ("pdflatex", "texlive-latex-base and lmodern")
    )
    engine = shutil.which(name)
    if not engine:
        raise LatexError(f"{name} is not installed (packages {packages})")
    with _SLOTS[name], tempfile.TemporaryDirectory(prefix="latex-") as folder:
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
            raise LatexError(f"{name} took too long") from exc
        pdf = Path(folder, "document.pdf")
        if run.returncode or not pdf.exists():
            log = run.stdout.decode("utf-8", errors="replace")
            # Only the error line: the rest of the log quotes the candidate's document.
            error = next((line for line in log.splitlines() if line.startswith("!")), "no PDF")
            logger.error("%s failed: %s", name, error)
            raise LatexError(f"{name}: {error}")
        return pdf.read_bytes()
