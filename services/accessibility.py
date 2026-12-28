"""Offers that say they welcome disabled people. Every job is open to them by law: these ones say so, or say how.

A company of DowsonBost ticks what it arranges. For the offers from elsewhere, the text is read. What a candidate
looks for here is health data: nothing keeps it.
"""

from __future__ import annotations

import re
from typing import Any

from job_filters import normalize_text

# What a company may tick on its offer, in the order of the form.
ACCOMMODATIONS = ("premises", "workstation", "hours", "remote", "interview", "communication", "contact")

_DISABLED = r"(?:handicap|rqth|\bboeth\b)"
_OPEN = (
    r"(?:ouvert|accessible|bienvenu|accueill|inclus|encourag|etudi\w+|egalite|a competences? egales?|sensib|engag"
    r"|amenage|favoris|candidature)"
)
_SAYS_SO = re.compile(
    "|".join(
        (
            # A care worker helps disabled people: the word alone says nothing of the job.
            rf"{_OPEN}[^.;!?]{{0,110}}{_DISABLED}",
            rf"{_DISABLED}[^.;!?]{{0,60}}{_OPEN}",
            r"\brqth\b|travailleurs?(?: en situation de| reconnus?)? handicap",
            r"(?:mission|politique|referente?|correspondante?) handicap|handi-?(?:accueill|bienveill|friendly)",
            r"entreprise adaptee|\besat\b",
            r"(?:encourag|welcom|open to|accommodat|applications? from)[^.;!?]{0,110}disabilit",
            r"disabilit[^.;!?]{0,60}(?:encouraged|welcome|accommodat)",
            r"schwerbehindert|menschen mit behinderung[^.;!?]{0,60}(?:willkommen|bevorzugt|bewerb)",
            r"(?:certificado|personas) (?:de|con) discapacidad|categorie protette|legge 68",
            r"pessoas com deficiencia|arbeidsbeperking",
        )
    )
)
_CLOSED = re.compile(r"(?:non|pas|peu|not|nicht|no) (?:\w+ ){0,2}$")
_ABOUT_CARE = re.compile(
    r"(?:vous accueill|accompagn|aupres|aide|soutien|prise en charge|foyer|service|etablissement|enfants|adultes|residents?)"
    r"[^.;!?]{0,60}(?:en situation de handicap|handicape)"
)


def says_accessible(*texts: str) -> bool:
    text = normalize_text(" ".join(texts))
    if not any(word in text for word in ("handi", "rqth", "disab", "behinder", "discapac", "protette", "legge 68", "deficien", "beperking", "adaptee", "esat")):
        return False
    return any(
        not _CLOSED.search(text[max(0, found.start() - 30) : found.start()])
        and not _ABOUT_CARE.search(text[max(0, found.start() - 6) : found.end()])
        for found in _SAYS_SO.finditer(text)
    )


def clean_accommodations(chosen: Any) -> list[str]:
    return [name for name in ACCOMMODATIONS if name in (chosen or [])]
