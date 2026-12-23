"""Match between a company offer and a candidate, without AI: free, instant and explainable.

The same function serves both sides: the offers a candidate sees and the candidates a
company finds. Weights are those of the CV analysis (``services.matching``).
"""

from __future__ import annotations

import re
from typing import Any

from job_filters import normalize_contract_type, normalize_experience_level, normalize_text, normalize_work_mode
from services.matching import normalize_score
from world_geo import normalize_country_name, profile_countries

DIPLOMA_LEVELS = ("none", "cap", "bac", "bac2", "bac3", "bac5", "bac8")

# Highest first. Applied to normalized text (lowercase, no accents).
_DIPLOMA_PATTERNS = (
    ("bac8", r"\bdoctorat\b|\bphd\b|\bph\.d|\bbac ?\+ ?8"),
    ("bac5", r"(?<!scrum )\bmaster\b|\bmaster'?s degree\b|\bmba\b|\bmsc\b|\bbac ?\+ ?[56]|(?:diplome|ecole) d.ingenieur"),
    ("bac3", r"\blicence\b|\bbachelor\b|\bbac ?\+ ?[34]"),
    ("bac2", r"\bbts\b|\bdut\b|\bdeug\b|\bdeust\b|\bbac ?\+ ?2"),
    ("bac", r"\bbaccalaureat\b|\bbac\b(?! ?\+)|\babitur\b|\ba-levels?\b"),
    ("cap", r"\bcap\b|\bbep\b"),
)

# Name stored with the offer -> words looked for in the CV.
LANGUAGES: dict[str, tuple[str, ...]] = {
    "Français": ("francais", "french", "frances", "franzosisch", "francese"),
    "Anglais": ("anglais", "english", "ingles", "englisch", "inglese"),
    "Espagnol": ("espagnol", "spanish", "espanol", "spanisch", "spagnolo", "espanhol"),
    "Allemand": ("allemand", "german", "aleman", "deutsch", "tedesco", "alemao"),
    "Italien": ("italien", "italian", "italiano", "italienisch"),
    "Portugais": ("portugais", "portuguese", "portugues", "portugiesisch", "portoghese"),
    "Néerlandais": ("neerlandais", "dutch", "nederlands", "niederlandisch"),
    "Arabe": ("arabe", "arabic", "arabisch", "arabo"),
    "Chinois": ("chinois", "mandarin", "chinese", "chino", "chinesisch", "cinese"),
    "Russe": ("russe", "russian", "ruso", "russisch", "russo"),
}

_YEARS = re.compile(r"(\d{1,2}) ?\+? ?(?:ans|annees|years?|anos|jahre|anni) (?:d.|de |of |di )?(?:experience|experiencia|esperienza|berufserfahrung)")
_LEVEL_YEARS = {"junior": (0, 2), "confirme": (2, 6), "senior": (6, 50)}

_TITLE_NOISE = frozenset(
    "h f hf fh m w x d l de du des et en la le les a au aux un une pour avec sur the of and for in".split()
)

# Wishes of the candidate: an offer against them is never proposed.
_WISHES = ("contract", "location", "work_mode", "salary")

_WEIGHTS = {"skills": 0.40, "experience": 0.25, "title": 0.20, "location": 0.15}


