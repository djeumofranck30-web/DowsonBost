"""Profile read in the data LinkedIn gives back to each member: a ZIP archive of CSV files, asked for in its settings.

No password, no visit to LinkedIn and no AI: the person downloads their own data and drops it here. The archive
also holds messages, contacts and searches: only the files named in ``_READERS`` are ever opened. Nothing is saved.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Callable
from typing import Any

from job_filters import normalize_text
from services.ats_match import _DIPLOMA_PATTERNS
from services.candidate_profile import clean_background
from services.companies import CompanyError

# The archive with everything may hold pictures and videos; the files read are small.
MAX_ARCHIVE = 60 * 1024 * 1024
MAX_CSV = 2 * 1024 * 1024
_MAX_ENTRIES = 5000
_MAX_LINES = 400

_MONTHS = {
    # First letters, without accents: LinkedIn writes « Jan 2020 », sometimes in the language of the member.
    name: number
    for number, names in enumerate(
        (
            "jan ene gen", "feb fev", "mar mrz", "apr avr abr", "may mai mag", "jun juin giu", "jul juil lug",
            "aug aou ago", "sep set", "oct okt ott out", "nov", "dec dez dic",
        ),
        1,
    )
    for name in names.split()
}  # fmt: skip
_LANGUAGE_LEVELS = (
    ("native", "native"), ("bilingual", "native"), ("full professional", "C1"), ("professional working", "B2"),
    ("limited working", "B1"), ("elementary", "A2"),
    ("maternelle", "native"), ("bilingue", "native"), ("capacite professionnelle complete", "C1"),
    ("competence professionnelle complete", "C1"), ("competence professionnelle limitee", "B1"),
    ("competence professionnelle", "B2"), ("notions", "A2"),
)

Row = dict[str, str]


def _month(value: str) -> str:
    """« Jan 2020 » -> « 2020-01 »."""
    year = re.search(r"\b(?:19|20)\d\d\b", value)
    if not year:
        return ""
    word = re.search(r"[a-z]{3,}", normalize_text(value))
    number = next((_MONTHS[word.group(0)[:size]] for size in (4, 3) if word.group(0)[:size] in _MONTHS), 0) if word else 0
    return f"{year.group(0)}-{number:02d}" if number else year.group(0)


def _period(row: Row, start: str, end: str) -> dict[str, Any]:
    return {"start": _month(row[start]), "end": _month(row[end]), "current": bool(row[start]) and not row[end]}


def _diploma(text: str) -> str:
    plain = normalize_text(text)
    return next((level for level, words in _DIPLOMA_PATTERNS if re.search(words, plain)), "")


def _language_level(text: str) -> str:
    plain = normalize_text(text)
    return next((level for words, level in _LANGUAGE_LEVELS if words in plain), "")


def _profile(rows: list[Row]) -> dict[str, Any]:
    row = rows[0]
    sites = re.findall(r"https?://[^\s,\]]+", row["websites"])
    return {
        "headline": row["headline"], "summary": row["summary"],
        "links": {
            "github": next((site for site in sites if "github.com" in site), ""),
            "portfolio": next((site for site in sites if "github.com" not in site), ""),
        },
    }


# File -> (columns that prove what it is, how it fills in the profile).
_READERS: dict[str, tuple[set[str], Callable[[list[Row]], dict[str, Any]]]] = {
    "profile": ({"headline", "summary"}, _profile),
    "positions": ({"company name", "title", "started on"}, lambda rows: {
        "experiences": [
            {
                "title": row["title"], "company": row["company name"], "city": row["location"].split(",")[0],
                "description": row["description"], **_period(row, "started on", "finished on"),
            }
            for row in rows
        ]
    }),
    "education": ({"school name", "degree name"}, lambda rows: {
        "education": [
            {
                "degree": row["degree name"], "school": row["school name"], "level": _diploma(row["degree name"]),
                "description": "\n".join(filter(None, (row["notes"], row["activities"]))),
                **_period(row, "start date", "end date"),
            }
            for row in rows
        ]
    }),
    "skills": ({"name"}, lambda rows: {"skills": [{"name": row["name"]} for row in rows]}),
    "languages": ({"name", "proficiency"}, lambda rows: {
        "languages": [{"name": row["name"], "level": _language_level(row["proficiency"])} for row in rows]
    }),
    "certifications": ({"name", "authority"}, lambda rows: {
        "certifications": [
            {"name": row["name"], "issuer": row["authority"], "year": _month(row["started on"])[:4]} for row in rows
        ]
    }),
    "projects": ({"title", "description", "url"}, lambda rows: {
        "projects": [{"name": row["title"], "description": row["description"], "url": row["url"]} for row in rows]
    }),
    "volunteering": ({"company name", "role"}, lambda rows: {
        "volunteering": [
            {"role": row["role"], "organisation": row["company name"], "description": row["description"]} for row in rows
        ]
    }),
}  # fmt: skip


class _AnyColumn(dict[str, str]):
    """A column LinkedIn left out, or renamed, is an empty one."""

    def __missing__(self, _key: str) -> str:
        return ""


def _rows(data: bytes) -> tuple[set[str], list[Row]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    lines = csv.reader(io.StringIO(text.replace("\x00", "")))
    try:
        header = [name.strip().lower() for name in next(lines, [])]
        rows: list[Row] = [
            _AnyColumn(zip(header, (cell.strip() for cell in line), strict=False))
            for _, line in zip(range(_MAX_LINES), lines, strict=False) if any(cell.strip() for cell in line)
        ]
    except csv.Error:
        return set(), []
    return set(header), rows


def _kind(name: str, columns: set[str]) -> str:
    """By its name first: « Skills.csv » has one column that others have too."""
    stem = name.replace("\\", "/").rpartition("/")[2].lower().removesuffix(".csv")
    stem = re.sub(r"\W*\(?\d*\)?$", "", stem)  # « Positions (1).csv »
    if stem in _READERS:
        return stem if _READERS[stem][0] <= columns else ""
    # A file the person renamed.
    return next((kind for kind, (proof, _) in _READERS.items() if len(proof) > 1 and proof <= columns), "")


def _open(name: str, data: bytes) -> list[tuple[str, bytes]]:
    if not data.startswith(b"PK"):
        return [(name, data)] if len(data) <= MAX_CSV else []
    found = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for entry in archive.infolist()[:_MAX_ENTRIES]:
                stem = entry.filename.replace("\\", "/").rpartition("/")[2].lower()
                if stem.removesuffix(".csv") not in _READERS or not stem.endswith(".csv"):
                    continue
                with archive.open(entry) as file:
                    content = file.read(MAX_CSV + 1)  # whatever size the archive claims
                if len(content) <= MAX_CSV:
                    found.append((entry.filename, content))
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, EOFError, ValueError) as exc:
        raise CompanyError("linkedin.error.archive") from exc
    return found


def read_linkedin(files: list[tuple[str, bytes]]) -> dict[str, Any]:
    """Profile and last job title found in the archive, or in some of its files."""
    found: dict[str, Any] = {}
    for name, data in files:
        for inner, content in _open(name, data):
            columns, rows = _rows(content)
            kind = _kind(inner, columns)
            if kind and rows:
                found.update(_READERS[kind][1](rows))
    background = clean_background(found)
    if not any(background[part] for part in ("headline", "summary", "experiences", "education", "skills", "languages")):
        raise CompanyError("linkedin.error.empty")
    jobs = background["experiences"]
    last = next((job for job in jobs if job["current"]), jobs[0] if jobs else None)
    return {"background": background, "target_job_title": last["title"][:120] if last else "", "experience_level": ""}
