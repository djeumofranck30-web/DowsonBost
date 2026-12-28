"""The CV as the AI reads it to score an offer: without what says who the person is.

The score must come from the skills, the jobs and the diplomas. Name, contact details, age, sex, nationality,
family and photo mentions are left out before the text is sent, so that they cannot weigh in it. The documents
written for the candidate still use the whole CV.
"""

from __future__ import annotations

import re
from typing import Any

from job_filters import normalize_text

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<![\w/])(?:\+|00|0)\d(?:[ .()-]?\d){7,13}(?!\w)")
_SOCIAL = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin|facebook|instagram|twitter|x|tiktok)\.com/\S+", re.I)
# « 12 rue des Lilas », « 4 bis avenue Foch, 69002 Lyon »
_STREET = re.compile(
    r"\b\d{1,4}(?: ?(?:bis|ter|[a-d]))?,? (?:rue|avenue|av\.|boulevard|bd|impasse|allée|allee|chemin|place|quai|route|cours"
    r"|square|street|road|lane|calle|via|rua|straße|strasse)\b[^\n|•·;]{0,60}",
    re.I,
)
_AGE = re.compile(r"\b(?:[1-7]\d) (?:ans|years old|años|anni|anos|jahre alt)\b(?! ?(?:d.|de |of |di )?\s?(?:exp|berufs))", re.I)
_TITLE = re.compile(r"(?<!\w)(?:M\.|Mr\.?|Mrs\.?|Ms\.?|Mme\.?|Mlle\.?|Monsieur|Madame|Mademoiselle|Herr|Frau|Sr\.|Sra\.)(?= [A-ZÀ-Ý])")

# A line that starts so says nothing about the job. Compared without accents, in small letters.
_ABOUT_THE_PERSON = re.compile(
    r"(?:"
    r"ne(?:\(?e\)?)? (?:le|en) \d|born (?:on|in) |date de naissance|lieu de naissance|date of birth|fecha de nacimiento"
    r"|geburtsdatum|geboren |data di nascita|data de nascimento|age ?:"
    r"|nationalite|nationality|nacionalidad|nationalitat|staatsangehorigkeit|nazionalita|nacionalidade"
    r"|situation familiale|situation de famille|etat civil|marital status|estado civil|familienstand|stato civile"
    r"|(?:celibataire|mariee?|pacsee?|divorcee?|veuf|veuve|married|single)(?: ?[,;/|(-]| avec| sans| \d| with|$)|sans enfant"
    r"|(?:sexe|sex|gender|genre|religion|adresse|address) ?:"
    r"|situation de handicap|rqth|travailleur handicape"
    r"|conge (?:de )?(?:maternite|paternite|parental)|(?:maternity|paternity|parental) leave"
    r")"
)


def _name_words(cv_text: str, full_name: str) -> list[str]:
    """Of the profile, and of the address of the CV: « jeanne.martin@… »."""
    words = re.split(r"[\s-]+", full_name)
    for address in _EMAIL.findall(cv_text)[:3]:
        parts = [part for part in re.split(r"[._+-]|\d+", address.split("@")[0]) if part]
        # One part alone may be a trade: « contact@ », « developpeur@ ».
        words += parts if len(parts) > 1 else []
    return list({word.lower(): word for word in words if len(word) > 2}.values())


def without_identity(cv_text: str, profile: dict[str, Any] | None = None) -> str:
    text = str(cv_text or "")
    names = _name_words(text, str((profile or {}).get("full_name") or ""))
    kept = [line for line in text.splitlines() if not _ABOUT_THE_PERSON.match(normalize_text(line).lstrip(" -•*·|"))]
    text = "\n".join(kept)
    for pattern in (_EMAIL, _SOCIAL, _PHONE, _STREET, _AGE, _TITLE):
        text = pattern.sub("", text)
    if names:
        text = re.sub(rf"(?<!\w)(?:{'|'.join(map(re.escape, names))})(?!\w)", "", text, flags=re.I)
    # What only separated two of them goes too: an empty line would still tell that something was there.
    lines = (re.sub(r"[ \t]{2,}", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if re.search(r"\w", line))
