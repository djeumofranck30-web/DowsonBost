"""Years of work, counted from the dates written in a CV ("2012 - 2024", "janv. 2019 à aujourd'hui")."""

from __future__ import annotations

import re
from datetime import date

from job_filters import normalize_text

_MONTHS = {
    "jan": 1, "ene": 1, "gen": 1, "fev": 2, "feb": 2, "mar": 3, "mrz": 3, "avr": 4, "apr": 4,
    "abr": 4, "mai": 5, "may": 5, "mag": 5, "juin": 6, "jun": 6, "giu": 6, "juil": 7, "jul": 7, "lug": 7,
    "aou": 8, "aug": 8, "ago": 8, "sep": 9, "set": 9, "oct": 10, "okt": 10, "ott": 10, "out": 10,
    "nov": 11, "dec": 12, "dez": 12, "dic": 12,
}
_MONTH = r"(?:(?P<{0}m>\d{{1,2}})[/.\-]|(?P<{0}w>[a-z]{{3,9}})\.? )?"
_YEAR = r"(?P<{0}y>(?:19|20)\d\d)"
_NOW = r"(?P<now>aujourd.?hui|ce jour|present|actuel\w*|en cours|maintenant|now|current|today|heute|oggi|actualidad|atual)"
_RANGE = re.compile(
    rf"(?<![\d/]){_MONTH.format('a')}{_YEAR.format('a')} ?(?:-|–|—|a|au|to|bis|al|until|jusqu.a)? ?"
    rf"(?:(?:\d{{1,2}} (?=[a-z]))?{_MONTH.format('b')}{_YEAR.format('b')}|(?:l.)?{_NOW})(?!\d)"
)
_SINCE = re.compile(rf"\b(?:depuis|since|seit|desde|dal)\b(?: le| el)? ?{_MONTH.format('a')}{_YEAR.format('a')}(?!\d)")
_WORK = re.compile(
    r"^\W*(?:(?:mes|my) )?(?:(?:parcours|experiences?|professional|work|relevant) ?(?:professionnel(?:le)?s?|experience)?"
    r"|experiencia.*|esperienz[ae].*|berufserfahrung|employment.*|emplois?|career.*)\W*$"
)
_OTHER = re.compile(
    r"^\W*(?:formations?|etudes|diplomes?|education|educacion|formazione|formacao|ausbildung|bildung|studium"
    r"|competences|skills|langues|languages|loisirs|centres? d.interets?|interests|certifications?|projets?|projects"
    r"|benevolat|volunteering)\b[^\d]*$"
)
_NOT_A_JOB = re.compile(r"\bstages?\b|\bstagiaire\b|\bintern(?:ship)?\b|\bpraktikum\b|\btirocinio\b")


def _month(number: str | None, word: str | None, default: int) -> int:
    if number and 1 <= int(number) <= 12:
        return int(number)
    if word:
        return _MONTHS.get(word[:4]) or _MONTHS.get(word[:3]) or default
    return default


def _periods(line: str, today: date) -> list[tuple[int, int]]:
    """First and last month (counted from year 0) of each period of a normalized line."""
    now = today.year * 12 + today.month
    found = []
    for match in _RANGE.finditer(line):
        start = int(match["ay"]) * 12 + _month(match["am"], match["aw"], 1)
        if match["now"]:
            end = now
        else:
            end = int(match["by"]) * 12 + _month(match["bm"], match["bw"], 0 if not match["am"] and not match["aw"] else 12)
        found.append((start, end))
    if not found:
        found = [
            (int(match["ay"]) * 12 + _month(match["am"], match["aw"], 1), now) for match in _SINCE.finditer(line)
        ]
    return [(start, min(end, now)) for start, end in found if start <= min(end, now)]


def _work_lines(cv_text: str) -> list[str]:
    """Lines of the work section only: school years are not experience."""
    lines, inside = [], False
    for raw in cv_text.splitlines():
        line = normalize_text(raw)
        if _WORK.match(line):
            inside = True
        elif _OTHER.match(line) and len(line) < 60:
            inside = False
        elif inside:
            lines.append(line)
    return lines


def years_worked(experiences_text: str, cv_text: str = "", today: date | None = None) -> int | None:
    """Full years, periods at the same time counted once. None when no date can be read."""
    today = today or date.today()
    lines = [normalize_text(line) for line in experiences_text.splitlines()] + _work_lines(cv_text)
    periods = sorted(period for line in lines if not _NOT_A_JOB.search(line) for period in _periods(line, today))
    if not periods:
        return None
    months, reached = 0, 0
    for start, end in periods:
        months += max(0, end - max(start, reached + 1) + 1)
        reached = max(reached, end)
    return min(50, months // 12)
