"""The blanks of a Word document: where they are, and how to write in them without touching anything else.

The document is never built again. Only the bytes of the blanks change in its XML: the wording, the layout, the logo
and the numbering of the owner stay as they were, character for character.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any
from xml.parsers import expat
from xml.sax.saxutils import escape

_WORD = (
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
)
_PARTS = re.compile(r"word/(?:document|header|footer)\d*\.xml")
MAX_XML_BYTES = 6 * 1024 * 1024
MAX_UNPACKED_BYTES = 60 * 1024 * 1024
MAX_BLANKS = 250
MAX_PARAGRAPHS = 5000

# Three dots stay a blank after a space or a colon, never after a word: « repas, transport... ».
_DOTS = r"(?:_{2,}|…{2,}|\.{4,}|(?:\.[ \u00a0]){3,}\.?)[._…]*"
_FEW = r"(?<![^\s:/])(?:…|\.{3}|\u2002{3,})(?![^\s,;:.€%hH)/])"
_PLACEHOLDER = (
    r"\[[^\[\]\n]{2,80}\]|\{\{?[^{}\n]{2,80}\}\}?|«[^\s»][^»\s]{1,60}»|<[^\s<>][^<>\n]{1,60}>|\b[Xx]{3,}\b"
    r"|Cliquez (?:ou appuyez )?ici pour (?:entrer|taper|sélectionner) [^.\n]{2,30}\.?|(?:Click|Tap) or tap here to enter [^.\n]{2,30}\.?"
)
_DATE = r"[._…]+[ \u00a0]*/[ \u00a0]*[._…]+[ \u00a0]*/[ \u00a0]*(?:20)?[._…]+"
_WRITTEN = re.compile(rf"{_DATE}|{_DOTS}(?:[ \u00a0]*{_DOTS})*|{_FEW}|{_PLACEHOLDER}")
# « Nom : » and nothing behind, or only the room for it before the next one.
_LABEL = re.compile(r"(?P<label>[^\n\t:]{2,90}?)[ \u00a0]*:(?P<room>[ \u00a0\u2002\t]*)(?=(?P<rest>[^\n]*))")
_NEXT_LABEL = re.compile(r"[^\n\t:]{2,40}:")


class UnreadableDocument(ValueError):
    """Not a Word document that can be filled in."""


@dataclass
class _Piece:
    at: int  # in the text of the paragraph
    text: str
    start: int  # in the bytes of the part
    end: int
    tag: str  # "" for a tab or a line break, which are kept
    hint: tuple[int, int] | None = None  # says that the text of a form field is only an example


@dataclass
class _Paragraph:
    tag: str
    start: int
    open_end: int
    end: int = 0  # where the closing tag starts
    closed: bool = False  # <w:p/>
    pieces: list[_Piece] = field(default_factory=list)
    text: str = ""
    style: bytes = b""  # letters of an empty paragraph
    cell: tuple[int, int, int] | None = None  # table, line, column
    copy_of: int | None = None  # for old versions of Word: the same text box again


_TAG = re.compile(rb"<(?:[^>\"']|\"[^\"]*\"|'[^']*')*>")


def _read_part(data: bytes) -> list[_Paragraph]:
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise UnreadableDocument
    found: list[_Paragraph] = []
    names: list[str] = []
    opened: list[_Paragraph] = []
    tables: list[list[int]] = []  # number, line, column
    count = 0
    texts: list[str] | None = None
    text_start = style_start = 0
    hints: list[tuple[int, int] | None] = []
    boxes: list[dict[str, Any]] = []
    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True

    def tag_at(place: int) -> bytes:
        match = _TAG.match(data, place)
        if not match:
            raise UnreadableDocument
        return match[0]

    def local(name: str) -> str:
        space, _, short = name.rpartition(" ")
        return f"w:{short}" if space in _WORD else short if short in ("AlternateContent", "Choice", "Fallback") else ""

    def start(full: str, _attributes: dict[str, str]) -> None:
        nonlocal count, texts, text_start, style_start
        name, place = local(full), parser.CurrentByteIndex
        parent = names[-1] if names else ""
        names.append(name)
        if name == "w:p":
            if len(found) >= MAX_PARAGRAPHS:
                raise UnreadableDocument
            tag = tag_at(place)
            one = _Paragraph(re.split(rb"[\s/>]", tag[1:], maxsplit=1)[0].decode(), place, place + len(tag), closed=tag.endswith(b"/>"))
            one.cell = tuple(tables[-1]) if tables and "w:tc" in names else None  # type: ignore[assignment]
            if boxes and boxes[-1]["old"]:
                known = boxes[-1]["first"]
                one.copy_of = known[boxes[-1]["seen"]] if boxes[-1]["seen"] < len(known) else -1
                boxes[-1]["seen"] += 1
            elif boxes:
                boxes[-1]["first"].append(len(found))
            opened.append(one)
            found.append(one)
        elif name == "w:tbl":
            count += 1
            tables.append([count, -1, -1])
        elif name == "w:tr" and tables:
            tables[-1][1:] = [tables[-1][1] + 1, -1]
        elif name == "w:tc" and tables:
            tables[-1][2] += 1
        elif name == "w:sdt":
            hints.append(None)
        elif name == "w:showingPlcHdr" and hints:
            hints[-1] = (place, place + len(tag_at(place)))
        elif name == "AlternateContent":
            boxes.append({"old": False, "first": [], "seen": 0})
        elif name == "Fallback" and boxes:
            boxes[-1]["old"] = True
        elif name == "w:rPr" and parent == "w:pPr":
            style_start = place
        elif name == "w:t" and opened and parent == "w:r":
            texts, text_start = [], place
        elif name in ("w:tab", "w:br", "w:cr", "w:noBreakHyphen") and opened and parent == "w:r":
            one = opened[-1]
            text = {"w:tab": "\t", "w:noBreakHyphen": "-"}.get(name, "\n")
            one.pieces.append(_Piece(len(one.text), text, place, place, ""))
            one.text += text

    def end(full: str) -> None:
        nonlocal texts
        name, place = names.pop(), parser.CurrentByteIndex
        if name == "w:p" and opened:
            opened.pop().end = place
        elif name == "w:tbl" and tables:
            tables.pop()
        elif name == "w:sdt" and hints:
            hints.pop()
        elif name == "AlternateContent" and boxes:
            boxes.pop()
        elif name == "w:rPr" and names and names[-1] == "w:pPr" and opened:
            style = data[style_start : place + len(tag_at(place))]
            # Marks of a tracked change belong to the paragraph alone.
            opened[-1].style = b"" if re.search(rb":(?:ins|del|moveFrom|moveTo|rPrChange)\b", style) else style
        elif name == "w:t" and texts is not None and opened:
            one, text = opened[-1], "".join(texts)
            tag = re.split(rb"[\s/>]", tag_at(text_start)[1:], maxsplit=1)[0].decode()
            one.pieces.append(_Piece(len(one.text), text, text_start, place + len(tag_at(place)), tag, hints[-1] if hints else None))
            one.text += text
            texts = None

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = lambda text: texts.append(text) if texts is not None else None
    try:
        parser.Parse(data, True)
    except expat.ExpatError as exc:
        raise UnreadableDocument from exc
    return found


def _open(data: bytes) -> tuple[zipfile.ZipFile, dict[str, list[_Paragraph]]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        sizes = {one.filename: one.file_size for one in archive.infolist()}
        parts = sorted((name for name in sizes if _PARTS.fullmatch(name)), key=lambda name: ("document" not in name, name))
        if (
            not any("document" in name for name in parts)
            or any(name.endswith("vbaProject.bin") for name in sizes)
            or sum(sizes.values()) > MAX_UNPACKED_BYTES
            or sum(sizes[name] for name in parts) > MAX_XML_BYTES
        ):
            raise UnreadableDocument
        read = {name: archive.read(name) for name in parts}
    except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as exc:
        raise UnreadableDocument from exc
    for name, content in read.items():
        head = re.match(rb"\s*<\?xml[^>]*encoding=[\"']([^\"']+)", content.removeprefix(b"\xef\xbb\xbf"))
        if content[:2] in (b"\xff\xfe", b"\xfe\xff") or (head and head[1].lower() not in (b"utf-8", b"ascii", b"us-ascii")):
            raise UnreadableDocument  # places are counted in bytes of UTF-8
    return archive, {name: _read_part(content) for name, content in read.items()}


# --- Finding them ---------------------------------------------------------


def _tidy(text: str) -> str:
    return " ".join(text.split())


def _in_paragraph(text: str) -> list[tuple[int, int]]:
    """Blanks of one paragraph: dots, words between brackets, then « Nom : » with nothing behind."""
    found = [match.span() for match in _WRITTEN.finditer(text)]
    taken = list(found)
    at = 0
    while match := _LABEL.search(text, at):
        at = match.end("room")
        room, rest = match["room"], match["rest"].strip()
        if any(start < match.end("room") and end > match.start("label") for start, end in taken):
            continue
        if rest and not (("\t" in room or len(room) > 3) and _NEXT_LABEL.match(rest)):
            continue
        if not re.search(r"[^\W\d_]", match["label"]):
            continue
        place = match.start("room") + (1 if room[:1] in (" ", "\u00a0") else 0)
        found.append((place, place))
    # « Fait à » and a line drawn with a tab up to the margin.
    if (match := re.search(r"\w[ \u00a0]*(?=\t[\s]*$)", text)) and not any(end >= match.end() for _, end in found):
        found.append((match.end(), match.end()))
    return sorted(found)


def find_blanks(data: bytes) -> list[dict[str, Any]]:
    """In the order of the document. ``places``: part, paragraph, start and end of what gives way to the answer."""
    archive, parts = _open(data)
    archive.close()
    blanks: list[dict[str, Any]] = []
    for name, paragraphs in parts.items():
        blanks += _in_part(name, paragraphs)
        if len(blanks) > MAX_BLANKS:
            raise UnreadableDocument
    return blanks


def _in_part(name: str, paragraphs: list[_Paragraph]) -> list[dict[str, Any]]:
    cells: dict[tuple[int, int, int], str] = {}
    for one in paragraphs:
        if one.cell:
            cells[one.cell] = _tidy(f"{cells.get(one.cell, '')} {one.text}")
    blanks: list[dict[str, Any]] = []
    section = above = ""
    last: tuple[int, dict[str, Any]] | None = None  # paragraph that ends with a blank
    done: set[tuple[int, int, int]] = set()

    def add(number: int, start: int, end: int, before: str, after: str = "") -> dict[str, Any]:
        blank = {"places": [[name, number, start, end]], "before": before.lstrip(" ,;.)")[-160:], "after": after[:80], "section": section[:120]}
        blanks.append(blank)
        return blank

    for number, one in enumerate(paragraphs):
        if one.copy_of is not None:
            continue
        text, spans = one.text, _in_paragraph(one.text)
        left = cells.get((one.cell[0], one.cell[1], one.cell[2] - 1), "") if one.cell else ""
        if one.cell and not cells[one.cell]:
            # An empty box: its name is on its left, or above it.
            if one.cell not in done:
                done.add(one.cell)
                up = cells.get((one.cell[0], one.cell[1] - 1, one.cell[2]), "")
                if label := left or up:
                    if len(label) <= 160 and not _in_paragraph(label)[1:]:
                        add(number, 0, 0, label.rstrip(" :") + " :")
            continue
        if not text.strip():
            continue
        whole = len(spans) == 1 and not (text[: spans[0][0]] + text[spans[0][1] :]).strip()
        if whole and spans[0][0] < spans[0][1] and last and last[0] >= number - 1 and re.fullmatch(r"[\s._…]+", text):
            last[1]["places"].append([name, number, *spans[0]])  # one more line for the same answer
            last = (number, last[1])
            continue
        next_text = paragraphs[number + 1].text if number + 1 < len(paragraphs) else ""
        beside = one.cell and cells.get((one.cell[0], one.cell[1], one.cell[2] + 1)) == ""
        last, at = None, 0
        for index, (start, end) in enumerate(spans):
            stop = spans[index + 1][0] if index + 1 < len(spans) else len(text)
            before = _tidy(text[at:start])
            if start == end == len(text.rstrip()) or (start == end and not text[start:].strip()):
                # The room is elsewhere: in the box beside, or on the lines of dots below.
                if beside or (re.fullmatch(r"[\s._…]+", next_text) and _in_paragraph(next_text)):
                    continue
            if not re.search(r"\w", before):
                before = _tidy(f"{above if not at else ''} {left if one.cell and not at else ''} {before}")
            blank = add(number, start, end, before, _tidy(text[end:stop]))
            blank["written"] = _tidy(text[start:end]) if re.search(r"[^\W\d_]", text[start:end]) else ""
            at = end
            if not text[end:].strip():
                last = (number, blank)
        above = _tidy(text) if not spans or _tidy(text).endswith(":") else ""
        is_label = bool(one.cell and (beside or _in_paragraph(cells.get((one.cell[0], one.cell[1], one.cell[2] + 1), ""))))
        alone = not one.cell or not cells.get((one.cell[0], one.cell[1], 1 - min(one.cell[2], 1)))
        if not spans and alone and not is_label and len(_tidy(text)) <= 110 and not text.rstrip().endswith((".", ";", ",")):
            section = _tidy(text)
    return blanks


# --- Writing in them ------------------------------------------------------

_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _run(tag: str, value: str) -> bytes:
    prefix = tag.rpartition(":")[0]
    line = f"<{prefix}:br/>" if prefix else "<br/>"
    return line.join(f'<{tag} xml:space="preserve">{escape(part)}</{tag}>' for part in value.split("\n")).encode()


def _spaced(text: str, start: int, end: int, value: str) -> str:
    if value and start and (text[start - 1].isalnum() or text[start - 1] in ":)°"):
        value = f" {value}"
    if value and end < len(text) and (text[end].isalnum() or text[end] == "("):
        value = f"{value} "
    return value


def _write(one: _Paragraph, changes: list[tuple[int, int, str]]) -> list[tuple[int, int, bytes]]:
    """Changes in the bytes: only the pieces of text that hold a blank."""
    changes = sorted((start, end, _spaced(one.text, start, end, value)) for start, end, value in changes)
    pieces = [piece for piece in one.pieces if piece.tag]
    if not pieces:
        prefix = one.tag.rpartition(":")[0]
        name = f"{prefix}:" if prefix else ""
        value = "".join(value for _, _, value in changes)
        run = f"<{name}r>".encode() + one.style.replace(b"<w:rPr/>", b"") + _run(f"{name}t", value) + f"</{name}r>".encode()
        return [(one.start, one.open_end, b"@open" + run)] if one.closed else [(one.end, one.end, run)]
    writer = []  # piece that takes each answer
    for start, _, _ in changes:
        holding = [i for i, piece in enumerate(pieces) if piece.at <= start < piece.at + len(piece.text)]
        ahead = [i for i, piece in enumerate(pieces) if piece.at + len(piece.text) <= start]
        writer.append(holding[0] if holding else ahead[-1] if ahead else 0)
    written = []
    for index, piece in enumerate(pieces):
        text, at = "", piece.at
        stop = piece.at + len(piece.text)
        touched = False
        for (start, end, value), taker in zip(changes, writer):
            low, high = max(piece.at, min(start, stop)), max(piece.at, min(end, stop))
            if low < high or taker == index:
                touched = True
                text += one.text[at:low] + (value if taker == index else "")
                at = max(at, high)
        if touched:
            written.append((piece.start, piece.end, _run(piece.tag, text + one.text[at:stop])))
            if piece.hint:
                written.append((*piece.hint, b""))
    return written


def fill_blanks(data: bytes, answers: list[tuple[list[list[Any]], str]]) -> bytes:
    """``answers``: the places of a blank, as ``find_blanks`` gives them, and its text."""
    archive, parts = _open(data)
    wanted: dict[tuple[str, int], list[tuple[int, int, str]]] = {}
    for places, value in answers:
        value = _NOT_XML.sub("", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
        if not value:
            continue
        for index, (name, number, start, end) in enumerate(places):
            wanted.setdefault((name, int(number)), []).append((int(start), int(end), value if index == 0 else ""))
    result = io.BytesIO()
    with archive, zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as filled:
        for item in archive.infolist():
            content = archive.read(item)
            if item.filename in parts:
                content = _fill_part(content, parts[item.filename], {n: c for (name, n), c in wanted.items() if name == item.filename})
            filled.writestr(item, content)
    return result.getvalue()


def _fill_part(content: bytes, paragraphs: list[_Paragraph], wanted: dict[int, list[tuple[int, int, str]]]) -> bytes:
    edits: set[tuple[int, int, bytes]] = set()
    for number, one in enumerate(paragraphs):
        source = number if one.copy_of is None else one.copy_of
        changes = wanted.get(source)
        if not changes or one.text != paragraphs[source].text:
            continue
        for start, end, new in _write(one, changes):
            if new.startswith(b"@open"):  # <w:p .../> becomes <w:p ...>…</w:p>
                tag = re.sub(rb"\s*/>$", b">", content[start:end])
                new = tag + new[5:] + f"</{one.tag}>".encode()
            edits.add((start, end, new))
    for start, end, new in sorted(edits, reverse=True):
        content = content[:start] + new + content[end:]
    return content


def text_of(data: bytes) -> list[str]:
    """Paragraphs of the document, its headers and its footers."""
    archive, parts = _open(data)
    archive.close()
    return [one.text for paragraphs in parts.values() for one in paragraphs if one.copy_of is None]
