"""Strict job filtering by contract, geography and experience."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import unicodedata
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from typing import Any

from currencies import COUNTRY_CURRENCY, EURO_RATES, take_foreign_salaries
from france_geo import (
    get_departments,
    profile_all_cities,
    resolve_multi_geo_from_profile,
    resolve_selected_cities,
)
from freelance_platforms import (
    SEARCH_MODE_EMPLOI,
    SEARCH_MODE_FREELANCE,
    SEARCH_MODES,
    enrich_query_for_freelance,
    is_freelance_mode,
    job_matches_budget,
    profile_search_mode,
    tag_freelance_mission,
)
from job_providers import WTTJ_CONTRACT_MAP, country_code, plain_words, stated_country_code
from offer_places import french_departments, in_country_zone, in_french_zone, names_a_place
from i18n import experience_label, job_age_label, published_label, sector_label, t

CONTRACT_TYPES = (
    "CDI",
    "CDD",
    "Alternance",
    "Stage",
    "Freelance",
    "Intérim",
)

WORK_MODES = (
    "tous",
    "remote",
    "hybrid",
    "onsite",
)

_REMOTE_TOKENS = (
    "teletravail",
    "full remote",
    "100% remote",
    "100 % remote",
    "a distance",
    "remote france",
    "fully remote",
    "work from home",
)
_HYBRID_TOKENS = (
    "hybride",
    "hybrid",
    "teletravail partiel",
    "remote partiel",
    "2 jours remote",
    "3 jours remote",
)
_ONSITE_TOKENS = (
    "presentiel",
    "on-site",
    "onsite",
    "sur site",
    "bureau uniquement",
)

_NO_REMOTE = re.compile(
    r"\b(?:pas de|pas en|aucun|sans|non eligible au|no|not|non) (?:full )?(?:teletravail|remote)(?: work)?\b"
    r"(?! (?:complet|total|integral|a 100))|\bteletravail ?:? ?(?:non|impossible|aucun)\b"
)
_DAYS_REMOTE = re.compile(
    r"\bjours?(?: par semaine)? (?:de |en )?(?:teletravail|remote)\b"
    r"|\bteletravail ?:? ?\(?(?:de |jusqu'a )?\d(?: ?(?:a|-|/) ?\d)? ?(?:jours?|j)\b"
)

_SALARY_K_RE = re.compile(r"(\d{2,3})\s*[kK](?:\s*(?:€|eur|euros?))?")
_SALARY_EURO_RE = re.compile(
    r"(\d{2,3}(?:[\s\u00a0.]?\d{3})+)\s*(?:€|eur(?:os)?)",
    re.IGNORECASE,
)
_SALARY_RANGE_RE = re.compile(
    r"(\d{2,3}(?:[\s\u00a0.]?\d{3})+|\d{2,3}\s*[kK])\s*[-–à/]\s*"
    r"(\d{2,3}(?:[\s\u00a0.]?\d{3})+|\d{2,3}\s*[kK])"
)

from world_geo import (
    country_location_match_tokens,
    get_country_geo,
    merge_profile_geo,
    normalize_country_name,
    profile_countries,
    profile_primary_country,
    sync_france_legacy_fields,
    validate_profile_countries_geo,
)

GEO_FILTER_MODE_DEFAULT = "departement"
GEO_FILTER_MODES = (GEO_FILTER_MODE_DEFAULT,)


def normalize_geo_filter_mode(mode: str | None) -> str:
    """Always filter with the selected country, region, department and cities."""
    return GEO_FILTER_MODE_DEFAULT

JOB_MAX_AGE_DAYS_OPTIONS = (1, 3, 7, 30)
DEFAULT_JOB_MAX_AGE_DAYS = 7

EXPERIENCE_LEVELS = (
    "junior",
    "confirme",
    "senior",
    "tous",
)

SECTOR_OPTIONS = (
    "Informatique",
    "Télécoms",
    "Finance",
    "Santé",
    "Industrie",
    "Commerce",
    "Transport",
    "Énergie",
    "Consulting",
    "Public",
    "Éducation",
    "Immobilier",
    "Média",
    "Autre",
)

CONTRACT_ALIASES: dict[str, tuple[str, ...]] = {
    "CDI": (
        "cdi",
        "permanent",
        "durée indéterminée",
        "duree indeterminee",
        "temps plein",
        "full time",
        "full-time",
    ),
    "CDD": (
        "cdd",
        "contract",
        "durée déterminée",
        "duree determinee",
        "fixed term",
        "fixed-term",
    ),
    "Alternance": (
        "alternance",
        "alternant",
        "alternante",
        " en alternance",
        "apprentissage",
        "apprenti",
        "apprentie",
        "contrat pro",
        "contrat de professionnalisation",
        "contrat d'apprentissage",
        "contrat d apprentissage",
        "professionnalisation",
        "work-study",
        "work study",
        # Not « cfa »: in the building trade, « CFO / CFA » are electrical currents.
    ),
    "Stage": (
        "stage",
        "internship",
        "stagiaire",
        "intern ",
    ),
    "Freelance": (
        "freelance",
        "indépendant",
        "independant",
        "independent contractor",
        "portage",
    ),
    "Intérim": (
        "intérim",
        "interim",
        "mission intérimaire",
        "mission interim",
        "temporaire",
        "temporary",
    ),
}

ADZUNA_CONTRACT_MAP = {
    "permanent": "CDI",
    "contract": "CDD",
    "part_time": "CDI",
}

# Terms appended to Adzuna/SerpApi queries to surface the right contract type.
CONTRACT_SEARCH_TERMS: dict[str, str] = {
    "Alternance": "alternance",
    "Stage": "stage",
    "CDD": "CDD",
    "Intérim": "intérim",
    "Freelance": "freelance",
}

# Prefer specific contracts before generic Adzuna metadata (often wrong).
CONTRACT_INFERENCE_ORDER = (
    "Alternance",
    "Stage",
    "Intérim",
    "Freelance",
    "CDD",
    "CDI",
)

EXPERIENCE_ALIASES: dict[str, tuple[str, ...]] = {
    "junior": (
        "junior",
        "debutant",
        "débutant",
        "debutant",
        "0-2 ans",
        "1 an d'experience",
        "2 ans d'experience",
        "young professional",
        "jeune diplome",
        "jeune diplômé",
        "first experience",
    ),
    "confirme": (
        "confirme",
        "confirmé",
        "intermediaire",
        "intermédiaire",
        "3 ans",
        "4 ans",
        "5 ans",
        "2 a 5 ans",
        "2 à 5 ans",
        "experimente",
        "expérimenté",
    ),
    "senior": (
        "senior",
        "expert",
        "lead",
        "principal",
        "architecte",
        "5+ ans",
        "10 ans",
        "15 ans",
        "chef de",
        "manager",
        "directeur",
    ),
}

# Starts of words, on normalized text (lowercase, no accents). "Autre" says nothing: no word.
SECTOR_WORDS: dict[str, tuple[str, ...]] = {
    "Informatique": ("informati", "logiciel", "software", "cyber", "devops", "developpeu", "saas", "cloud"),
    "Télécoms": ("telecom", "fibre optique", "5g", "operateur mobile", "reseaux mobiles"),
    "Finance": ("financ", "banque", "bancaire", "banking", "assurance", "insurance", "fintech", "comptab"),
    "Santé": (
        "sante", "health", "medical", "medecin", "infirmier", "soignant", "patient", "hopita", "hospital",
        "clinique", "ehpad", "pharma",
    ),
    "Industrie": ("industri", "manufactur", "usine", "atelier de production", "ligne de production"),
    "Commerce": ("commerce", "retail", "magasin", "e-commerce", "grande distribution", "vendeu", "point de vente"),
    "Transport": ("transport", "logisti", "supply chain", "entrepot", "livraison", "ferroviaire", "aerien"),
    "Énergie": ("energ", "electricite", "nucleaire", "petrol", "eolien", "photovoltai", "renouvelable"),
    "Consulting": ("consulting", "consultan", "cabinet de conseil", "societe de conseil", "audit"),
    "Public": (
        "service public", "secteur public", "fonction publique", "collectivite", "ministere", "mairie",
        "prefecture", "public sector",
    ),
    "Éducation": ("educati", "enseign", "ecole", "universit", "pedagog", "professeur", "e-learning"),
    "Immobilier": ("immobilie", "real estate", "foncier", "syndic", "copropriete"),
    "Média": ("media", "journalis", "publicit", "audiovisu", "edition", "presse", "advertising"),
}

def build_domicile_location(profile: dict[str, Any]) -> str:
    """Legacy home address string (optional — not used for job search)."""
    parts: list[str] = []
    city = str(profile.get("home_city", "")).strip()
    postal = str(profile.get("postal_code", "")).strip()
    country = profile_country(profile)
    if city:
        parts.append(city)
    if postal:
        parts.append(postal)
    parts.append(country)
    return ", ".join(parts)


def _build_france_search_locations(
    profile: dict[str, Any],
    *,
    max_locations: int = 8,
) -> list[str]:
    country = "France"
    locations: list[str] = []
    seen: set[str] = set()

    def add(label: str) -> None:
        loc = label.strip()
        if not loc or len(locations) >= max_locations:
            return
        key = normalize_text(loc)
        if key in seen:
            return
        seen.add(key)
        locations.append(loc)

    if profile_all_cities(profile):
        _, departments = resolve_multi_geo_from_profile(profile)
        for dept in departments:
            name = (dept.get("name") or "").strip()
            code = (dept.get("code") or "").strip()
            if name:
                add(f"{name}, {country}")
            elif code:
                add(f"{code}, {country}")
    else:
        for city in resolve_selected_cities(profile):
            add(f"{city}, {country}")

    regions, departments = resolve_multi_geo_from_profile(profile)
    for dept in departments:
        name = (dept.get("name") or "").strip()
        if name:
            add(f"{name}, {country}")
    for region in regions:
        add(f"{region}, {country}")

    if not locations:
        add(country)
    return locations


def _build_country_search_locations(
    country: str,
    geo: dict[str, Any],
    *,
    max_locations: int = 8,
) -> list[str]:
    country = normalize_country_name(country)
    locations: list[str] = []
    seen: set[str] = set()

    def add(label: str) -> None:
        loc = label.strip()
        if not loc or len(locations) >= max_locations:
            return
        key = normalize_text(loc)
        if key in seen:
            return
        seen.add(key)
        locations.append(loc)

    if country == "France":
        fake_profile = sync_france_legacy_fields(
            {"country": country, "geo_filter_mode": "departement"},
            geo,
        )
        return _build_france_search_locations(fake_profile, max_locations=max_locations)

    if geo.get("all_cities"):
        for subdiv1 in geo.get("level1") or []:
            add(f"{subdiv1}, {country}")
        for subdiv2 in geo.get("level2") or []:
            add(f"{subdiv2}, {country}")
        if not locations:
            add(country)
        return locations

    for city in geo.get("cities") or []:
        add(f"{city}, {country}")
    for subdiv2 in geo.get("level2") or []:
        add(f"{subdiv2}, {country}")
    for subdiv1 in geo.get("level1") or []:
        add(f"{subdiv1}, {country}")
    if not locations:
        add(country)
    return locations


def build_country_search_locations(
    country: str,
    geo: dict[str, Any],
    *,
    max_locations: int = 8,
) -> list[str]:
    """Build job-board location hints for one country."""
    return _build_country_search_locations(country, geo, max_locations=max_locations)


def build_profile_search_locations(
    profile: dict[str, Any],
    *,
    max_locations: int = 8,
) -> list[str]:
    """Build job-board location hints for all selected countries."""
    geo_map = merge_profile_geo(profile)
    locations: list[str] = []
    seen: set[str] = set()
    per_country = max(3, max_locations // max(1, len(profile_countries(profile))))
    for country in profile_countries(profile):
        for loc in _build_country_search_locations(
            country,
            geo_map.get(country, {}),
            max_locations=per_country,
        ):
            key = normalize_text(loc)
            if key not in seen and len(locations) < max_locations:
                seen.add(key)
                locations.append(loc)
    return locations


def build_profile_search_location(profile: dict[str, Any]) -> str:
    """Primary location hint for a single-query search."""
    locations = build_profile_search_locations(profile, max_locations=1)
    return locations[0] if locations else profile_country(profile)


def profile_country(profile: dict[str, Any]) -> str:
    return profile_primary_country(profile)


@lru_cache(maxsize=2048)
def normalize_text(value: str) -> str:
    """Lowercase, accent-free text. Cached: each offer is normalized by every filter."""
    text = unicodedata.normalize("NFKD", value or "")
    # No accent mark below U+0300: whole CVs go through here.
    text = "".join(ch for ch in text if ch < "\u0300" or not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.strip().lower())


def normalize_contract_type(value: str) -> str:
    cleaned = value.strip()
    for contract in CONTRACT_TYPES:
        if normalize_text(cleaned) == normalize_text(contract):
            return contract
    return cleaned


def wanted_contracts(profile: dict[str, Any]) -> list[str]:
    """Every contract the candidate accepts, in the order of ``CONTRACT_TYPES``. The first is ``contract_type``."""
    chosen = [profile.get("contract_type"), *(profile.get("contract_types") or [])]
    contracts = {normalize_contract_type(str(value)) for value in chosen if value} or {"CDI"}
    order = {name: rank for rank, name in enumerate(CONTRACT_TYPES)}
    return sorted(contracts, key=lambda name: order.get(name, len(order)))


def parse_contracts(value: Any) -> list[str]:
    """JSON list of the database: only the contracts that exist."""
    try:
        found = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return [name for name in CONTRACT_TYPES if isinstance(found, list) and name in found]


def search_contracts(profile: dict[str, Any]) -> list[str]:
    """Contracts to ask the job boards for, one search each. "" is a search without any.

    A CDI and a CDD are found together by the title alone. The others need their own word:
    « Comptable » hardly ever brings back « Comptable en alternance ».
    """
    contracts = wanted_contracts(profile)
    usual = [name for name in contracts if name in ("CDI", "CDD")]
    return [*(usual if len(usual) == 1 else usual and [""]), *(name for name in contracts if name not in usual)]


def normalize_work_mode(value: str | None) -> str:
    raw = normalize_text(str(value or "tous"))
    aliases = {
        "tous": "tous",
        "all": "tous",
        "indifferent": "tous",
        "indifférent": "tous",
        "remote": "remote",
        "teletravail": "remote",
        "télétravail": "remote",
        "full remote": "remote",
        "hybrid": "hybrid",
        "hybride": "hybrid",
        "onsite": "onsite",
        "on-site": "onsite",
        "presentiel": "onsite",
        "présentiel": "onsite",
        "sur site": "onsite",
    }
    return aliases.get(raw, "tous" if raw in {"", "none"} else "tous")


def normalize_salary_min(value: Any) -> int:
    try:
        amount = int(float(str(value).replace(" ", "").replace("\xa0", "")))
    except (TypeError, ValueError):
        return 0
    return max(0, min(500_000, amount))


def _salary_token_to_int(token: str) -> int | None:
    raw = (token or "").strip().lower().replace("\xa0", " ")
    if not raw:
        return None
    if re.search(r"[kK]\s*$", raw) or re.search(r"\d{2,3}\s*[kK]", raw):
        digits = re.sub(r"[^\d]", "", raw)
        if digits:
            return int(digits) * 1000
        return None
    digits = re.sub(r"[^\d]", "", raw)
    if not digits:
        return None
    amount = int(digits)
    if amount < 200:
        return amount * 1000
    return amount


def parse_annual_salary_eur(text: str, country: str = "") -> int | None:
    """Lowest annual salary mentioned in free text, in euros, or None.

    ``country`` is the ISO code of the offer's country: its currency is the one meant
    when an amount names none.
    """
    foreign, blob = take_foreign_salaries(str(text or ""), country)
    if not blob.strip():
        return min(foreign) if foreign else None
    rate = EURO_RATES[COUNTRY_CURRENCY.get(country, "EUR")]
    amounts = list(foreign)

    def _add(amount: float | None) -> None:
        if amount and 15_000 <= amount <= 400_000:
            amounts.append(round(amount))

    for match in _SALARY_EURO_RE.finditer(blob):
        _add(_salary_token_to_int(match.group(1)))
    if rate != 1:
        blob = _SALARY_EURO_RE.sub(" ", blob)
    for match in _SALARY_RANGE_RE.finditer(blob):
        for token in match.groups():
            _add((_salary_token_to_int(token) or 0) / rate)
    for match in _SALARY_K_RE.finditer(blob):
        _add(int(match.group(1)) * 1000 / rate)
    return min(amounts) if amounts else None


def infer_job_work_mode(job: dict[str, Any]) -> str | None:
    """Return remote / hybrid / onsite when the listing says so."""
    blob = normalize_text(
        " ".join(
            str(job.get(field) or "")
            for field in ("title", "location", "description", "work_mode", "workplace")
        )
    )
    if _NO_REMOTE.search(blob):
        return "onsite"
    if any(token in blob for token in _HYBRID_TOKENS) or _DAYS_REMOTE.search(blob):
        return "hybrid"
    if any(token in blob for token in _REMOTE_TOKENS) or blob in {
        "remote",
        "teletravail",
        "full remote",
    }:
        return "remote"
    if any(token in blob for token in _ONSITE_TOKENS):
        return "onsite"
    return None


def infer_job_salary_min(job: dict[str, Any], country: str = "") -> int | None:
    """Lowest yearly salary of an offer, in euros. ``country``: where the candidate searches."""
    code = stated_country_code(str(job.get("location") or "")) or country_code(country)
    for field in ("salary_min", "salary", "compensation"):
        raw = job.get(field)
        if raw in (None, ""):
            continue
        if isinstance(raw, (int, float)) and raw > 0:
            amount = int(raw)
            if amount < 1000:
                amount *= 1000
            return amount
        parsed = parse_annual_salary_eur(str(raw), code)
        if parsed:
            return parsed
    return parse_annual_salary_eur(
        " ".join(str(job.get(field) or "") for field in ("title", "description")), code
    )


def extract_french_department(postal_code: str) -> str:
    """Return French department code from a postal code (e.g. 94450 -> 94)."""
    digits = re.sub(r"\D", "", postal_code or "")
    if len(digits) < 2:
        return ""
    if digits.startswith(("971", "972", "973", "974", "976")):
        return digits[:3]
    if digits.startswith(("200", "201")):
        return "2A" if digits.startswith("200") else "2B"
    return digits[:2]


def _aliases_pattern(aliases: tuple[str, ...]) -> re.Pattern[str]:
    """Whole words only: « expertise » is not « expert », « contractant » not « contract »."""
    words = sorted({normalize_text(alias) for alias in aliases}, key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(word) for word in words) + r")(?!\w)")


_CONTRACT_IN_BOTH = {
    contract: _aliases_pattern((*aliases, "intern") if contract == "Stage" else aliases)
    for contract, aliases in CONTRACT_ALIASES.items()
}
# The same contracts under their names abroad. Read in titles only: most German offers
# ask for « eine abgeschlossene Ausbildung » in their text, whatever the contract.
_ABROAD_IN_TITLE = {
    "Alternance": (
        # Not the people who run the apprenticeships: « Leiter Ausbildung », « Apprenticeship Manager ».
        r"^(?!.*(?<!\w)(?:leiter|leitung|ausbilder|referent|koordinator|recruiter)(?:in)?(?!\w))"
        r".*(?<!\w)(?:azubis?|auszubildende[nr]?|lehrstellen?|lehrlinge?|lernende[nr]?|duale[srn]? studium|duale[rn]? student(?:in)?"
        r"|(?<!abgeschlossener )(?<!abgeschlossene )(?<!mit )(?<!ohne )(?<!nach )ausbildung"
        r"|apprentices?|apprenticeships?(?! (?:manager|coordinator|officer|assessor|tutor|lead|advisor|specialist))"
        r"|apprendist[aie]|apprendistato|aprendiz(?:es)?|formacion dual|leerwerkplek|leerwerktraject|larling|lærling)(?!\w)"
    ),
    "Stage": (
        r"(?<!\w)(?:praktikum|praktika|praktikant(?:in|en)?|tirocinio|tirocinant[ei]"
        r"|becari[oa]|en practicas|practicas|estagio|estagiari[oa])(?!\w)"
    ),
}
_CONTRACT_IN_TITLE = {
    contract: re.compile(f"(?:{pattern.pattern})|(?:{_ABROAD_IN_TITLE[contract]})") if contract in _ABROAD_IN_TITLE else pattern
    for contract, pattern in _CONTRACT_IN_BOTH.items()
}
# In the text of an offer, « stage » and « contract » are also everyday English
# words, and past work placements are often mentioned as experience.
_CONTRACT_IN_TEXT = {
    **_CONTRACT_IN_BOTH,
    "Stage": re.compile(
        r"(?<!\w)(?:(?:offre|convention|sujet|duree|type de contrat ?:?|contrat ?:) ?(?:de |du )?stage"
        r"|stage (?:de fin|conventionne|pfe|de \d|\d)|en stage|stagiaire|this internship|internship program)(?!\w)"
    ),
    "CDD": _aliases_pattern(
        tuple(alias for alias in CONTRACT_ALIASES["CDD"] if alias != "contract")
    ),
}


# Contract named by the source itself: our own names, and the codes of France Travail.
_CONTRACT_LABELS = {
    **{normalize_text(contract): contract for contract in CONTRACT_TYPES},
    "mis": "Intérim",
    "tti": "Intérim",
    "din": "Intérim",
    "sai": "CDD",
    "ddi": "CDD",
    "lib": "Freelance",
}


def infer_job_contract(job: dict[str, Any]) -> str:
    """Contract of an offer: the source, then the title, the description and vague metadata."""
    title = normalize_text(str(job.get("title", "")))
    stated = _CONTRACT_LABELS.get(normalize_text(str(job.get("contract_type") or "")), "")
    if stated:
        # Work-study offers and internships are often filed under CDD.
        for contract in ("Alternance", "Stage"):
            if _CONTRACT_IN_TITLE[contract].search(title):
                return contract
        return stated
    for field, patterns in (("title", _CONTRACT_IN_TITLE), ("description", _CONTRACT_IN_TEXT)):
        text = normalize_text(str(job.get(field, "")))
        for contract in CONTRACT_INFERENCE_ORDER:
            if patterns[contract].search(text):
                return contract

    raw_type = str(job.get("contract_type", "")).strip().lower()
    if raw_type in WTTJ_CONTRACT_MAP:
        return WTTJ_CONTRACT_MAP[raw_type]
    if raw_type in ADZUNA_CONTRACT_MAP:
        return ADZUNA_CONTRACT_MAP[raw_type]
    if re.search(r"\b(?:permanent|unbefristet|indefinido)\b", raw_type):
        return "CDI"
    # « Fixed-term », « Internship »... « Full-time » says nothing about the contract.
    for contract in CONTRACT_INFERENCE_ORDER:
        if contract != "CDI" and _CONTRACT_IN_TITLE[contract].search(normalize_text(raw_type)):
            return contract

    return ""


def normalize_job_max_age_days(value: Any) -> int:
    """Normalize publication age filter (days)."""
    try:
        days = int(value)
    except (TypeError, ValueError):
        days = DEFAULT_JOB_MAX_AGE_DAYS
    if days == 14:
        days = 7
    if days not in JOB_MAX_AGE_DAYS_OPTIONS:
        return DEFAULT_JOB_MAX_AGE_DAYS
    return days


def job_max_age_label(days: int) -> str:
    return job_age_label(normalize_job_max_age_days(days))


_RELATIVE_AGE_PATTERN = re.compile(
    r"(\d+)\s*(?:day|days|jour|jours|hour|hours|heure|heures|week|weeks|semaine|semaines)"
    r"|il\s+y\s+a\s+(\d+)\s*(?:jour|jours|heure|heures|semaine|semaines)",
    re.IGNORECASE,
)


def parse_job_published_at(job: dict[str, Any]) -> datetime | None:
    """Parse publication datetime from a normalized job dict."""
    raw = job.get("published_at") or job.get("created_at") or job.get("posted_at")
    if raw is None or raw == "":
        return None

    if isinstance(raw, (int, float)):
        ts = float(raw)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None

    text = str(raw).strip()
    if not text:
        return None

    lowered = text.lower()
    if lowered in {"today", "aujourd'hui", "aujourdhui"}:
        return datetime.now(timezone.utc)

    rel = _RELATIVE_AGE_PATTERN.search(lowered)
    if rel:
        amount = int(rel.group(1) or rel.group(2) or "0")
        if amount <= 0:
            return datetime.now(timezone.utc)
        unit = lowered[rel.start() : rel.end()]
        if any(token in unit for token in ("hour", "heure")):
            return datetime.now(timezone.utc) - timedelta(hours=amount)
        if any(token in unit for token in ("week", "semaine")):
            return datetime.now(timezone.utc) - timedelta(days=amount * 7)
        return datetime.now(timezone.utc) - timedelta(days=amount)

    iso_candidates = [text.replace("Z", "+00:00")]
    if "T" not in text and re.match(r"\d{4}-\d{2}-\d{2}", text):
        iso_candidates.append(f"{text}T00:00:00+00:00")
    for candidate in iso_candidates:
        try:
            dt = datetime.fromisoformat(candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue

    for fmt in ("%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y"):
        try:
            dt = datetime.strptime(text[:19], fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def job_matches_publication_age(
    job: dict[str, Any],
    max_age_days: int,
    *,
    now: datetime | None = None,
) -> bool:
    """Keep jobs published within the last max_age_days (skip if date unknown)."""
    max_age_days = normalize_job_max_age_days(max_age_days)
    published = parse_job_published_at(job)
    if published is None:
        return True
    reference = now or datetime.now(timezone.utc)
    return published >= reference - timedelta(days=max_age_days)


def format_job_published_label(job: dict[str, Any]) -> str:
    """Human-readable publication age for UI."""
    published = parse_job_published_at(job)
    if not published:
        return published_label(unknown=True)
    days = (datetime.now(timezone.utc) - published).days
    return published_label(days)


def enrich_query_for_contract(query: str, contract_type: str) -> str:
    """Add contract keyword to job search query when missing."""
    cleaned = query.strip()
    expected = normalize_contract_type(contract_type)
    boost = CONTRACT_SEARCH_TERMS.get(expected, "")
    if not boost or not cleaned:
        return cleaned
    if normalize_text(boost) in normalize_text(cleaned):
        return cleaned
    return f"{cleaned} {boost}".strip()


def enrich_search_query(query: str, profile: dict[str, Any] | None, contract_type: str = "") -> str:
    """Boost the query for employment contract or freelance mission search."""
    contract = contract_type or str((profile or {}).get("contract_type") or "")
    boosted = enrich_query_for_contract(query, contract)
    if is_freelance_mode(profile) or normalize_contract_type(contract) == "Freelance":
        return enrich_query_for_freelance(boosted)
    return boosted


SEARCH_PHASE_TITLE = "title"
SEARCH_PHASE_SIMILAR = "similar"
SEARCH_PHASE_SKILLS = "skills"
SEARCH_PHASE_CAREER = "career"
SEARCH_PHASE_FREELANCE = "freelance_platforms"
SEARCH_PHASE_BONUS = {
    SEARCH_PHASE_FREELANCE: 130,
    # Not above the title: the site of a large company says nothing about the CV.
    SEARCH_PHASE_CAREER: 100,
    SEARCH_PHASE_TITLE: 100,
    SEARCH_PHASE_SIMILAR: 45,
    SEARCH_PHASE_SKILLS: 15,
}

_SEARCH_QUERY_STOPWORDS = {
    "avec",
    "dans",
    "pour",
    "plus",
    "sans",
    "sous",
    "dont",
    "cette",
    "leur",
    "leurs",
    "mise",
    "place",
    "ainsi",
    "entre",
    "selon",
    "chez",
    "lors",
    "afin",
    "the",
    "and",
    "des",
    "les",
    "une",
    "du",
    "de",
    "la",
    "le",
    "sur",
    "par",
    "aux",
}


def _unique_search_queries(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in values:
        text = " ".join(str(item or "").split())
        key = text.lower()
        if len(text) < 3 or key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def ordered_search_phases(
    title: str,
    similar: list[str] | None = None,
    skill_queries: list[str] | None = None,
    metier: str = "",
) -> list[tuple[str, list[str]]]:
    """Title first, then similar job titles, then skills/missions."""
    seen: set[str] = set()

    def take(values: list[str]) -> list[str]:
        chunk: list[str] = []
        for item in _unique_search_queries(values):
            key = item.lower()
            if key in seen:
                continue
            seen.add(key)
            chunk.append(item)
        return chunk

    phases: list[tuple[str, list[str]]] = []
    title_queries = take([title, metier])
    similar_queries = take(list(similar or []))
    skills = take(list(skill_queries or []))
    if title_queries:
        phases.append((SEARCH_PHASE_TITLE, title_queries))
    if similar_queries:
        phases.append((SEARCH_PHASE_SIMILAR, similar_queries[:4]))
    if skills:
        phases.append((SEARCH_PHASE_SKILLS, skills[:3]))
    return phases


def build_skill_mission_search_queries(
    cv_profile: dict[str, Any] | None,
    *,
    limit: int = 3,
) -> list[str]:
    """Build follow-up job-board queries from CV skills and duties."""
    profile = cv_profile or {}
    skills: list[str] = []
    for key in ("competences_techniques", "mots_cles", "outils", "langages"):
        for item in profile.get(key) or []:
            text = " ".join(str(item).split())
            if text and text.lower() not in {item.lower() for item in skills}:
                skills.append(text)

    queries: list[str] = []
    if skills:
        queries.append(" ".join(skills[:3]))
        if len(skills) > 3:
            queries.append(" ".join(skills[3:6]))

    mission_terms: list[str] = []
    seen_terms: set[str] = set()
    for exp in profile.get("experiences") or []:
        raw = ""
        if isinstance(exp, dict):
            raw = str(exp.get("missions") or exp.get("missions_liees") or "")
        else:
            raw = str(exp)
        for token in re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9+.#/-]{3,}", raw):
            folded = token.lower()
            if folded in _SEARCH_QUERY_STOPWORDS or folded in seen_terms:
                continue
            seen_terms.add(folded)
            mission_terms.append(token)
            if len(mission_terms) >= 6:
                break
        if len(mission_terms) >= 6:
            break
    if mission_terms:
        queries.append(" ".join(mission_terms[:4]))
    return _unique_search_queries(queries)[:limit]


def tag_jobs_search_phase(jobs: list[dict[str, Any]], phase: str) -> list[dict[str, Any]]:
    tagged: list[dict[str, Any]] = []
    for job in jobs:
        item = dict(job)
        item.setdefault("_search_phase", phase)
        tagged.append(item)
    return tagged


def normalize_job_search_plan(raw: dict[str, Any], fallback_title: str) -> dict[str, Any]:
    """Keep the target job title as the first query; similar titles go to variantes."""
    title = " ".join(str(fallback_title or "").strip().split())
    metier = str((raw or {}).get("metier") or title).strip() or title
    variants_raw = (raw or {}).get("variantes") or []
    variants: list[str] = []
    seen = {title.lower(), metier.lower()}
    extra = str((raw or {}).get("query_recherche") or "").strip()
    if extra and extra.lower() not in seen:
        variants.append(extra)
        seen.add(extra.lower())
    if isinstance(variants_raw, list):
        for item in variants_raw:
            text = str(item).strip()
            if text and text.lower() not in seen:
                variants.append(text)
                seen.add(text.lower())
    return {
        "metier": metier,
        "query_recherche": title or metier,
        "variantes": variants[:4],
        "source_title": title,
    }


def format_filter_rejection_hint(
    stats: dict[str, Any],
    profile: dict[str, Any],
) -> str:
    """Human-readable hint when strict filters remove all jobs."""
    parts: list[str] = []
    contract = " / ".join(wanted_contracts(profile))
    if stats.get("rejected_contract", 0) >= stats.get("total", 0) * 0.5:
        parts.append(
            f"contrat **{contract}** (Adzuna classe souvent les offres en CDI — "
            "la recherche inclut maintenant le mot-clé du contrat)"
        )
    if stats.get("rejected_geo", 0):
        cities = resolve_selected_cities(profile)
        parts.append(
            "zone géographique "
            f"(villes : {', '.join(cities[:3])}{'…' if len(cities) > 3 else ''})"
        )
    if stats.get("rejected_experience", 0):
        parts.append(f"niveau **{stats.get('experience_level', '—')}**")
    if stats.get("rejected_publication_age", 0):
        parts.append(
            f"date de publication (**{job_max_age_label(profile.get('job_max_age_days', 7))}**)"
        )
    if stats.get("rejected_budget", 0):
        parts.append("budget / TJM de la mission")
    return " · ".join(parts) if parts else "filtres stricts du profil"


def normalize_experience_level(value: str) -> str:
    cleaned = normalize_text(value)
    mapping = {
        "junior": "junior",
        "debutant": "junior",
        "débutant": "junior",
        "confirme": "confirme",
        "confirmé": "confirme",
        "senior": "senior",
        "tous": "tous",
        "tous niveaux": "tous",
    }
    return mapping.get(cleaned, cleaned)


def parse_target_sectors(raw: Any) -> list[str]:
    """Parse sector list from JSON string, list, or comma-separated text."""
    if isinstance(raw, list):
        return [str(s).strip() for s in raw if str(s).strip()]
    if not raw:
        return []
    text = str(raw).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(s).strip() for s in parsed if str(s).strip()]
    except json.JSONDecodeError:
        pass
    return [part.strip() for part in text.split(",") if part.strip()]


def serialize_target_sectors(sectors: list[str]) -> str:
    return json.dumps([s for s in sectors if s], ensure_ascii=False)


def resolve_experience_level(
    profile: dict[str, Any],
    cv_profile: dict[str, Any] | None = None,
) -> str:
    level = normalize_experience_level(str(profile.get("experience_level", "")).strip())
    if level and level != "tous":
        return level
    if level == "tous":
        return "tous"
    if cv_profile:
        cv_level = normalize_experience_level(str(cv_profile.get("niveau_experience", "")))
        if cv_level:
            return cv_level
    return "confirme"


def is_company_career_job(job: dict[str, Any]) -> bool:
    """True for openings taken from a company career / ATS page."""
    source = normalize_text(str(job.get("source") or ""))
    if "carriere entreprise" in source or "career site" in source:
        return True
    if str(job.get("_search_phase") or "").strip().lower() == SEARCH_PHASE_CAREER:
        return True
    url = str(job.get("url") or "").lower()
    return any(
        fragment in url
        for fragment in (
            "greenhouse.io",
            "lever.co",
            "smartrecruiters.com",
            "myworkdayjobs.com",
            "ashbyhq.com",
        )
    )


_LEVEL_WORDS = {level: _aliases_pattern(aliases) for level, aliases in EXPERIENCE_ALIASES.items()}
_YEARS_REQUIRED = re.compile(
    r"(?<!\d)(\d{1,2})(?: ?(?:-|a|to|ou|/) ?(\d{1,2}))? ?(\+)? ?(?:ans|annees|years?)\b(?=.{0,40}\bexperiences?\b)"
    r"|\bexperience\b[^.\d]{0,40}?(\d{1,2})(?: ?(?:-|a|to|ou|/) ?(\d{1,2}))? ?(\+)? ?(?:ans|annees|years?)\b"
)
_JUNIOR_IN_TEXT = re.compile(
    r"(?<!\w)(?:junior|debutante?s?(?: acceptes?)?|jeunes? diplomee?s?|young professional|first experience)(?!\w)"
)
_CONFIRMED_IN_TEXT = re.compile(r"(?<!\w)(?:confirmee?|experimentee?|intermediaire)(?!\w)")


def infer_job_experience_level(job: dict[str, Any]) -> str:
    """Level asked by an offer, empty when it is not stated.

    The title decides. In the text, only the years of experience and a few clear
    words count: « expertise », « leadership » or « missions principales » say
    nothing about the level.
    """
    stated = normalize_text(f"{job.get('title', '')} {job.get('experience_level', '')}")
    for level in ("senior", "junior", "confirme"):
        if _LEVEL_WORDS[level].search(stated):
            return level
    text = normalize_text(str(job.get("description", "")))
    years = _YEARS_REQUIRED.search(text)
    if years:
        minimum = int(years.group(1) or years.group(4))
        maximum = int(years.group(2) or years.group(5) or minimum)
        or_more = bool(years.group(3) or years.group(6))
        if minimum >= 8 or (or_more and minimum >= 5):
            return "senior"
        return "confirme" if minimum >= 3 or (minimum == 2 and maximum >= 4) else "junior"
    if _JUNIOR_IN_TEXT.search(text):
        return "junior"
    return "confirme" if _CONFIRMED_IN_TEXT.search(text) else ""


def job_matches_experience_level(job: dict[str, Any], expected_level: str) -> bool:
    """Keep unknown levels; drop only a clear mismatch with the profile."""
    expected = normalize_experience_level(expected_level)
    if not expected or expected == "tous":
        return True
    inferred = infer_job_experience_level(job)
    if not inferred:
        return True
    return inferred == expected


@lru_cache(maxsize=None)
def _sector_pattern(sector: str) -> re.Pattern[str]:
    words = "|".join(re.escape(word) for word in SECTOR_WORDS[sector])
    return re.compile(rf"(?<!\w)(?:{words})")


def in_preferred_sector(job: dict[str, Any], profile: dict[str, Any] | None) -> bool:
    """Offer of a sector the candidate prefers. It only moves the offer up: none is dropped for it.

    One word in the title or the company name is enough. Descriptions quote other
    sectors (customers, benefits): two different words are needed there.
    """
    sectors = [s for s in parse_target_sectors((profile or {}).get("target_sectors")) if s in SECTOR_WORDS]
    if not sectors:
        return False
    headline = normalize_text(f"{job.get('title', '')} {job.get('company', '')}")
    if any(_sector_pattern(sector).search(headline) for sector in sectors):
        return True
    text = normalize_text(str(job.get("description", "")))
    return any(len(set(_sector_pattern(sector).findall(text))) >= 2 for sector in sectors)


def job_matches_work_mode(job: dict[str, Any], user_mode: str) -> bool:
    """Keep unknown work modes; drop only a clear mismatch."""
    expected = normalize_work_mode(user_mode)
    if expected == "tous":
        return True
    inferred = infer_job_work_mode(job)
    if not inferred:
        return True
    return inferred == expected


def job_matches_salary(job: dict[str, Any], salary_min: int, country: str = "") -> bool:
    """Keep offers without a published salary; drop those below the floor."""
    floor = normalize_salary_min(salary_min)
    if floor <= 0:
        return True
    listed = infer_job_salary_min(job, country)
    if listed is None:
        return True
    return listed >= floor


def job_matches_country(job: dict[str, Any], expected_country: str) -> bool:
    """The location names the country, or for France a French place."""
    location = str(job.get("location", ""))
    country = normalize_country_name(expected_country or "France")
    if country == "France" and french_departments(location):
        return True
    text = f" {plain_words(location)} "
    # Whole words: « de » is Germany, yet not in « Netherlands ». Two letters are too vague.
    return any(
        f" {plain_words(token)} " in text
        for token in country_location_match_tokens(country)
        if len(token) >= 3
    )


def _career_job_is_france_wide(job: dict[str, Any]) -> bool:
    location = normalize_text(str(job.get("location") or ""))
    if not location:
        return False
    markers = (
        "france entiere",
        "toute la france",
        "all france",
        "nationwide",
        "remote france",
        "france remote",
    )
    if location in {"france", "remote", "teletravail"}:
        return True
    return any(marker in location for marker in markers)


def _is_wanted_remote_job(job: dict[str, Any], profile: dict[str, Any], country: str) -> bool:
    """Remote offer that gives no place, for a candidate who asked for remote work."""
    if normalize_work_mode(profile.get("work_mode")) != "remote":
        return False
    location = str(job.get("location") or "")
    stated = stated_country_code(location)
    if stated and stated != country_code(country):
        return False
    wide = not names_a_place(location) or (country == "France" and _career_job_is_france_wide(job))
    return wide and infer_job_work_mode(job) == "remote"


def _job_in_france_zone(job: dict[str, Any], profile: dict[str, Any], geo: dict[str, Any]) -> bool:
    if is_company_career_job(job) and _career_job_is_france_wide(job):
        return True
    fr_profile = sync_france_legacy_fields({**profile, "country": "France"}, geo)
    regions, departments = resolve_multi_geo_from_profile(fr_profile)
    codes = [dept["code"] for dept in departments]
    if not codes:
        codes = [code for region in regions for code, _name in get_departments(region)]
    location = str(job.get("location", ""))
    if not codes and not regions:
        return job_matches_country(job, "France")
    return in_french_zone(location, codes, resolve_selected_cities(fr_profile))


def job_matches_geography(
    job: dict[str, Any],
    profile: dict[str, Any],
) -> bool:
    """Strict filter: selected countries + regions / departments / cities."""
    geo_map = merge_profile_geo(profile)
    location = str(job.get("location", ""))
    for country in profile_countries(profile):
        geo = geo_map.get(country, {})
        if country == "France":
            fits = _job_in_france_zone(job, profile, geo)
        else:
            fits = in_country_zone(location, country, geo)
            if not fits and not names_a_place(location):
                # « Germany » alone: the title may name the city.
                stated = stated_country_code(location)
                fits = stated in ("", country_code(country)) and in_country_zone(
                    str(job.get("title", "")), country, geo
                )
        if fits or _is_wanted_remote_job(job, profile, country):
            return True
    return False


# What the text of an offer says, for the last offers read. The key replaces the whole text.
_INFERRED_KEPT = 32_768
_inferred: dict[bytes, dict[str, Any]] = {}
_inferred_lock = threading.Lock()


def _enrich_filtered_job(job: dict[str, Any], country: str = "") -> dict[str, Any]:
    """The offer with what its text says. Read once: it comes back for each candidate with the same search."""
    content = repr((country, sorted((name, value) for name, value in job.items() if name[0] != "_")))
    key = hashlib.md5(content.encode("utf-8", "replace"), usedforsecurity=False).digest()
    added = _inferred.get(key)
    if added is None:
        read = _read_offer_text(job, country)
        added = {name: value for name, value in read.items() if name not in job or job[name] is not value}
        with _inferred_lock:
            if len(_inferred) >= _INFERRED_KEPT:
                _inferred.clear()
            _inferred[key] = added
    return {**job, **added}


def _read_offer_text(job: dict[str, Any], country: str) -> dict[str, Any]:
    enriched = dict(job)
    enriched["inferred_contract"] = infer_job_contract(job)
    enriched["inferred_experience"] = infer_job_experience_level(job)
    enriched["inferred_work_mode"] = infer_job_work_mode(job)
    enriched["inferred_salary_min"] = infer_job_salary_min(job, country)
    if str(job.get("listing_kind") or "") == "mission" or str(
        job.get("contract_type") or ""
    ).lower() == "freelance":
        tagged = tag_freelance_mission(enriched)
        enriched.update(tagged)
    return enriched


def _published_sort_key(job: dict[str, Any]) -> datetime:
    published = parse_job_published_at(job)
    if published is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    if published.tzinfo is None:
        return published.replace(tzinfo=timezone.utc)
    return published


def apply_strict_job_filters(
    jobs: list[dict[str, Any]],
    profile: dict[str, Any],
    cv_profile: dict[str, Any] | None = None,
    *,
    min_keep: int = 0,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Filter jobs by contract, geography, experience and publication date.

    ``min_keep`` is ignored: older offers are not backfilled to fake a depth
    target. The search loop must keep querying until enough *matching* offers
    exist (or providers are exhausted). An offer found on several sites is kept once.
    """
    from same_offer import group_same_offers

    _ = min_keep
    contracts = wanted_contracts(profile)
    freelance_only = is_freelance_mode(profile)
    experience_level = resolve_experience_level(profile, cv_profile)
    max_age_days = normalize_job_max_age_days(profile.get("job_max_age_days"))
    work_mode = normalize_work_mode(profile.get("work_mode"))
    salary_min = normalize_salary_min(profile.get("salary_min"))
    # An offer that names no country is only known to be there when there is one choice.
    searched = profile_countries(profile)
    salary_country = searched[0] if len(searched) == 1 else ""
    daily_rate = int(profile.get("daily_rate") or 0)

    filtered: list[dict[str, Any]] = []
    stats = {
        "total": len(jobs),
        "rejected_contract": 0,
        "rejected_geo": 0,
        "rejected_experience": 0,
        "rejected_publication_age": 0,
        "rejected_work_mode": 0,
        "rejected_salary": 0,
        "rejected_budget": 0,
        "kept": 0,
        "kept_strict": 0,
        "backfilled_older": 0,
        "duplicates": 0,
        "experience_level": experience_level,
        "job_max_age_days": max_age_days,
    }

    for job in jobs:
        contract = infer_job_contract(job)
        # An offer that names no contract stays.
        if contract and contract not in contracts:
            stats["rejected_contract"] += 1
            continue
        if not job_matches_geography(job, profile):
            stats["rejected_geo"] += 1
            continue
        if not job_matches_experience_level(job, experience_level):
            stats["rejected_experience"] += 1
            continue
        if not job_matches_work_mode(job, work_mode):
            stats["rejected_work_mode"] += 1
            continue
        freelance = freelance_only or contract == "Freelance"
        if freelance:
            if not job_matches_budget(job, daily_rate):
                stats["rejected_budget"] += 1
                continue
        elif not job_matches_salary(job, salary_min, salary_country):
            stats["rejected_salary"] += 1
            continue
        if not job_matches_publication_age(job, max_age_days):
            stats["rejected_publication_age"] += 1
            continue
        kept_job = dict(job)
        if freelance or str(job.get("listing_kind") or "") == "mission":
            kept_job = tag_freelance_mission(kept_job)
        filtered.append(_enrich_filtered_job(kept_job, salary_country))

    found = len(filtered)
    # After the filters: the copy left must be one that suits the candidate.
    filtered = group_same_offers(filtered)
    stats["duplicates"] = found - len(filtered)
    stats["kept_strict"] = len(filtered)
    stats["kept"] = len(filtered)
    return filtered, stats


def profile_ready_for_matching(profile: dict[str, Any]) -> tuple[bool, str]:
    """Check whether user profile has mandatory matching fields."""
    from i18n import t

    if not str(profile.get("target_job_title", "")).strip():
        return False, t("matching.missing_job_title")
    if not str(profile.get("contract_type", "")).strip():
        return False, t("matching.missing_contract")
    countries = profile_countries(profile)
    if not countries:
        return False, t("matching.missing_countries")
    geo_map = merge_profile_geo(profile)
    return validate_profile_countries_geo(countries, geo_map)