def _mentions(text: str, term: str) -> bool:
    """Whole term only: "java" is not in "javascript", "c" is not in "c++"."""
    options = [normalize_text(part) for part in re.split(r"\s+ou\s+|\|", term)]
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(option)}(?![a-z0-9+#])", text) for option in options if option
    )


def diploma_level(text: str) -> str:
    """Highest diploma found in normalized text, "" when none is mentioned."""
    return next((level for level, pattern in _DIPLOMA_PATTERNS if re.search(pattern, text)), "")


def build_candidate(user: dict[str, Any], cv: dict[str, Any] | None = None) -> dict[str, Any]:
    """What the comparison needs from a candidate, computed once for many offers."""
    cv = cv or {}
    criteria = cv.get("criteria") or {}
    lists = [
        str(item)
        for key in ("competences_techniques", "mots_cles", "outils", "langages", "certifications")
        for item in (criteria.get(key) if isinstance(criteria.get(key), list) else [])
    ]
    cv_text = str(cv.get("extracted_text") or "")
    typed = [str(user.get(key) or "") for key in ("skills_text", "diplomas_text", "experiences_text")]
    text = normalize_text("\n".join([*typed, cv_text, " ; ".join(lists)]))

    stated = [int(years) for years in _YEARS.findall(text) if int(years) <= 50]
    level = normalize_experience_level(str(user.get("experience_level") or ""))
    return {
        "user": user,
        "text": text,
        "has_background": bool(text.strip(" ;")),
        "titles": [str(user.get("target_job_title") or ""), str(criteria.get("metier") or "")],
        "years": (max(stated), max(stated)) if stated else _LEVEL_YEARS.get(level),
        "diploma": diploma_level(text),
        "languages": [
            name
            for name, words in LANGUAGES.items()
            if any(_mentions(text, word) for word in words)
            or (name == "Français" and user.get("preferred_language") == "fr")
        ],
        "skills": list(dict.fromkeys(item.strip() for item in lists if item.strip())),
    }


def _title_words(title: str) -> list[str]:
    return [word for word in re.findall(r"[a-z0-9+#]+", normalize_text(title)) if word not in _TITLE_NOISE]


def _same_word(left: str, right: str) -> bool:
    """"développeur", "développeuse" and "developer" are one job."""
    if left == right:
        return True
    common = 0
    for a, b in zip(left, right):
        if a != b:
            break
        common += 1
    return common >= max(5, 0.7 * min(len(left), len(right)))


def title_score(offer_title: str, titles: list[str]) -> int:
    wanted = _title_words(offer_title)
    best = 0.0
    for title in titles:
        words = _title_words(title)
        if not wanted or not words:
            continue
        in_offer = sum(any(_same_word(w, c) for c in words) for w in wanted) / len(wanted)
        in_title = sum(any(_same_word(c, w) for w in wanted) for c in words) / len(words)
        best = max(best, 0.6 * in_offer + 0.4 * in_title)
    return round(best * 100)


def location_score(offer: dict[str, Any], user: dict[str, Any]) -> int:
    """100 in a chosen city (or remote), 0 in a country the candidate does not look at."""
    country = normalize_country_name(str(offer.get("country") or ""))
    if country and country not in profile_countries(user):
        return 0
    if offer.get("work_mode") == "remote":
        return 100
    region, department, city = (
        normalize_text(str(offer.get(key) or "")) for key in ("region", "department_code", "city")
    )
    if not (region or department or city):
        return 100
    if country == "France":
        regions = user.get("admin_regions") or []
        zones = [item.get("code") for item in user.get("selected_departments") or []]
        cities = user.get("selected_cities") or []
        everywhere = bool(user.get("all_cities"))
    else:
        geo = (user.get("geo_by_country") or {}).get(country) or {}
        regions = geo.get("level1") or []
        zones = geo.get("level2") or []
        cities = geo.get("cities") or []
        everywhere = bool(geo.get("all_cities"))
    regions, zones, cities = (
        {normalize_text(str(item)) for item in items if item} for items in (regions, zones, cities)
    )
    if not (regions or zones or cities):
        return 100
    if city and city in cities:
        return 100
    in_zone = bool(department and department in zones) or bool(region and region in zones)
    in_region = bool(region and region in regions)
    if in_zone or (in_region and not zones):
        return 100 if everywhere or not city or not cities else 75
    return 50 if in_region else 20


def _skills(offer: dict[str, Any], text: str) -> tuple[int | None, dict[str, list[str]]]:
    required = list(offer.get("required_skills") or [])
    preferred = list(offer.get("preferred_skills") or [])
    found = [skill for skill in required if _mentions(text, skill)]
    bonus = [skill for skill in preferred if _mentions(text, skill)]
    details = {
        "found": found,
        "missing": [skill for skill in required if skill not in found],
        "preferred_found": bonus,
        "preferred_missing": [skill for skill in preferred if skill not in bonus],
    }
    if required and preferred:
        return round(80 * len(found) / len(required) + 20 * len(bonus) / len(preferred)), details
    if required or preferred:
        return round(100 * len(found or bonus) / len(required or preferred)), details
    return None, details


def _experience(min_years: int, years: tuple[int, int] | None) -> tuple[int, str]:
    if min_years <= 0:
        return 100, ""
    if years is None:
        return 50, "unknown"
    low, high = years
    if low >= min_years:
        return 100, ""
    if high >= min_years:
        return 80, ""
    return round(60 * high / min_years), "failed"


def evaluate(offer: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Score, met and missing criteria. ``eligible`` tells whether the two should meet."""
    user = candidate["user"]
    failed: list[str] = []
    unknown: list[str] = []

    skills, skill_details = _skills(offer, candidate["text"])
    if skill_details["missing"]:
        failed.append("skills")

    experience, problem = _experience(int(offer.get("min_experience_years") or 0), candidate["years"])
    if problem:
        (failed if problem == "failed" else unknown).append("experience")

    wanted_diploma = str(offer.get("min_diploma") or "none")
    if wanted_diploma != "none":
        if not candidate["diploma"]:
            unknown.append("diploma")
        elif DIPLOMA_LEVELS.index(candidate["diploma"]) < DIPLOMA_LEVELS.index(wanted_diploma):
            failed.append("diploma")

    missing_languages = [name for name in offer.get("languages") or [] if name not in candidate["languages"]]
    if missing_languages:
        # A CV that does not name a language does not prove it is not spoken.
        unknown.append("languages")

    location = location_score(offer, user)
    if location < 50:
        failed.append("location")
    contract = str(offer.get("contract_type") or "")
    if contract and contract != normalize_contract_type(str(user.get("contract_type") or "")):
        failed.append("contract")
    wish = normalize_work_mode(user.get("work_mode"))
    mode = str(offer.get("work_mode") or "")
    if mode and wish != "tous" and mode != wish:
        failed.append("work_mode")
    salary_max = int(offer.get("salary_max") or offer.get("salary_min") or 0)
    if salary_max and salary_max < int(user.get("salary_min") or 0):
        failed.append("salary")

    parts = {
        "skills": skills,
        "experience": experience,
        "title": title_score(str(offer.get("title") or ""), candidate["titles"]) if offer.get("title") else None,
        "location": location,
    }
    counted = {key: value for key, value in parts.items() if value is not None}
    score = normalize_score(
        round(sum(value * _WEIGHTS[key] for key, value in counted.items()) / sum(_WEIGHTS[key] for key in counted))
    )
    blocking = [code for code in failed if code in _WISHES or offer.get("strict_filters")]
    return {
        "score": score,
        "parts": parts,
        **skill_details,
        "missing_languages": missing_languages,
        "failed": failed,
        "unknown": unknown,
        "eligible": not blocking and score >= int(offer.get("min_score") or 0),
    }
