"""Job search providers: Adzuna, SerpApi, Welcome to the Jungle, Jooble, etc."""

from __future__ import annotations

import html
import ipaddress
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
from datetime import date
from functools import lru_cache, partial
from typing import Any, Callable
from urllib.parse import urlparse

import requests

from company_boards import (
    GREENHOUSE_BOARDS,
    LEVER_BOARDS,
    SMARTRECRUITERS_BOARDS,
    direct_board_companies,
)
import public_job_services
from observability import get_logger
from priority_employers import (
    career_company_names,
    career_hosts,
    greenhouse_tokens,
    lever_slugs,
    normalize_employer_country,
    smartrecruiters_companies,
)
from freelance_platforms import (
    enrich_query_for_freelance,
    platforms_for_countries,
    tag_freelance_mission,
)

_logger = get_logger(__name__)

JOB_PROVIDER_ADZUNA = "adzuna"
JOB_PROVIDER_SERPAPI = "serpapi"
JOB_PROVIDER_WTTJ = "wttj"
JOB_PROVIDER_JOOBLE = "jooble"
JOB_PROVIDER_OPTIONCARRIERE = "optioncarriere"
JOB_PROVIDER_INDEED = "indeed"
JOB_PROVIDER_LINKEDIN = "linkedin"
JOB_PROVIDER_GLASSDOOR = "glassdoor"
JOB_PROVIDER_JOBTEASER = "jobteaser"
JOB_PROVIDER_HELLOWORK = "hellowork"
JOB_PROVIDER_MONSTER = "monster"
JOB_PROVIDER_TALENT = "talent"
JOB_PROVIDER_CAREER_SITES = "career_sites"
JOB_PROVIDER_FRANCE_TRAVAIL = "france_travail"
JOB_PROVIDER_PUBLIC_SERVICES = "public_services"
JOB_PROVIDER_FREELANCE = "freelance"
JOB_PROVIDER_ALL = "all"

JOB_PROVIDER_LABELS: dict[str, str] = {
    JOB_PROVIDER_ALL: "Tous les moteurs (fusion)",
    JOB_PROVIDER_ADZUNA: "Adzuna (gratuit)",
    JOB_PROVIDER_WTTJ: "Welcome to the Jungle (prioritaire)",
    JOB_PROVIDER_CAREER_SITES: "Sites carrière entreprises (en premier)",
    JOB_PROVIDER_JOBTEASER: "JobTeaser — étudiants / alternance (Apify)",
    JOB_PROVIDER_HELLOWORK: "HelloWork — pages entreprises + offres (Apify / SerpApi)",
    JOB_PROVIDER_JOOBLE: "Jooble",
    JOB_PROVIDER_OPTIONCARRIERE: "OptionCarriere / Careerjet",
    JOB_PROVIDER_INDEED: "Indeed — offres & pages entreprises (SerpApi)",
    JOB_PROVIDER_LINKEDIN: "LinkedIn Jobs — offres & entreprises (SerpApi)",
    JOB_PROVIDER_GLASSDOOR: "Glassdoor — entreprises, avis & offres (SerpApi)",
    JOB_PROVIDER_MONSTER: "Monster — entreprises & offres (Apify / SerpApi)",
    JOB_PROVIDER_TALENT: "Talent.com — entreprises & offres (Apify / SerpApi)",
    JOB_PROVIDER_FRANCE_TRAVAIL: "France Travail (Pôle Emploi)",
    JOB_PROVIDER_PUBLIC_SERVICES: "Services publics de l'emploi (Belgique, Suède)",
    JOB_PROVIDER_FREELANCE: "Freelance.com — missions",
    JOB_PROVIDER_SERPAPI: "Google Jobs / SerpApi (agrégateur)",
}

# Engines that spend one SerpAPI search per HTTP call.
SERPAPI_METERED_PROVIDERS = frozenset(
    {
        JOB_PROVIDER_INDEED,
        JOB_PROVIDER_LINKEDIN,
        JOB_PROVIDER_GLASSDOOR,
        JOB_PROVIDER_FRANCE_TRAVAIL,
        JOB_PROVIDER_FREELANCE,
        JOB_PROVIDER_SERPAPI,
    }
)


def provider_uses_serpapi(provider: str) -> bool:
    """True when this engine bills a SerpAPI search for every query."""
    return str(provider or "").strip().lower() in SERPAPI_METERED_PROVIDERS


JOB_PROVIDER_SIDEBAR_ORDER = (
    JOB_PROVIDER_ALL,
    JOB_PROVIDER_CAREER_SITES,
    JOB_PROVIDER_WTTJ,
    JOB_PROVIDER_ADZUNA,
    JOB_PROVIDER_JOBTEASER,
    JOB_PROVIDER_HELLOWORK,
    JOB_PROVIDER_JOOBLE,
    JOB_PROVIDER_OPTIONCARRIERE,
    JOB_PROVIDER_INDEED,
    JOB_PROVIDER_LINKEDIN,
    JOB_PROVIDER_GLASSDOOR,
    JOB_PROVIDER_MONSTER,
    JOB_PROVIDER_TALENT,
    JOB_PROVIDER_FRANCE_TRAVAIL,
    JOB_PROVIDER_PUBLIC_SERVICES,
    JOB_PROVIDER_FREELANCE,
    JOB_PROVIDER_SERPAPI,
)

JOB_PROVIDER_CHOICES = tuple(
    key for key in JOB_PROVIDER_SIDEBAR_ORDER if key != JOB_PROVIDER_ALL
)


def parse_job_providers(value: str | None) -> list[str]:
    """Split a stored provider value into one or more engine keys."""
    raw = str(value or "").strip().lower()
    if not raw:
        return [JOB_PROVIDER_ALL]
    parts: list[str] = []
    for item in raw.replace(";", ",").split(","):
        key = item.strip()
        if not key:
            continue
        if key == JOB_PROVIDER_ALL:
            return [JOB_PROVIDER_ALL]
        if key in JOB_PROVIDER_CHOICES and key not in parts:
            parts.append(key)
    if not parts:
        return [JOB_PROVIDER_ALL]
    return [key for key in JOB_PROVIDER_CHOICES if key in parts]


def encode_job_providers(providers: list[str] | tuple[str, ...] | None) -> str:
    """Store selected engines as a comma-separated string."""
    if not providers:
        return ""
    keys = parse_job_providers(",".join(providers))
    if keys == [JOB_PROVIDER_ALL] or keys == list(JOB_PROVIDER_CHOICES):
        return JOB_PROVIDER_ALL
    return ",".join(keys)


def uses_provider_fusion(provider: str | None) -> bool:
    keys = parse_job_providers(provider)
    return keys == [JOB_PROVIDER_ALL] or len(keys) > 1


def selected_job_providers(
    provider: str | None,
    *,
    available: list[str] | None = None,
    include_career: bool = True,
) -> list[str]:
    """Concrete engines to query for a stored selection."""
    keys = parse_job_providers(provider)
    allowed = list(JOB_PROVIDER_CHOICES)
    if available is not None:
        extra = {JOB_PROVIDER_CAREER_SITES, JOB_PROVIDER_WTTJ}
        allowed = [key for key in JOB_PROVIDER_CHOICES if key in set(available) | extra]
    if keys == [JOB_PROVIDER_ALL]:
        chosen = list(allowed)
    else:
        # An engine chosen earlier and since switched off: use the others.
        chosen = [key for key in keys if key in allowed] or list(allowed)
    if not include_career:
        chosen = [key for key in chosen if key != JOB_PROVIDER_CAREER_SITES]
    return chosen


CONNECTABLE_JOB_PROVIDERS = (
    JOB_PROVIDER_INDEED,
    JOB_PROVIDER_LINKEDIN,
    JOB_PROVIDER_HELLOWORK,
    JOB_PROVIDER_WTTJ,
    JOB_PROVIDER_JOBTEASER,
    JOB_PROVIDER_GLASSDOOR,
    JOB_PROVIDER_MONSTER,
    JOB_PROVIDER_TALENT,
    JOB_PROVIDER_JOOBLE,
    JOB_PROVIDER_OPTIONCARRIERE,
    JOB_PROVIDER_FRANCE_TRAVAIL,
    JOB_PROVIDER_FREELANCE,
)

JOB_BOARD_SHORT_NAMES: dict[str, str] = {
    JOB_PROVIDER_INDEED: "Indeed",
    JOB_PROVIDER_LINKEDIN: "LinkedIn",
    JOB_PROVIDER_HELLOWORK: "HelloWork",
    JOB_PROVIDER_WTTJ: "Welcome to the Jungle",
    JOB_PROVIDER_JOBTEASER: "JobTeaser",
    JOB_PROVIDER_GLASSDOOR: "Glassdoor",
    JOB_PROVIDER_MONSTER: "Monster",
    JOB_PROVIDER_TALENT: "Talent.com",
    JOB_PROVIDER_JOOBLE: "Jooble",
    JOB_PROVIDER_OPTIONCARRIERE: "OptionCarriere",
    JOB_PROVIDER_FRANCE_TRAVAIL: "France Travail",
    JOB_PROVIDER_FREELANCE: "Freelance.com",
}

JOB_BOARD_LOGIN_URLS: dict[str, str] = {
    JOB_PROVIDER_INDEED: "https://secure.indeed.com/auth",
    JOB_PROVIDER_LINKEDIN: "https://www.linkedin.com/login",
    JOB_PROVIDER_HELLOWORK: "https://www.hellowork.com/fr-fr/candidat/connexion.html",
    JOB_PROVIDER_WTTJ: "https://www.welcometothejungle.com/fr",
    JOB_PROVIDER_JOBTEASER: "https://www.jobteaser.com/fr/users/sign_in",
    JOB_PROVIDER_GLASSDOOR: "https://www.glassdoor.fr/index.htm",
    JOB_PROVIDER_MONSTER: "https://www.monster.fr/",
    JOB_PROVIDER_TALENT: "https://www.talent.com/login",
    JOB_PROVIDER_JOOBLE: "https://jooble.org/",
    JOB_PROVIDER_OPTIONCARRIERE: "https://www.optioncarriere.com/",
    JOB_PROVIDER_FRANCE_TRAVAIL: "https://candidat.francetravail.fr/espacepersonnel/",
    JOB_PROVIDER_FREELANCE: "https://www.freelance.com/",
}

JOB_BOARD_SIGNUP_URLS: dict[str, str] = {
    JOB_PROVIDER_INDEED: "https://secure.indeed.com/auth",
    JOB_PROVIDER_LINKEDIN: "https://www.linkedin.com/signup",
    JOB_PROVIDER_HELLOWORK: "https://www.hellowork.com/",
    JOB_PROVIDER_WTTJ: "https://www.welcometothejungle.com/",
    JOB_PROVIDER_JOBTEASER: "https://www.jobteaser.com/",
    JOB_PROVIDER_GLASSDOOR: "https://www.glassdoor.com/index.htm",
    JOB_PROVIDER_MONSTER: "https://www.monster.fr/",
    JOB_PROVIDER_TALENT: "https://www.talent.com/",
    JOB_PROVIDER_JOOBLE: "https://jooble.org/",
    JOB_PROVIDER_OPTIONCARRIERE: "https://www.optioncarriere.com/",
    JOB_PROVIDER_FRANCE_TRAVAIL: "https://www.francetravail.fr/",
    JOB_PROVIDER_FREELANCE: "https://www.freelance.com/",
}

_SOURCE_TO_PROVIDER: tuple[tuple[str, str], ...] = (
    ("linkedin", JOB_PROVIDER_LINKEDIN),
    ("indeed", JOB_PROVIDER_INDEED),
    ("hellowork", JOB_PROVIDER_HELLOWORK),
    ("hello work", JOB_PROVIDER_HELLOWORK),
    ("welcome to the jungle", JOB_PROVIDER_WTTJ),
    ("wttj", JOB_PROVIDER_WTTJ),
    ("jobteaser", JOB_PROVIDER_JOBTEASER),
    ("glassdoor", JOB_PROVIDER_GLASSDOOR),
    ("monster", JOB_PROVIDER_MONSTER),
    ("talent", JOB_PROVIDER_TALENT),
    ("jooble", JOB_PROVIDER_JOOBLE),
    ("optioncarriere", JOB_PROVIDER_OPTIONCARRIERE),
    ("option carrière", JOB_PROVIDER_OPTIONCARRIERE),
    ("careerjet", JOB_PROVIDER_OPTIONCARRIERE),
    ("adzuna", JOB_PROVIDER_ADZUNA),
    ("francetravail", JOB_PROVIDER_FRANCE_TRAVAIL),
    ("france travail", JOB_PROVIDER_FRANCE_TRAVAIL),
    ("pole-emploi", JOB_PROVIDER_FRANCE_TRAVAIL),
    ("pôle emploi", JOB_PROVIDER_FRANCE_TRAVAIL),
    ("freelance.com", JOB_PROVIDER_FREELANCE),
)


def job_board_display_name(provider: str) -> str:
    """Short site name for account-linking UI (brand names, not engine labels)."""
    return JOB_BOARD_SHORT_NAMES.get(provider, provider)


def job_board_signup_url(provider: str) -> str | None:
    """Public signup / login page for a job board."""
    return JOB_BOARD_SIGNUP_URLS.get(provider)


def job_board_access_url(provider: str) -> str | None:
    """Login or home page so the candidate can open the job board from their profile."""
    return JOB_BOARD_LOGIN_URLS.get(provider) or JOB_BOARD_SIGNUP_URLS.get(provider)


def provider_key_from_job_source(source: str) -> str | None:
    """Map a job listing source label to a connectable provider key."""
    raw = (source or "").strip().lower()
    if not raw:
        return None
    if raw in CONNECTABLE_JOB_PROVIDERS:
        return raw
    for needle, key in _SOURCE_TO_PROVIDER:
        if needle in raw and key in CONNECTABLE_JOB_PROVIDERS:
            return key
    return None

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Countries each engine can search, by ISO code. An engine is never asked about another
# country: it would answer with the offers of its default country.
ADZUNA_COUNTRIES = frozenset(
    "at au be br ca ch de es fr gb in it mx nl nz pl sg us za".split()
)

# Sites of Careerjet (list of its official API client).
CAREERJET_LOCALES: dict[str, str] = {
    "ae": "en_AE", "ar": "es_AR", "at": "de_AT", "au": "en_AU", "bd": "en_BD", "be": "fr_BE",
    "bo": "es_BO", "br": "pt_BR", "ca": "en_CA", "ch": "fr_CH", "cl": "es_CL", "cn": "zh_CN",
    "co": "es_CO", "cr": "es_CR", "cz": "cs_CZ", "de": "de_DE", "dk": "da_DK", "do": "es_DO",
    "ec": "es_EC", "es": "es_ES", "fi": "fi_FI", "fr": "fr_FR", "gb": "en_GB", "gt": "es_GT",
    "hk": "en_HK", "hu": "hu_HU", "ie": "en_IE", "in": "en_IN", "it": "it_IT", "jp": "ja_JP",
    "kr": "ko_KR", "kw": "en_KW", "lu": "fr_LU", "ma": "fr_MA", "mx": "es_MX", "my": "en_MY",
    "nl": "nl_NL", "no": "no_NO", "nz": "en_NZ", "om": "en_OM", "pa": "es_PA", "pe": "es_PE",
    "ph": "en_PH", "pk": "en_PK", "pl": "pl_PL", "pr": "es_PR", "pt": "pt_PT", "py": "es_PY",
    "qa": "en_QA", "ru": "ru_RU", "sa": "en_SA", "se": "sv_SE", "sg": "en_SG", "sk": "sk_SK",
    "tr": "tr_TR", "tw": "en_TW", "ua": "uk_UA", "us": "en_US", "uy": "es_UY", "ve": "es_VE",
    "vn": "en_VN", "za": "en_ZA",
}

JOOBLE_API_HOSTS: dict[str, str] = {
    "fr": "fr.jooble.org",
    "gb": "uk.jooble.org",
    "de": "de.jooble.org",
    "es": "es.jooble.org",
}

CAREERJET_CONTRACT_MAP: dict[str, str] = {
    "Alternance": "i",
    "Stage": "i",
    "CDI": "p",
    "CDD": "t",
    "Freelance": "c",
}

JOBTEASER_CONTRACT_MAP: dict[str, list[str]] = {
    "Alternance": ["alternating", "apprenticeship", "graduate_program"],
    "Stage": ["internship", "thesis"],
    "CDI": ["cdi"],
    "CDD": ["cdd"],
    "Freelance": ["freelance"],
}

APIFY_JOBTEASER_ACTOR = "shahidirfan~jobteaser-job-scraper"
APIFY_HELLOWORK_ACTOR = "crawlerbros~hellowork-jobs-scraper"
APIFY_MONSTER_ACTOR = "orgupdate~monster-jobs-scraper"
APIFY_TALENT_ACTOR = "crawlerbros~talent-com-jobs-scraper"
APIFY_SYNC_TIMEOUT_SEC = 130

HELLOWORK_CONTRACT_MAP: dict[str, list[str]] = {
    "Alternance": ["Alternance"],
    "Stage": ["Stage"],
    "CDI": ["CDI"],
    "CDD": ["CDD"],
    "Freelance": ["Intérim"],
}

MONSTER_JOB_TYPE_MAP: dict[str, str] = {
    "CDI": "FULLTIME",
    "CDD": "CONTRACTOR",
    "Stage": "INTERN",
    "Alternance": "INTERN",
    "Freelance": "CONTRACTOR",
}

MONSTER_COUNTRY_MAP: dict[str, str] = {
    "france": "france",
    "royaume-uni": "uk",
    "allemagne": "germany",
    "espagne": "spain",
    "italie": "italy",
    "belgique": "belgium",
    "suisse": "switzerland",
    "canada": "canada",
    "etats-unis": "usa",
}

TALENT_COUNTRY_CODES: dict[str, str] = {
    "france": "fr",
    "royaume-uni": "uk",
    "allemagne": "de",
    "espagne": "es",
    "italie": "it",
    "belgique": "be",
    "suisse": "ch",
    "canada": "ca",
    "etats-unis": "www",
}

# Public Algolia credentials embedded in WTTJ front-end (read-only search).
WTTJ_ALGOLIA_APP_ID = "CSEKHVMS53"
WTTJ_ALGOLIA_API_KEY = "4bd8f6215d0cc52b26430765769e65a0"
WTTJ_JOB_INDEXES = (
    "wk_cms_jobs_production",
    "wttj_jobs_production_fr",
    "wttj_jobs_production_en",
)
WTTJ_MAX_PAGES = 3
WTTJ_PAGE_HARD_CAP = 10
WTTJ_HITS_PER_PAGE = 50
WTTJ_MAX_JOBS = 150
WTTJ_COUNTRY_CODES: dict[str, str] = {
    "france": "FR",
    "belgique": "BE",
    "suisse": "CH",
    "allemagne": "DE",
    "espagne": "ES",
    "italie": "IT",
    "royaume-uni": "GB",
    "pays-bas": "NL",
    "luxembourg": "LU",
    "portugal": "PT",
    "canada": "CA",
    "etats-unis": "US",
}

WTTJ_CONTRACT_MAP: dict[str, str] = {
    "apprenticeship": "Alternance",
    "internship": "Stage",
    "full_time": "CDI",
    "temporary": "CDD",
    "freelance": "Freelance",
    "part_time": "CDI",
    "vie": "CDD",
    "graduate_program": "Alternance",
}

# Algolia facet values for profile contract filtering (OR within each group).
WTTJ_CONTRACT_FILTERS: dict[str, list[str]] = {
    "Alternance": ["apprenticeship", "graduate_program"],
    "Stage": ["internship"],
    "CDI": ["full_time", "part_time"],
    "CDD": ["temporary", "vie"],
    "Freelance": ["freelance"],
}


def merge_job_lists(job_lists: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Deduplicate jobs from multiple providers (by URL or title+company)."""
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for jobs in job_lists:
        for job in jobs:
            url = str(job.get("url", "")).strip()
            key = url.lower() if url else f"{job.get('title', '')}|{job.get('company', '')}".lower()
            if not key or key in seen:
                continue
            seen.add(key)
            merged.append(job)
    return merged


def _normalize_country_key(country: str) -> str:
    canonical = normalize_employer_country(country)
    label = canonical or (country or "").strip() or "france"
    folded = unicodedata.normalize("NFD", label.lower())
    folded = "".join(char for char in folded if unicodedata.category(char) != "Mn")
    folded = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")
    return folded or "france"


def country_code(country: str) -> str:
    """Two-letter ISO code of a country name, in lowercase; empty when it is unknown."""
    from world_geo import COUNTRY_NAME_TO_CODE, normalize_country_name

    for name in (country, normalize_employer_country(country)):
        if name and (code := COUNTRY_NAME_TO_CODE.get(normalize_country_name(name))):
            return code.lower()
    return ""


def known_country_codes(countries: list[str] | tuple[str, ...]) -> list[str]:
    """Codes of these countries, or none at all when one of them has no code."""
    codes = [country_code(country) for country in countries]
    return codes if all(codes) else []


def engine_covers_country(engine: str, country: str) -> bool:
    """False when an engine has no site for this country."""
    code = country_code(country)
    if engine == JOB_PROVIDER_ADZUNA:
        return code in ADZUNA_COUNTRIES
    if engine == JOB_PROVIDER_JOOBLE:
        return code in JOOBLE_API_HOSTS
    if engine == JOB_PROVIDER_OPTIONCARRIERE:
        return code in CAREERJET_LOCALES
    if engine in (JOB_PROVIDER_FRANCE_TRAVAIL, JOB_PROVIDER_HELLOWORK):
        return code == "fr"
    if engine == JOB_PROVIDER_PUBLIC_SERVICES:
        return code in public_job_services.COUNTRIES
    return True


def countries_with_few_offers(secrets: dict[str, str]) -> list[str]:
    """Countries where no general job site can be searched with the keys of this server."""
    from world_geo import COUNTRY_OPTIONS

    engines = configured_providers(secrets=secrets)
    if JOB_PROVIDER_SERPAPI in engines:
        return []
    general = [
        engine
        for engine in (
            JOB_PROVIDER_ADZUNA,
            JOB_PROVIDER_JOOBLE,
            JOB_PROVIDER_OPTIONCARRIERE,
            JOB_PROVIDER_FRANCE_TRAVAIL,
            JOB_PROVIDER_PUBLIC_SERVICES,
        )
        if engine in engines
    ]
    return [
        name
        for name in COUNTRY_OPTIONS
        # Welcome to the Jungle needs no key, and is mostly about France.
        if name != "France" and not any(engine_covers_country(engine, name) for engine in general)
    ]



def _standard_job(
    title: str,
    company: str,
    location: str,
    description: str,
    url: str,
    *,
    contract_type: str = "",
    source: str = "",
    published_at: str | int | float = "",
    company_url: str = "",
) -> dict[str, Any]:
    job: dict[str, Any] = {
        "title": title or "N/A",
        "company": company or "N/A",
        "location": location or "N/A",
        "description": description or "",
        "url": url or "",
        "contract_type": contract_type,
        "source": source,
    }
    if published_at not in ("", None):
        job["published_at"] = published_at
    if company_url:
        job["company_url"] = company_url
    return job


SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"
SERPAPI_TIMEOUT_SEC = 25
SERPAPI_MAX_ATTEMPTS = 2
SERPAPI_QUOTA_MARKERS = (
    "searches are exhausted",
    "run out of searches",
    "out of searches",
    "has run out of searches",
    "your account has run out",
    "monthly search limit",
    "search limit reached",
)

_serpapi_quota_lock = threading.Lock()
_serpapi_quota_exhausted = False


def serpapi_quota_exhausted() -> bool:
    """True after SerpAPI reports a monthly/search quota error in this process."""
    return _serpapi_quota_exhausted


def mark_serpapi_quota_exhausted() -> None:
    """Stop further SerpAPI HTTP calls for the rest of this analysis."""
    global _serpapi_quota_exhausted
    newly = False
    with _serpapi_quota_lock:
        newly = not _serpapi_quota_exhausted
        _serpapi_quota_exhausted = True
    if newly:
        try:
            from services.admin_events import record_search_quota

            record_search_quota()
        except Exception:  # noqa: BLE001
            pass


def reset_serpapi_quota_state() -> None:
    """Allow a new analysis (or test) to probe SerpAPI once more."""
    global _serpapi_quota_exhausted
    with _serpapi_quota_lock:
        _serpapi_quota_exhausted = False


def _serpapi_error_text(payload: dict[str, Any] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    chunks = [
        payload.get("error"),
        payload.get("error_message"),
        payload.get("message"),
    ]
    metadata = payload.get("search_metadata")
    if isinstance(metadata, dict):
        chunks.append(metadata.get("status"))
        chunks.append(metadata.get("error"))
    return " ".join(str(item) for item in chunks if item).lower()


def _serpapi_signals_quota_exhausted(
    payload: dict[str, Any] | None,
    status: int = 0,
) -> bool:
    try:
        code = int(status or 0)
    except (TypeError, ValueError):
        code = 0
    if code in {402, 429}:
        return True
    text = _serpapi_error_text(payload)
    return any(marker in text for marker in SERPAPI_QUOTA_MARKERS)


def _serpapi_country(country: str) -> dict[str, str]:
    """Google's country parameter, left out when the country is unknown."""
    code = country_code(country)
    return {"gl": code} if code else {}


def _serpapi_get(
    params: dict[str, Any],
    *,
    timeout: int = SERPAPI_TIMEOUT_SEC,
) -> dict[str, Any] | None:
    """GET SerpApi JSON. Timeouts and network errors return None after one retry.

    401/403 still raise so a bad key stays visible in connection tests.
    Quota / 429 trips a process-wide circuit breaker so later engines skip HTTP.
    Other HTTP errors return None so the rest of the analysis can continue.
    """
    if serpapi_quota_exhausted():
        return None
    for attempt in range(SERPAPI_MAX_ATTEMPTS):
        try:
            response = requests.get(SERPAPI_SEARCH_URL, params=params, timeout=timeout)
            try:
                status = int(getattr(response, "status_code", 0) or 0)
            except (TypeError, ValueError):
                status = 0
            if status in {401, 403}:
                response.raise_for_status()
            payload: dict[str, Any] | None = None
            try:
                data = response.json()
                payload = data if isinstance(data, dict) else None
            except (ValueError, TypeError):
                payload = None
            if _serpapi_signals_quota_exhausted(payload, status):
                mark_serpapi_quota_exhausted()
                return None
            if not getattr(response, "ok", False):
                return None
            return payload
        except requests.HTTPError:
            raise
        except (requests.RequestException, ValueError, TypeError):
            if attempt + 1 >= SERPAPI_MAX_ATTEMPTS:
                return None
    return None


def _wttj_algolia_headers() -> dict[str, str]:
    return {
        "x-algolia-application-id": WTTJ_ALGOLIA_APP_ID,
        "x-algolia-api-key": WTTJ_ALGOLIA_API_KEY,
        "Content-Type": "application/json",
        "Referer": "https://www.welcometothejungle.com/",
        "Origin": "https://www.welcometothejungle.com",
    }


def _wttj_text_field(value: Any) -> str:
    if not value:
        return ""
    if isinstance(value, list):
        return "\n".join(str(v) for v in value if v)
    return str(value).strip()


def _wttj_location(hit: dict[str, Any]) -> str:
    from world_geo import COUNTRY_CODE_TO_NAME

    offices = hit.get("offices") or []
    parts: list[str] = []
    if isinstance(offices, list):
        for office in offices:
            if not isinstance(office, dict):
                continue
            city = str(office.get("city", "")).strip()
            region = str(office.get("state", "") or office.get("region", "")).strip()
            country = str(office.get("country_code", "") or office.get("country", "")).strip()
            # In full: "CA" is also California, and the filters read country names.
            country = COUNTRY_CODE_TO_NAME.get(country.upper(), country)
            chunk = ", ".join(p for p in (city, region, country) if p)
            if chunk:
                parts.append(chunk)
    if parts:
        return " | ".join(parts[:2])
    return str(hit.get("office_string", "") or hit.get("location", "") or "").strip()


def _wttj_job_url(hit: dict[str, Any]) -> str:
    org = hit.get("organization") or {}
    org_slug = org.get("slug", "") if isinstance(org, dict) else ""
    job_slug = hit.get("slug") or hit.get("reference") or ""
    locale = "fr"
    if org_slug and job_slug:
        return f"https://www.welcometothejungle.com/{locale}/companies/{org_slug}/jobs/{job_slug}"
    return str(hit.get("url", "") or hit.get("link", "")).strip()


def _wttj_contract_facet_filters(contract_type: str) -> list[list[str]] | None:
    """Build Algolia OR facet filter for WTTJ contract types."""
    values = WTTJ_CONTRACT_FILTERS.get(contract_type.strip())
    if not values:
        return None
    return [[f"contract_type:{value}" for value in values]]


def _wttj_hit_to_job(hit: dict[str, Any]) -> dict[str, Any]:
    org = hit.get("organization") or {}
    company = org.get("name", "N/A") if isinstance(org, dict) else "N/A"
    description_parts = [
        _wttj_text_field(hit.get("summary")),
        _wttj_text_field(hit.get("profile")),
        _wttj_text_field(hit.get("key_missions")),
    ]
    benefits = hit.get("benefits")
    if isinstance(benefits, list) and benefits:
        description_parts.append(
            "Avantages : " + ", ".join(str(item) for item in benefits[:10] if item)
        )
    sectors = hit.get("sectors")
    if isinstance(sectors, list) and sectors:
        description_parts.append(
            "Secteurs : " + ", ".join(str(item) for item in sectors[:8] if item)
        )
    experience = str(hit.get("experience_level_minimum", "")).strip()
    if experience:
        description_parts.append(f"Expérience minimum : {experience}")
    description = "\n\n".join(part for part in description_parts if part)
    raw_contract = str(hit.get("contract_type", "") or hit.get("contract_type_en", "")).strip().lower()
    published = (
        hit.get("published_at")
        or hit.get("published_at_date")
        or hit.get("created_at")
        or hit.get("updated_at")
        or ""
    )
    company_url = ""
    if isinstance(org, dict):
        company_url = str(
            org.get("website_url") or org.get("website") or org.get("url") or ""
        ).strip()
    return {
        "title": hit.get("name", "N/A"),
        "company": company,
        "location": _wttj_location(hit),
        "description": description,
        "url": _wttj_job_url(hit),
        "contract_type": raw_contract,
        "source": "Welcome to the Jungle",
        "published_at": published,
        **({"company_url": company_url} if company_url else {}),
    }


def _wttj_country_code(country: str) -> str:
    return WTTJ_COUNTRY_CODES.get(_normalize_country_key(country), "")


def _wttj_optional_filters(location: str = "", country: str = "") -> list[str]:
    """Boost matching offices without dropping jobs from other cities."""
    filters: list[str] = []
    code = _wttj_country_code(country)
    if code:
        filters.append(f"offices.country_code:{code}")
    city = (location or "").split(",")[0].strip()
    lowered = city.lower()
    if city and lowered not in {"", "france", "europe", "remote", "télétravail", "teletravail"}:
        if lowered not in WTTJ_COUNTRY_CODES:
            filters.append(f"offices.city:{city}")
    return filters


def search_jobs_wttj(
    query: str,
    contract_type: str = "",
    max_pages: int = WTTJ_MAX_PAGES,
    hits_per_page: int = WTTJ_HITS_PER_PAGE,
    location: str = "",
    country: str = "",
) -> list[dict[str, Any]]:
    """Search Welcome to the Jungle via their public Algolia job indexes."""
    cleaned_query = query.strip()
    if not cleaned_query:
        return []

    jobs: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    facet_filters = _wttj_contract_facet_filters(contract_type)
    optional_filters = _wttj_optional_filters(location, country)
    page_cap = max(1, min(int(max_pages), WTTJ_PAGE_HARD_CAP))
    per_page = max(1, min(int(hits_per_page), 100))

    for index_name in WTTJ_JOB_INDEXES:
        url = (
            f"https://{WTTJ_ALGOLIA_APP_ID.lower()}-dsn.algolia.net"
            f"/1/indexes/{index_name}/query"
        )
        use_optional = bool(optional_filters)
        page = 0
        while page < page_cap and len(jobs) < WTTJ_MAX_JOBS:
            payload: dict[str, Any] = {
                "query": cleaned_query,
                "hitsPerPage": per_page,
                "page": page,
            }
            if facet_filters:
                payload["facetFilters"] = facet_filters
            if use_optional:
                payload["optionalFilters"] = optional_filters
            try:
                response = requests.post(
                    url,
                    json=payload,
                    headers=_wttj_algolia_headers(),
                    timeout=25,
                )
            except (requests.RequestException, ValueError, TypeError):
                break
            if not response.ok and use_optional and page == 0:
                use_optional = False
                continue
            if not response.ok:
                break
            try:
                data = response.json()
            except ValueError:
                break
            hits = data.get("hits", [])
            if not hits:
                break
            for hit in hits:
                job = _wttj_hit_to_job(hit)
                job_url = job.get("url", "")
                if job_url and job_url in seen_urls:
                    continue
                if job_url:
                    seen_urls.add(job_url)
                jobs.append(job)
                if len(jobs) >= WTTJ_MAX_JOBS:
                    break
            nb_pages = int(data.get("nbPages") or 0)
            if len(hits) < per_page:
                break
            if nb_pages and page + 1 >= nb_pages:
                break
            page += 1

        if len(jobs) >= WTTJ_MAX_JOBS:
            break

    return jobs


def test_wttj_connection(query: str = "alternance") -> tuple[bool, str]:
    """Quick connectivity check for Welcome to the Jungle search."""
    try:
        jobs = search_jobs_wttj(query, max_pages=1, hits_per_page=3)
    except Exception as exc:  # noqa: BLE001 — surfaced to UI
        return False, f"Erreur WTTJ : {exc}"
    if jobs:
        return True, f"Connexion OK — {len(jobs)} offre(s) test pour « {query} »."
    return False, "Aucun résultat WTTJ (index ou requête indisponible)."


def search_jobs_jooble(
    query: str,
    location: str,
    country: str,
    api_key: str,
    max_pages: int = 2,
    results_per_page: int = 30,
) -> list[dict[str, Any]]:
    """Search Jooble REST API (free key from fr.jooble.org/api/about)."""
    cleaned_query = query.strip()
    if not cleaned_query or not api_key.strip():
        return []

    host = JOOBLE_API_HOSTS.get(country_code(country))
    if not host:
        return []
    url = f"https://{host}/api/{api_key.strip()}"
    loc = location.strip() or country.strip() or "France"
    jobs: list[dict[str, Any]] = []

    for page in range(1, max_pages + 1):
        try:
            response = requests.post(
                url,
                json={
                    "keywords": cleaned_query,
                    "location": loc,
                    "page": str(page),
                    "ResultOnPage": results_per_page,
                    "companysearch": False,
                },
                headers={"Content-Type": "application/json"},
                timeout=30,
            )
            if not response.ok:
                break
            payload = response.json()
            batch = payload.get("jobs") or []
            if not batch:
                break
            for item in batch:
                salary = str(item.get("salary", "")).strip()
                snippet = str(item.get("snippet", "")).strip()
                description = snippet
                if salary:
                    description = f"{description}\n\nSalaire : {salary}".strip()
                jobs.append(
                    _standard_job(
                        str(item.get("title", "")),
                        str(item.get("company", "")),
                        str(item.get("location", "")),
                        description,
                        str(item.get("link", "")),
                        contract_type=str(item.get("type", "")),
                        source="Jooble",
                        published_at=item.get("updated") or item.get("pubDate") or item.get("date", ""),
                    )
                )
            if len(batch) < results_per_page:
                break
        except (requests.RequestException, ValueError, TypeError):
            break
    return jobs


def is_public_routable_ip(ip: str) -> bool:
    """True when IP is a usable public address for Careerjet user_ip."""
    try:
        return ipaddress.ip_address(str(ip).strip()).is_global
    except ValueError:
        return False


def normalize_careerjet_referer(referer: str) -> str:
    """Ensure referer ends with / as required by Careerjet examples."""
    cleaned = str(referer or "").strip()
    if not cleaned:
        return "https://localhost/"
    if not cleaned.endswith("/"):
        cleaned += "/"
    return cleaned


def _fetch_public_ip() -> str:
    """Best-effort public IP (server egress) for Careerjet when client IP unavailable."""
    try:
        response = requests.get("https://api.ipify.org?format=json", timeout=5)
        if response.ok:
            ip = str(response.json().get("ip", "")).strip()
            if ip:
                return ip
    except (requests.RequestException, ValueError, TypeError):
        pass
    return ""


def resolve_careerjet_user_ip(configured_ip: str = "", client_ip: str = "") -> str:
    """Pick a Careerjet-compatible user_ip (public visitor IP preferred)."""
    for candidate in (client_ip, configured_ip):
        cleaned = str(candidate or "").strip()
        if cleaned and is_public_routable_ip(cleaned):
            return cleaned
    public_ip = _fetch_public_ip()
    if public_ip and is_public_routable_ip(public_ip):
        return public_ip
    return configured_ip.strip() or public_ip or "127.0.0.1"


def _extract_blocked_server_ip(error_message: str) -> str:
    match = re.search(
        r"Unauthorized access from IP\s+([0-9a-fA-F:.]+)",
        error_message or "",
    )
    return match.group(1) if match else ""


def _careerjet_failure_hint(
    error: str,
    *,
    user_ip: str,
    referer: str,
    client_ip_raw: str = "",
    server_ip: str = "",
) -> str:
    blocked_ip = _extract_blocked_server_ip(error) or server_ip
    lines = [
        f"Paramètre **user_ip** envoyé : `{user_ip}`",
        f"Referer : `{referer}`",
    ]
    if client_ip_raw and client_ip_raw != user_ip:
        lines.append(
            f"IP visiteur brute ignorée (réseau privé) : `{client_ip_raw}`"
        )
    if blocked_ip:
        lines.append(
            f"IP **serveur** refusée par Careerjet : `{blocked_ip}` "
            "(c'est l'adresse de sortie du serveur, pas votre PC)."
        )
    lines.extend(
        [
            "",
            "**À faire sur [optioncarriere.com/partners/api](https://www.optioncarriere.com/partners/api) :**",
            f"1. Autoriser / whitelister l'IP serveur `{blocked_ip or server_ip or '?'}`",
            f"2. Vérifier que le referer enregistré = `{referer}` (URL exacte de l'appli)",
            "3. Dans le fichier .env : `CAREERJET_REFERER=https://votre-domaine.fr/`",
            "",
            "Note : si l'IP du serveur change, mettez-la à jour chez Careerjet.",
        ]
    )
    return "\n".join(lines)


def _careerjet_request(
    api_key: str,
    params: dict[str, Any],
    referer: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Call Careerjet v4 and return (payload, error_message)."""
    try:
        response = requests.get(
            "https://search.api.careerjet.net/v4/query",
            params=params,
            auth=(api_key.strip(), ""),
            headers={"Content-Type": "application/json", "Referer": referer.strip()},
            timeout=30,
        )
    except requests.RequestException as exc:
        return None, f"Réseau Careerjet : {exc}"

    body_preview = (response.text or "")[:240].strip()
    if not response.ok:
        return None, f"HTTP {response.status_code} — {body_preview or 'réponse vide'}"

    try:
        payload = response.json()
    except ValueError:
        return None, f"Réponse JSON invalide — {body_preview}"

    if isinstance(payload, dict) and str(payload.get("type", "")).upper() == "ERROR":
        return None, str(payload.get("error") or payload.get("message") or body_preview)

    return payload, None


def search_jobs_optioncarriere(
    query: str,
    location: str,
    country: str,
    api_key: str,
    user_ip: str = "127.0.0.1",
    referer: str = "https://localhost/",
    contract_type: str = "",
    page_size: int = 30,
    max_pages: int = 2,
) -> list[dict[str, Any]]:
    """Search OptionCarriere via Careerjet v4 API."""
    cleaned_query = query.strip()
    if not cleaned_query or not api_key.strip():
        return []

    jobs: list[dict[str, Any]] = []
    locale_code = CAREERJET_LOCALES.get(country_code(country))
    if not locale_code:
        return []
    careerjet_contract = CAREERJET_CONTRACT_MAP.get(contract_type.strip(), "")
    effective_ip = resolve_careerjet_user_ip(user_ip)
    effective_referer = normalize_careerjet_referer(referer)

    for page in range(1, max_pages + 1):
        params: dict[str, Any] = {
            "locale_code": locale_code,
            "keywords": cleaned_query,
            "location": location.strip(),
            "page": page,
            "page_size": page_size,
            "user_ip": effective_ip,
            "user_agent": DEFAULT_USER_AGENT,
        }
        if careerjet_contract:
            params["contract_type"] = careerjet_contract

        payload, _error = _careerjet_request(api_key, params, effective_referer)
        if payload is None:
            break
        batch = payload.get("jobs") or []
        if not batch:
            break
        for item in batch:
            salary = str(item.get("salary", "")).strip()
            description = str(item.get("description", "")).strip()
            if salary and salary not in description:
                description = f"{description}\n\nSalaire : {salary}".strip()
            jobs.append(
                _standard_job(
                    str(item.get("title", "")),
                    str(item.get("company", "")),
                    str(item.get("locations", "")),
                    description,
                    str(item.get("url", "")),
                    source="OptionCarriere",
                    published_at=item.get("date", ""),
                )
            )
        if page >= int(payload.get("pages") or 1):
            break
    return jobs


def probe_optioncarriere_connection(
    api_key: str,
    *,
    user_ip: str = "",
    referer: str = "https://localhost/",
    client_ip: str = "",
    query: str = "alternance",
) -> tuple[bool, str]:
    """Test Careerjet with explicit diagnostics (IP, referer, HTTP body)."""
    if not api_key.strip():
        return (
            False,
            "CAREERJET_API_KEY manquante — inscrivez-vous sur optioncarriere.com/partners/api",
        )

    effective_ip = resolve_careerjet_user_ip(user_ip, client_ip=client_ip)
    effective_referer = normalize_careerjet_referer(referer)
    server_ip = _fetch_public_ip()
    params = {
        "locale_code": "fr_FR",
        "keywords": query.strip() or "alternance",
        "location": "",
        "page": 1,
        "page_size": 3,
        "user_ip": effective_ip,
        "user_agent": DEFAULT_USER_AGENT,
    }
    payload, error = _careerjet_request(api_key, params, effective_referer)
    if error:
        hint = _careerjet_failure_hint(
            error,
            user_ip=effective_ip,
            referer=effective_referer,
            client_ip_raw=client_ip,
            server_ip=server_ip,
        )
        return False, f"Careerjet : {error}\n\n{hint}"

    batch = (payload or {}).get("jobs") or []
    if batch:
        return True, (
            f"OptionCarriere OK — {len(batch)} offre(s) test pour « {query} » "
            f"(IP `{effective_ip}`)."
        )
    return (
        False,
        "Careerjet a répondu sans offres pour « alternance ». "
        f"Vérifiez la clé et le referer `{effective_referer}`."
    )


def _parse_serpapi_google_jobs(data: dict[str, Any], source_label: str) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    for item in data.get("jobs_results") or []:
        apply_options = item.get("apply_options") or []
        apply_url = apply_options[0].get("link", "") if apply_options else ""
        via = str(item.get("via", "")).strip()
        extensions = item.get("detected_extensions") or {}
        jobs.append(
            _standard_job(
                str(item.get("title", "")),
                str(item.get("company_name", "")),
                str(item.get("location", "")),
                str(item.get("description", "")),
                apply_url or str(item.get("share_link", "")),
                contract_type=str(extensions.get("schedule_type", "")),
                source=f"{source_label} ({via})" if via else source_label,
                published_at=extensions.get("posted_at") or item.get("date", ""),
            )
        )
    return jobs


CAREER_SITE_SOURCE_LABEL = "Site carrière entreprise"

CAREER_ATS_HOSTS: tuple[str, ...] = (
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "jobs.lever.co",
    "myworkdayjobs.com",
    "jobs.ashbyhq.com",
    "jobs.smartrecruiters.com",
    "apply.workable.com",
    "jobs.personio.de",
    "successfactors.eu",
    "icims.com",
)

ATS_HOST_FRAGMENTS: tuple[str, ...] = (
    "greenhouse.io",
    "lever.co",
    "myworkdayjobs.com",
    "ashbyhq.com",
    "smartrecruiters.com",
    "workable.com",
    "personio.",
    "recruitee.com",
    "welcomekit.co",
    "jobvite.com",
    "icims.com",
    "successfactors.com",
    "successfactors.eu",
    "taleo.net",
    "bamboohr.com",
    "teamtailor.com",
    "join.com",
    "oraclecloud.com",
    "phenom.com",
)

_LEGACY_COMPANY_CAREER_HOSTS: tuple[str, ...] = (
    "careers.loreal.com",
    "jobs.airfrance.com",
    "careers.accor.com",
)

COMPANY_CAREER_HOSTS: tuple[str, ...] = tuple(
    dict.fromkeys((*career_hosts(), *_LEGACY_COMPANY_CAREER_HOSTS))
)

_LEGACY_CAREER_COMPANY_NAMES: dict[str, str] = {
    "careers.loreal.com": "L'Oréal",
    "jobs.airfrance.com": "Air France",
    "careers.accor.com": "Accor",
}

COMPANY_CAREER_COMPANY_NAMES: dict[str, str] = {
    **_LEGACY_CAREER_COMPANY_NAMES,
    **career_company_names(),
}

# Public boards (Greenhouse / Lever / SmartRecruiters) queried directly, so
# career-site search still runs when SerpApi is missing.
GREENHOUSE_BOARD_TOKENS: tuple[tuple[str, str], ...] = tuple(
    dict.fromkeys((*greenhouse_tokens(), *GREENHOUSE_BOARDS))
)
LEVER_COMPANY_SLUGS: tuple[tuple[str, str], ...] = tuple(
    dict.fromkeys((*lever_slugs(), *LEVER_BOARDS))
)
SMARTRECRUITERS_COMPANIES: tuple[tuple[str, str], ...] = tuple(
    dict.fromkeys((*smartrecruiters_companies(), *SMARTRECRUITERS_BOARDS))
)

DIRECT_ATS_MAX_WORKERS = 16
DIRECT_ATS_PER_BOARD = 8
# Greenhouse and SmartRecruiters lists have no job text: one more request per offer.
DIRECT_ATS_DETAILS_CAP = 60
CAREER_GOOGLE_QUERY_CAP = 3
CAREER_GOOGLE_RESULTS_PER_QUERY = 20
# A board slower than this is left out of the search; its offers are kept for the next one.
DIRECT_ATS_WAIT_SEC = 6.0
DIRECT_ATS_DETAILS_WAIT_SEC = 5.0
BOARD_CACHE_SEC = 30 * 60
# Google ignores the words of a query after the 32nd.
GOOGLE_QUERY_MAX_WORDS = 32

JOB_BOARD_EXCLUSION_HOSTS: tuple[str, ...] = (
    "indeed.com",
    "indeed.fr",
    "linkedin.com",
    "welcometothejungle.com",
    "hellowork.com",
    "hellowork.fr",
    "glassdoor.com",
    "glassdoor.fr",
    "monster.fr",
    "monster.com",
    "adzuna.fr",
    "adzuna.com",
    "jooble.org",
    "optioncarriere.com",
    "jobteaser.com",
    "talent.com",
    "francetravail.fr",
    "pole-emploi.fr",
    "apec.fr",
    "cadremploi.fr",
    "keljob.com",
    "meteojob.com",
    "simplyhired.com",
    "ziprecruiter.com",
    "google.com",
    "youtube.com",
)

_CAREER_PATH_HINTS = (
    "/job",
    "/jobs/",
    "/emploi",
    "/offre",
    "/career",
    "/carriere",
    "/opening",
    "/position",
    "/vacanc",
    "/recruit",
    "/recrutement",
    "/nous-rejoindre",
    "/posting",
    "gh_jid",
    "/j/",
)

_CAREERS_HOME_RE = re.compile(
    r"^/(?:[a-z]{2}(?:-[A-Za-z]{2})?/)?(?:careers|carriere[s]?|jobs|emploi[s]?|"
    r"join(?:-us)?|we-are-hiring)(?:/)?$",
    re.I,
)

_JOB_TITLE_SPLIT_RE = re.compile(r"\s+[|\u2013\u2014]\s+")


def _host_from_url(url: str) -> str:
    try:
        host = (urlparse(url).netloc or "").lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _host_matches(host: str, needle: str) -> bool:
    needle = needle.lower().lstrip(".")
    return host == needle or host.endswith("." + needle)


def is_job_board_career_url(url: str) -> bool:
    """True when the URL belongs to a public job board rather than a company ATS."""
    host = _host_from_url(url)
    if not host:
        return True
    return any(_host_matches(host, board) for board in JOB_BOARD_EXCLUSION_HOSTS)


def is_company_ats_host(url: str) -> bool:
    host = _host_from_url(url)
    return bool(host) and any(fragment in host for fragment in ATS_HOST_FRAGMENTS)


def is_known_company_career_host(url: str) -> bool:
    host = _host_from_url(url)
    if not host:
        return False
    return any(_host_matches(host, known) for known in COMPANY_CAREER_HOSTS)


def company_from_career_url(url: str, fallback: str = "") -> str:
    """Best-effort company name from a Greenhouse / Lever / Workday / … URL."""
    host = _host_from_url(url)
    for known_host, name in COMPANY_CAREER_COMPANY_NAMES.items():
        if _host_matches(host, known_host):
            return name
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]

    if "greenhouse.io" in host and parts:
        return parts[0].replace("-", " ").title()
    if "lever.co" in host and parts:
        return parts[0].replace("-", " ").title()
    if "ashbyhq.com" in host and parts:
        return parts[0].replace("-", " ").title()
    if "smartrecruiters.com" in host and parts:
        return parts[0].replace("-", " ").title()
    if "workable.com" in host and parts:
        return parts[0].replace("-", " ").title()
    if "myworkdayjobs.com" in host:
        sub = host.split(".")[0]
        if sub and not re.fullmatch(r"wd\d+", sub):
            return sub.replace("-", " ").title()
    if "personio." in host:
        sub = host.split(".")[0]
        if sub not in {"jobs", "www"}:
            return sub.replace("-", " ").title()
        if parts:
            return parts[0].replace("-", " ").title()

    labels = host.split(".")
    if labels and labels[0] in {"careers", "jobs", "emploi", "career", "recruiting", "apply"}:
        if len(labels) >= 3:
            return labels[1].replace("-", " ").title()
    elif labels and labels[0] not in {"www"}:
        return labels[0].replace("-", " ").title()
    return (fallback or "").strip()


def _clean_career_job_title(title: str) -> str:
    text = re.sub(r"\s+", " ", (title or "").strip())
    text = _JOB_TITLE_SPLIT_RE.split(text, maxsplit=1)[0].strip()
    lowered = text.lower()
    for suffix in (" at ", " chez "):
        idx = lowered.rfind(suffix)
        if idx > 8:
            text = text[:idx].strip()
            break
    return text[:200]


def _is_career_homepage(url: str) -> bool:
    try:
        path = urlparse(url).path or "/"
    except ValueError:
        return False
    return bool(_CAREERS_HOME_RE.match(path))


def _looks_like_job_listing(title: str, url: str, snippet: str) -> bool:
    try:
        path = urlparse(url).path or "/"
    except ValueError:
        return False
    if path in {"", "/"}:
        return False
    if is_company_ats_host(url) or is_known_company_career_host(url):
        return not _is_career_homepage(url)
    lowered_url = url.lower()
    if any(hint in lowered_url for hint in _CAREER_PATH_HINTS):
        return not _is_career_homepage(url)
    blob = f"{title} {snippet}".lower()
    return any(token in blob for token in ("cdi", "cdd", "alternance", "stage", "hiring", "recrut"))


def _job_from_google_organic(
    item: dict[str, Any],
    *,
    country: str,
    source_label: str = CAREER_SITE_SOURCE_LABEL,
) -> dict[str, Any] | None:
    url = str(item.get("link") or item.get("url") or "").strip()
    title = _clean_career_job_title(str(item.get("title") or ""))
    snippet = str(item.get("snippet") or item.get("snippet_highlighted_words") or "")
    if isinstance(item.get("snippet_highlighted_words"), list):
        snippet = str(item.get("snippet") or "")
    if not url or not title or not url.startswith("http"):
        return None
    if is_job_board_career_url(url):
        return None
    if not _looks_like_job_listing(title, url, snippet):
        return None
    fallback_company = str(item.get("source") or "").strip()
    company = company_from_career_url(url, fallback_company) or fallback_company or "N/A"
    from offer_places import place_in_text

    return _standard_job(
        title,
        company,
        # Never the place searched: Google also returns offers from elsewhere.
        place_in_text(title, snippet, country) or "N/A",
        snippet,
        url,
        source=source_label,
        published_at=item.get("date") or "",
    )


def _search_countries(countries: list[str] | tuple[str, ...] | None, country: str) -> list[str]:
    wanted: list[str] = []
    for item in list(countries or []) or [country or "France"]:
        name = normalize_employer_country(item) or str(item or "").strip()
        if name and name not in wanted:
            wanted.append(name)
    return wanted or ["France"]


def _site_queries(prefix: str, hosts: list[str]) -> list[str]:
    """``prefix (site:a OR site:b …)`` queries that Google reads to the end."""
    # n hosts and the n - 1 OR between them.
    per_query = max(1, (GOOGLE_QUERY_MAX_WORDS - len(prefix.split()) + 1) // 2)
    return [
        f"{prefix} ({' OR '.join(f'site:{host}' for host in hosts[start : start + per_query])})"
        for start in range(0, len(hosts), per_query)
    ]


def _career_site_google_queries(
    query: str,
    location: str,
    countries: list[str] | tuple[str, ...] | None = None,
    *,
    day: int | None = None,
) -> list[str]:
    """Recruiting software first, then the career sites of the known employers.

    Only the first queries are sent (``CAREER_GOOGLE_QUERY_CAP``), so the
    employers rotate every day instead of always being the same ones.
    """
    prefix = " ".join(f"{query} {location}".split())
    direct = direct_board_companies()
    names = career_company_names(countries or ["France"])
    hosts = [
        host
        for host in career_hosts(countries or ["France"])
        if names.get(host) not in direct
    ]
    by_software = _site_queries(prefix, list(CAREER_ATS_HOSTS))
    by_employer = _site_queries(prefix, hosts)
    if by_employer:
        sent_per_day = max(1, CAREER_GOOGLE_QUERY_CAP - len(by_software))
        today = date.today().toordinal() if day is None else int(day)
        first = today * sent_per_day % len(by_employer)
        by_employer = by_employer[first:] + by_employer[:first]
    return by_software + by_employer


def _search_google_organic(
    query: str,
    country: str,
    api_key: str,
    *,
    num: int = CAREER_GOOGLE_RESULTS_PER_QUERY,
) -> list[dict[str, Any]] | None:
    params = {
        "engine": "google",
        "q": query.strip(),
        "api_key": api_key.strip(),
        "hl": "fr",
        **_serpapi_country(country),
        "num": num,
    }
    payload = _serpapi_get(params)
    if payload is None:
        return None
    return list(payload.get("organic_results") or [])


def _fold_search_text(value: str) -> str:
    normalized = unicodedata.normalize("NFD", (value or "").lower())
    return "".join(char for char in normalized if unicodedata.category(char) != "Mn")


def _query_tokens_for_ats(query: str) -> list[str]:
    folded = _fold_search_text(query)
    tokens = [item for item in re.findall(r"[a-z0-9]+", folded) if len(item) > 2]
    stop = {
        "les",
        "des",
        "une",
        "pour",
        "avec",
        "dans",
        "the",
        "and",
        "job",
        "poste",
        "h/f",
        "f/h",
    }
    return [token for token in tokens if token not in stop]


_ATS_TITLE_SYNONYMS: dict[str, tuple[str, ...]] = {
    "developpeur": (
        "developer",
        "software engineer",
        "software developer",
        "full stack",
        "fullstack",
    ),
    "developer": ("developpeur", "software engineer"),
    "ingenieur": ("software engineer", "engineer"),
    "engineer": ("ingenieur",),
    "logiciel": ("software",),
    "analyste": ("analyst",),
    "analyst": ("analyste",),
    "donnees": ("data",),
    "data": ("donnees",),
    "projet": ("project",),
    "project": ("projet",),
}
_ATS_ROLE_TOKENS = {
    "developpeur",
    "developer",
    "ingenieur",
    "engineer",
    "analyste",
    "analyst",
}


def title_word_groups(query: str) -> list[tuple[str, ...]]:
    """Each word of a job title with its synonyms."""
    return [(token, *_ATS_TITLE_SYNONYMS.get(token, ())) for token in _query_tokens_for_ats(query)]


def _title_matches_ats_query(title: str, query: str) -> bool:
    tokens = _query_tokens_for_ats(query)
    if not tokens:
        return True
    blob = _fold_search_text(title)
    if "business developer" in blob or "account executive" in blob:
        skill_tokens = [token for token in tokens if token not in _ATS_ROLE_TOKENS]
        return any(token in blob for token in skill_tokens)
    for token in tokens:
        if token in blob:
            return True
        for alias in _ATS_TITLE_SYNONYMS.get(token, ()):
            if alias in blob:
                return True
    return False


def _ats_location_fits_search(job_location: str, search_location: str) -> bool:
    """Drop obviously foreign ATS rows when the candidate is searching France."""
    job_fold = _fold_search_text(job_location)
    search_fold = _fold_search_text(search_location)
    if not job_fold:
        return True
    looking_france = "france" in search_fold or "paris" in search_fold or not search_fold
    if not looking_france:
        return True
    if any(marker in job_fold for marker in ("france", "paris", "lyon", "lille", "nantes", "toulouse", "bordeaux", "remote", "teletravail", "worldwide", "emea")):
        return True
    foreign = (
        "united states",
        "usa",
        "new york",
        "san francisco",
        "california",
        "london",
        "berlin",
        "munich",
        "amsterdam",
        "dublin",
    )
    return not any(marker in job_fold for marker in foreign)


_reported_boards: dict[str, date] = {}
_reported_boards_lock = threading.Lock()


def _report_board_down(company: str, url: str, status: int) -> None:
    """Tell the administrators, once a day per company."""
    with _reported_boards_lock:
        if _reported_boards.get(company) == date.today():
            return
        _reported_boards[company] = date.today()
    try:
        from services.admin_events import record_board_down

        record_board_down(company=company, address=url, status=status)
    except Exception:  # noqa: BLE001 — an alert must not break the search
        _logger.warning("Could not record the unreachable board of %s", company)


_board_cache: dict[Any, tuple[float, Any]] = {}
_board_cache_lock = threading.Lock()


def clear_board_cache() -> None:
    with _board_cache_lock:
        _board_cache.clear()


def _board_cached(key: Any, load: Callable[[], Any]) -> Any:
    """``load()``, remembered for a while. Empty answers are not: the board may have failed."""
    now = time.monotonic()
    with _board_cache_lock:
        hit = _board_cache.get(key)
    if hit and now - hit[0] < BOARD_CACHE_SEC:
        return hit[1]
    value = load()
    if value:
        with _board_cache_lock:
            for old in [k for k, (at, _v) in _board_cache.items() if now - at >= BOARD_CACHE_SEC]:
                del _board_cache[old]
            _board_cache[key] = (now, value)
    return value


_board_failure = threading.local()


def take_board_failure() -> str:
    """Why the last board read by this thread gave nothing, once."""
    reason = getattr(_board_failure, "reason", "")
    _board_failure.reason = ""
    return reason


def _board_json(url: str, company: str, params: dict[str, Any] | None = None) -> Any:
    """JSON of a public board, or None. Failures are logged, dead addresses reported."""
    try:
        response = requests.get(url, params=params, timeout=15)
        if not response.ok:
            _board_failure.reason = f"Le site a répondu par une erreur {response.status_code}."
            _logger.warning("Career board of %s answered %s: %s", company, response.status_code, url)
            if response.status_code in {404, 410}:
                _report_board_down(company, url, response.status_code)
            return None
        return response.json()
    except (requests.RequestException, ValueError, TypeError) as exc:
        _board_failure.reason = "Le site n'a pas répondu."
        _logger.warning("Career board of %s unreachable: %s", company, exc)
        return None


def _board_text(*fragments: Any) -> str:
    """Plain text of the HTML fragments of an offer."""
    text = html.unescape("\n".join(str(item) for item in fragments if item))
    text = re.sub(r"<li[^>]*>", "\n- ", text)
    text = re.sub(r"</(?:p|div|li|ul|ol|h\d)>|<br\s*/?>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text)).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def _fetch_greenhouse_board(
    token: str, company: str, *, with_text: bool = False
) -> list[dict[str, Any]]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
    payload = _board_json(url, company, {"content": "true"} if with_text else None)
    jobs: list[dict[str, Any]] = []
    for item in (payload.get("jobs") if isinstance(payload, dict) else None) or []:
        if not isinstance(item, dict):
            continue
        place = item.get("location") if isinstance(item.get("location"), dict) else {}
        job = _standard_job(
            str(item.get("title") or "").strip(),
            company,
            str(place.get("name") or "").strip(),
            _board_text(item.get("content")) if with_text else "",
            str(item.get("absolute_url") or "").strip(),
            source=CAREER_SITE_SOURCE_LABEL,
            published_at=item.get("updated_at") or item.get("created_at") or "",
        )
        if item.get("id"):
            job["_details_url"] = f"{url}/{item['id']}"
        jobs.append(job)
    return jobs


def _fetch_lever_board(slug: str, company: str) -> list[dict[str, Any]]:
    payload = _board_json(f"https://api.lever.co/v0/postings/{slug}", company, {"mode": "json"})
    jobs: list[dict[str, Any]] = []
    for item in payload if isinstance(payload, list) else []:
        if not isinstance(item, dict):
            continue
        categories = item.get("categories") if isinstance(item.get("categories"), dict) else {}
        sections = [part for part in item.get("lists") or [] if isinstance(part, dict)]
        job = _standard_job(
            str(item.get("text") or item.get("title") or "").strip(),
            company,
            ", ".join(str(place) for place in categories.get("allLocations") or [])
            or str(categories.get("location") or "").strip(),
            _board_text(
                item.get("descriptionPlain"),
                *(f"{part.get('text') or ''}\n{part.get('content') or ''}" for part in sections),
            ),
            str(item.get("hostedUrl") or item.get("applyUrl") or "").strip(),
            contract_type=str(categories.get("commitment") or ""),
            source=CAREER_SITE_SOURCE_LABEL,
            published_at=item.get("createdAt") or "",
        )
        job["_country"] = str(item.get("country") or "")
        jobs.append(job)
    return jobs


def _fetch_smartrecruiters_board(
    company_id: str, company: str, query: str, countries: list[str] | tuple[str, ...]
) -> list[dict[str, Any]]:
    url = f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings"
    codes = [country_code(country) for country in countries]
    # One request per country, or a single worldwide one when a country has no code.
    searches = [{"country": code} for code in codes] if codes and all(codes) else [{}]
    jobs: list[dict[str, Any]] = []
    for search in searches:
        payload = _board_json(url, company, {"limit": 100, "q": query.strip(), **search})
        jobs.extend(_smartrecruiters_jobs(payload, url, company_id, company))
    return jobs


def _smartrecruiters_jobs(
    payload: Any, url: str, company_id: str, company: str
) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    for item in (payload.get("content") if isinstance(payload, dict) else None) or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        place = item.get("location") if isinstance(item.get("location"), dict) else {}
        identifier = (item.get("company") or {}).get("identifier") or company_id
        job = _standard_job(
            str(item.get("name") or "").strip(),
            company,
            str(place.get("fullLocation") or place.get("city") or "").strip(),
            "",
            # ``ref`` is the address of the API, not of a page people can read.
            f"https://jobs.smartrecruiters.com/{identifier}/{item['id']}",
            source=CAREER_SITE_SOURCE_LABEL,
            published_at=item.get("releasedDate") or "",
        )
        job["_country"] = str(place.get("country") or "")
        job["_details_url"] = f"{url}/{item['id']}"
        jobs.append(job)
    return jobs


def _fetch_whole_smartrecruiters_board(company_id: str, company: str) -> list[dict[str, Any]]:
    """Every offer, whatever the title and the country. Empty when a page is missing."""
    url = f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings"
    jobs: list[dict[str, Any]] = []
    total = 1
    offset = 0
    while offset < total:
        payload = _board_json(url, company, {"limit": 100, "offset": offset})
        if not isinstance(payload, dict):
            return []
        jobs.extend(_smartrecruiters_jobs(payload, url, company_id, company))
        total = int(payload.get("totalFound") or 0)
        offset += 100
    return jobs


def _boards(service: str, listed: tuple[tuple[str, str], ...]) -> tuple[tuple[str, str], ...]:
    """The companies of ``company_boards`` and those the administrators added."""
    from services import career_sites, offer_store

    if not offer_store.store_enabled():
        return listed
    return tuple(dict.fromkeys((*listed, *career_sites.added(service))))


def whole_boards() -> list[tuple[str, str, Callable[[], list[dict[str, Any]]]]]:
    """(source of services/offer_store.py, company, how to read all its offers)."""
    return [
        *(
            (f"greenhouse:{token}", name, partial(_fetch_greenhouse_board, token, name, with_text=True))
            for token, name in _boards("greenhouse", GREENHOUSE_BOARDS)
        ),
        *(
            (f"lever:{slug}", name, partial(_fetch_lever_board, slug, name))
            for slug, name in _boards("lever", LEVER_BOARDS)
        ),
        *(
            (f"smartrecruiters:{ident}", name, partial(_fetch_whole_smartrecruiters_board, ident, name))
            for ident, name in _boards("smartrecruiters", SMARTRECRUITERS_BOARDS)
        ),
    ]


def plain_words(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", _fold_search_text(value)))


@lru_cache(maxsize=1)
def _country_codes_by_name() -> dict[str, str]:
    """Country names in several languages. Two-letter codes are left out: CA is also California."""
    from world_geo import COUNTRY_CODE_TO_NAME, country_location_match_tokens

    names = {"uk": "GB", "usa": "US", "us": "US", "uae": "AE"}
    for code, country in COUNTRY_CODE_TO_NAME.items():
        for token in country_location_match_tokens(country):
            if len(token) >= 4:
                names[plain_words(token)] = code
    return names


def stated_country_code(location: str) -> str:
    """ISO code (lowercase) of the country a location names, empty when it names none or several."""
    names = _country_codes_by_name()
    found = {names[part] for text in re.split(r"[,;|/()]", location) if (part := plain_words(text)) in names}
    return found.pop().lower() if len(found) == 1 else ""


@lru_cache(maxsize=32)
def city_names(country_code: str) -> frozenset[str]:
    from world_cities import _load_bundled_country_cities

    return frozenset(plain_words(city) for city in _load_bundled_country_cities(country_code))


def board_offer_in_countries(job: dict[str, Any], codes: frozenset[str]) -> bool:
    """Worldwide boards mix every country: keep an offer only if its place is known to fit."""
    if job.get("_country"):
        return str(job["_country"]).upper() in codes
    names = _country_codes_by_name()
    for place in re.split(r"[;|]| or ", str(job.get("location") or "")):
        parts = [plain_words(part) for part in re.split(r"[,/()]| [-\u2013\u2014] ", place)]
        stated = {names[part] for part in parts if part in names}
        if stated & codes:
            return True
        if not stated and any(part in city_names(code) for part in parts for code in codes):
            return True
    return False


def _select_board_jobs(
    jobs: list[dict[str, Any]],
    query: str,
    location: str,
    countries: list[str] | tuple[str, ...] | None,
    accept: Callable[[dict[str, Any]], bool] | None,
    set_aside: Callable[[dict[str, Any]], bool] | None = None,
) -> list[dict[str, Any]]:
    """The offers of one company closest to the title, within the candidate's criteria.

    Those the candidate has already seen (``set_aside``) come after the others.
    """
    from world_geo import COUNTRY_NAME_TO_CODE, normalize_country_name

    tokens = _query_tokens_for_ats(query)
    codes = frozenset(
        code
        for country in countries or ()
        if (code := COUNTRY_NAME_TO_CODE.get(normalize_country_name(country), ""))
    )

    def words_found(job: dict[str, Any]) -> int:
        return sum(1 for token in tokens if _title_matches_ats_query(job["title"], token))

    kept: list[dict[str, Any]] = []
    seen: list[dict[str, Any]] = []
    for job in sorted(jobs, key=words_found, reverse=True):
        if job["title"] == "N/A" or not job["url"] or not _title_matches_ats_query(job["title"], query):
            continue
        if codes and not board_offer_in_countries(job, codes):
            continue
        if not codes and not _ats_location_fits_search(job["location"], location):
            continue
        if accept is not None and not accept(job):
            continue
        (seen if set_aside is not None and set_aside(job) else kept).append(job)
        if len(kept) >= DIRECT_ATS_PER_BOARD:
            break
    return (kept + seen)[:DIRECT_ATS_PER_BOARD]


def _board_offer_text(url: str, company: str) -> str:
    """Full text of an offer. The list only gives its title, too little for a fair score."""
    payload = _board_json(url, company)
    if not isinstance(payload, dict):
        return ""
    sections = (payload.get("jobAd") or {}).get("sections") or {}
    return _board_text(
        payload.get("content"),
        *((sections.get(name) or {}).get("text") for name in ("jobDescription", "qualifications")),
    )


def _add_board_details(offers: list[tuple[dict[str, Any], str]]) -> None:
    """Complete the offers with their text, as far as the boards answer in time."""
    if not offers:
        return
    executor = ThreadPoolExecutor(max_workers=min(DIRECT_ATS_MAX_WORKERS, len(offers)))
    try:
        running = {
            executor.submit(
                _board_cached, ("text", url), partial(_board_offer_text, url, job["company"])
            ): job
            for job, url in offers
        }
        for future in wait(running, timeout=DIRECT_ATS_DETAILS_WAIT_SEC).done:
            try:
                running[future]["description"] = future.result()
            except Exception:  # noqa: BLE001 — one offer must not fail the search
                _logger.warning("Career offer text skipped", exc_info=True)
    finally:
        executor.shutdown(wait=False)


def search_jobs_direct_ats_boards(
    query: str,
    location: str = "",
    *,
    limit: int = 80,
    countries: list[str] | tuple[str, ...] | None = None,
    accept: Callable[[dict[str, Any]], bool] | None = None,
    set_aside: Callable[[dict[str, Any]], bool] | None = None,
) -> list[dict[str, Any]]:
    """Query public Greenhouse / Lever / SmartRecruiters boards without SerpApi.

    ``accept`` tells whether an offer fits the candidate's profile, so that the
    few offers kept per company are not used up by other countries. ``set_aside``
    tells the ones already seen: they are only kept after the others.
    """
    from services import offer_store

    if not query.strip() or limit <= 0:
        return []
    if countries:
        gh_tokens = tuple(dict.fromkeys((*greenhouse_tokens(countries), *_boards("greenhouse", GREENHOUSE_BOARDS))))
        lever_tokens = tuple(dict.fromkeys((*lever_slugs(countries), *_boards("lever", LEVER_BOARDS))))
        sr_tokens = tuple(
            dict.fromkeys((*smartrecruiters_companies(countries), *_boards("smartrecruiters", SMARTRECRUITERS_BOARDS)))
        )
    else:
        gh_tokens = GREENHOUSE_BOARD_TOKENS
        lever_tokens = LEVER_COMPANY_SLUGS
        sr_tokens = SMARTRECRUITERS_COMPANIES
    # Greenhouse and Lever give the whole board, whatever the title searched.
    fetches: list[tuple[Any, Callable[[], list[dict[str, Any]]]]] = [
        *(
            (("greenhouse", token), partial(_fetch_greenhouse_board, token, company))
            for token, company in gh_tokens
        ),
        *(
            (("lever", slug), partial(_fetch_lever_board, slug, company))
            for slug, company in lever_tokens
        ),
        *(
            (
                ("smartrecruiters", ident, query.strip().lower(), tuple(countries or ())),
                partial(_fetch_smartrecruiters_board, ident, company, query, countries or ()),
            )
            for ident, company in sr_tokens
        ),
    ]
    if not fetches:
        return []
    # Boards collected in advance are not read again on their site.
    stored = offer_store.stored_boards(
        [f"{key[0]}:{key[1]}" for key, _fetch in fetches],
        [name for names in title_word_groups(query) for name in names],
        known_country_codes(countries or ()),
    )
    prepared = [
        _select_board_jobs(offers, query, location, countries, accept, set_aside) for offers in stored.values()
    ]
    fetches = [(key, fetch) for key, fetch in fetches if f"{key[0]}:{key[1]}" not in stored]

    def _run(key: Any, fetch: Callable[[], list[dict[str, Any]]]) -> list[dict[str, Any]]:
        try:
            offers = _board_cached(key, fetch)
            # Copies: the offers kept are completed below, the cached ones must not change.
            return [
                dict(job) for job in _select_board_jobs(offers, query, location, countries, accept, set_aside)
            ]
        except Exception:  # noqa: BLE001 — one board must not fail the search
            _logger.warning("Career board skipped", exc_info=True)
            return []

    executor = ThreadPoolExecutor(max_workers=max(1, min(DIRECT_ATS_MAX_WORKERS, len(fetches))))
    try:
        running = [executor.submit(_run, key, fetch) for key, fetch in fetches]
        answered, late = wait(running, timeout=DIRECT_ATS_WAIT_SEC)
        if late:
            _logger.info("Career boards: %s of %s too slow for this search", len(late), len(running))
        boards = prepared + [future.result() for future in running if future in answered]
    finally:
        # Late boards finish in the background and are ready for the next search.
        executor.shutdown(wait=False)
    # Best offer of each company, then the second ones: no company fills the list.
    collected = merge_job_lists(
        [[board[rank] for board in boards if len(board) > rank] for rank in range(DIRECT_ATS_PER_BOARD)]
    )
    if set_aside is not None:
        collected.sort(key=set_aside)
    collected = collected[:limit]
    texts = offer_store.offer_texts([job["url"] for job in collected]) if prepared else {}
    details = []
    for job in collected:
        job["description"] = job["description"] or texts.get(job["url"], "")
        address = job.pop("_details_url", "")
        if address and not job["description"]:
            details.append((job, address))
    _add_board_details(details[:DIRECT_ATS_DETAILS_CAP])
    if prepared:
        offer_store.keep_offer_texts({job["url"]: job["description"] for job, _url in details})
    if accept is not None:
        # The text may state a contract or a level that the title did not.
        collected = [job for job in collected if accept(job)]
    for job in collected:
        job.pop("_country", None)
        job.pop("_area", None)
        job.pop("_accessible", None)
        job["description"] = job["description"] or job["title"]
    return collected


def _search_career_sites_via_google(
    query: str,
    location: str,
    country: str,
    api_key: str,
    *,
    limit: int,
    countries: list[str] | tuple[str, ...] | None = None,
    query_cap: int | None = None,
) -> list[dict[str, Any]]:
    wanted = list(countries or [country or "France"])
    cap = CAREER_GOOGLE_QUERY_CAP if query_cap is None else max(1, int(query_cap))
    queries = _career_site_google_queries(query, location, countries=wanted)[:cap]

    def _run(google_query: str) -> list[dict[str, Any]] | None:
        """Offers of one query, None when SerpApi is unreachable or out of quota."""
        try:
            organic = _search_google_organic(google_query, country, api_key)
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            if status in {401, 403}:
                raise
            return None
        except requests.RequestException:
            return None
        if organic is None or serpapi_quota_exhausted():
            return None
        found = [_job_from_google_organic(item, country=country) for item in organic if isinstance(item, dict)]
        return [job for job in found if job]

    if not queries:
        return []
    # The first query alone: if SerpApi does not answer, do not stack more waits.
    jobs = _run(queries[0])
    if jobs is None:
        return []
    following = queries[1:]
    while following and len(jobs) < limit:
        # Together, as many as needed even if each one brings only new offers.
        needed = -(-(limit - len(jobs)) // CAREER_GOOGLE_RESULTS_PER_QUERY)
        group, following = following[:needed], following[needed:]
        with ThreadPoolExecutor(max_workers=len(group)) as executor:
            batches = list(executor.map(_run, group))
        jobs = merge_job_lists([jobs, *(batch for batch in batches if batch)])
        if None in batches:
            break
    return jobs[:limit]


def search_jobs_career_sites(
    query: str,
    location: str,
    country: str,
    api_key: str,
    *,
    limit: int = 80,
    countries: list[str] | tuple[str, ...] | None = None,
    accept: Callable[[dict[str, Any]], bool] | None = None,
    set_aside: Callable[[dict[str, Any]], bool] | None = None,
) -> list[dict[str, Any]]:
    """Find openings on company career / ATS pages (direct APIs, then Google)."""
    if not query.strip():
        return []

    wanted = _search_countries(countries, country)
    jobs = search_jobs_direct_ats_boards(
        query, location, limit=limit, countries=wanted, accept=accept, set_aside=set_aside
    )
    if (
        api_key.strip()
        and not serpapi_quota_exhausted()
        and len(jobs) < int(limit)
    ):
        n_countries = max(1, len(wanted))
        per_country_limit = max(20, int(limit) // n_countries)
        query_cap = (
            CAREER_GOOGLE_QUERY_CAP
            if n_countries == 1
            else max(2, CAREER_GOOGLE_QUERY_CAP // n_countries)
        )
        for search_country in wanted:
            extra = _search_career_sites_via_google(
                query,
                location,
                search_country,
                api_key,
                limit=per_country_limit,
                countries=[search_country],
                query_cap=query_cap,
            )
            jobs = merge_job_lists([jobs, extra])
            if len(jobs) >= limit:
                break
    return jobs[:limit]


def try_search_career_sites(
    query: str,
    location: str,
    country: str,
    api_key: str,
    *,
    limit: int = 80,
    countries: list[str] | tuple[str, ...] | None = None,
    accept: Callable[[dict[str, Any]], bool] | None = None,
    set_aside: Callable[[dict[str, Any]], bool] | None = None,
) -> list[dict[str, Any]]:
    """Career-site search that never fails the surrounding analysis."""
    if not query.strip():
        return []
    try:
        return search_jobs_career_sites(
            query,
            location,
            country,
            api_key,
            limit=limit,
            countries=countries,
            accept=accept,
            set_aside=set_aside,
        )
    except (RuntimeError, requests.RequestException, ValueError, TypeError, KeyError):
        return []


def merge_career_site_results(
    result: dict[str, Any],
    *,
    query: str,
    metier: str = "",
    location: str = "",
    country: str = "France",
    countries: list[str] | tuple[str, ...] | None = None,
    provider: str = "",
    api_key: str = "",
    limit: int = 80,
    accept: Callable[[dict[str, Any]], bool] | None = None,
    set_aside: Callable[[dict[str, Any]], bool] | None = None,
) -> dict[str, Any]:
    """Prepend company career-site jobs to an existing search result (once)."""
    used = [str(p) for p in (result.get("providers_used") or [])]
    if (
        JOB_PROVIDER_CAREER_SITES in used
        or (provider or "").strip().lower() == JOB_PROVIDER_CAREER_SITES
    ):
        return result
    extra = try_search_career_sites(
        (query or metier).strip(),
        location,
        country or "France",
        api_key,
        limit=limit,
        countries=countries,
        accept=accept,
        set_aside=set_aside,
    )
    if not extra:
        return result
    merged = dict(result)
    merged["jobs"] = merge_job_lists([extra, list(result.get("jobs") or [])])
    merged["providers_used"] = list(dict.fromkeys([JOB_PROVIDER_CAREER_SITES, *used]))
    return merged


def search_jobs_serpapi_google_jobs(
    query: str,
    location: str,
    country: str,
    api_key: str,
    *,
    source_filter: str = "",
) -> list[dict[str, Any]]:
    """Search Google Jobs via SerpApi, optionally filtered by aggregator (LinkedIn, Indeed…)."""
    if not api_key.strip() or not query.strip():
        return []

    serp_location = location.strip() or country.strip() or "France"
    params = {
        "engine": "google_jobs",
        "q": query.strip(),
        "location": serp_location,
        "api_key": api_key.strip(),
        "hl": "fr",
        **_serpapi_country(country),
    }
    payload = _serpapi_get(params)
    if not payload:
        return []
    jobs = _parse_serpapi_google_jobs(payload, "Google Jobs (SerpApi)")

    if source_filter:
        needle = source_filter.lower()
        jobs = [
            job
            for job in jobs
            if needle in job.get("source", "").lower()
            or needle in job.get("url", "").lower()
        ]
    return jobs


def search_jobs_site_serpapi(
    query: str,
    location: str,
    country: str,
    api_key: str,
    *,
    site: str,
    source_label: str,
) -> list[dict[str, Any]]:
    """Google Jobs via SerpApi, restricted to one public job site."""
    if not api_key.strip() or not query.strip() or not site.strip():
        return []
    site_query = f"{query.strip()} site:{site.strip()}"
    jobs = search_jobs_serpapi_google_jobs(site_query, location, country, api_key)
    tagged: list[dict[str, Any]] = []
    needle = site.strip().lower()
    for job in jobs:
        item = dict(job)
        url = str(item.get("url") or "").lower()
        source = str(item.get("source") or "").lower()
        if needle not in url and needle not in source and "site:" not in site_query.lower():
            continue
        item["source"] = source_label
        tagged.append(item)
    if tagged:
        return tagged
    return [{**dict(job), "source": source_label} for job in jobs]


def search_jobs_france_travail(
    query: str,
    location: str,
    country: str,
    api_key: str,
) -> list[dict[str, Any]]:
    """France Travail / Pôle Emploi listings via SerpApi (legal public index)."""
    return search_jobs_site_serpapi(
        query,
        location,
        country,
        api_key,
        site="francetravail.fr",
        source_label="France Travail",
    )


def search_jobs_freelance_com(
    query: str,
    location: str,
    country: str,
    api_key: str,
) -> list[dict[str, Any]]:
    """Freelance.com missions via SerpApi."""
    return search_jobs_site_serpapi(
        query,
        location,
        country,
        api_key,
        site="freelance.com",
        source_label="Freelance.com",
    )


FREELANCE_PLATFORM_MAX_WORKERS = 4
FREELANCE_PLATFORM_CAP = 3


def search_jobs_freelance_platforms(
    query: str,
    location: str,
    country: str,
    api_key: str,
    *,
    countries: list[str] | tuple[str, ...] | None = None,
    limit: int = 80,
) -> list[dict[str, Any]]:
    """Search country freelance marketplaces (Malt, Upwork, Freelance.com, …)."""
    if not query.strip() or not api_key.strip() or serpapi_quota_exhausted():
        return []
    wanted = _search_countries(countries, country)
    platforms = platforms_for_countries(wanted, max_platforms=FREELANCE_PLATFORM_CAP)
    if not platforms:
        return []
    boosted = enrich_query_for_freelance(query)
    collected: list[dict[str, Any]] = []
    per_country = wanted[0] if wanted else (country or "France")

    def _run(name: str, host: str) -> list[dict[str, Any]]:
        batch = search_jobs_site_serpapi(
            boosted,
            location,
            per_country,
            api_key,
            site=host,
            source_label=name,
        )
        tagged: list[dict[str, Any]] = []
        for job in batch:
            item = tag_freelance_mission(job, platform=name)
            item["source"] = name
            tagged.append(item)
        return tagged

    workers = min(FREELANCE_PLATFORM_MAX_WORKERS, len(platforms))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = [executor.submit(_run, name, host) for name, host in platforms]
        for future in as_completed(futures):
            try:
                batch = future.result()
            except Exception:  # noqa: BLE001
                continue
            if batch:
                collected = merge_job_lists([collected, batch])
            if len(collected) >= limit or serpapi_quota_exhausted():
                break
    return collected[:limit]


def try_search_freelance_platforms(
    query: str,
    location: str,
    country: str,
    api_key: str,
    *,
    countries: list[str] | tuple[str, ...] | None = None,
    limit: int = 80,
) -> list[dict[str, Any]]:
    """Freelance marketplace search that never fails the surrounding analysis."""
    try:
        return search_jobs_freelance_platforms(
            query,
            location,
            country,
            api_key,
            countries=countries,
            limit=limit,
        )
    except (RuntimeError, requests.RequestException, ValueError, TypeError, KeyError):
        return []


def search_jobs_indeed_serpapi(
    query: str,
    location: str,
    country: str,
    api_key: str,
) -> list[dict[str, Any]]:
    """Search Indeed via SerpApi (engine=indeed), fallback to Google Jobs filter."""
    if not api_key.strip() or not query.strip():
        return []

    serp_location = location.strip() or country.strip() or "France"
    params = {
        "engine": "indeed",
        "q": query.strip(),
        "l": serp_location,
        "api_key": api_key.strip(),
        "hl": "fr",
        **_serpapi_country(country),
    }
    try:
        data = _serpapi_get(params)
        if data:
            results = data.get("jobs_results") or data.get("organic_results") or []
            jobs: list[dict[str, Any]] = []
            for item in results:
                jobs.append(
                    _standard_job(
                        str(item.get("title", "")),
                        str(item.get("company_name", "") or item.get("company", "")),
                        str(item.get("location", "")),
                        str(item.get("description", "") or item.get("snippet", "")),
                        str(item.get("link", "") or item.get("share_link", "")),
                        source="Indeed",
                    )
                )
            if jobs:
                return jobs
    except (requests.RequestException, ValueError, TypeError):
        pass

    return search_jobs_serpapi_google_jobs(
        query, location, country, api_key, source_filter="indeed"
    )


def search_jobs_linkedin_serpapi(
    query: str,
    location: str,
    country: str,
    api_key: str,
) -> list[dict[str, Any]]:
    """LinkedIn listings via Google Jobs aggregation (SerpApi)."""
    linkedin_query = f"{query.strip()} linkedin"
    jobs = search_jobs_serpapi_google_jobs(
        linkedin_query, location, country, api_key, source_filter="linkedin"
    )
    if jobs:
        for job in jobs:
            job["source"] = "LinkedIn Jobs"
        return jobs
    return search_jobs_serpapi_google_jobs(
        query, location, country, api_key, source_filter="linkedin"
    )


def search_jobs_glassdoor_serpapi(
    query: str,
    location: str,
    country: str,
    api_key: str,
) -> list[dict[str, Any]]:
    """Glassdoor listings via Google Jobs aggregation (SerpApi)."""
    jobs = search_jobs_serpapi_google_jobs(
        query, location, country, api_key, source_filter="glassdoor"
    )
    for job in jobs:
        job["source"] = "Glassdoor"
    return jobs


def _run_apify_actor_sync(
    actor_id: str,
    payload: dict[str, Any],
    apify_token: str,
    *,
    timeout: int = APIFY_SYNC_TIMEOUT_SEC,
) -> list[dict[str, Any]]:
    """Run an Apify actor synchronously and return dataset items."""
    if not apify_token.strip():
        return []
    try:
        response = requests.post(
            f"https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items",
            params={"token": apify_token.strip(), "timeout": max(30, timeout - 10)},
            json=payload,
            timeout=timeout,
        )
        if not response.ok:
            return []
        data = response.json()
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
    except (requests.RequestException, ValueError, TypeError):
        return []
    return []


def _first_str(item: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def search_jobs_serpapi_filtered(
    query: str,
    location: str,
    country: str,
    api_key: str,
    *,
    source_filter: str,
    source_label: str,
) -> list[dict[str, Any]]:
    """Search Google Jobs via SerpApi and keep only listings from one platform."""
    jobs = search_jobs_serpapi_google_jobs(
        query,
        location,
        country,
        api_key,
        source_filter=source_filter,
    )
    for job in jobs:
        job["source"] = source_label
    return jobs


def search_jobs_hellowork_serpapi(
    query: str,
    location: str,
    country: str,
    api_key: str,
) -> list[dict[str, Any]]:
    return search_jobs_serpapi_filtered(
        query, location, country, api_key,
        source_filter="hellowork",
        source_label="HelloWork",
    )


def search_jobs_monster_serpapi(
    query: str,
    location: str,
    country: str,
    api_key: str,
) -> list[dict[str, Any]]:
    return search_jobs_serpapi_filtered(
        query, location, country, api_key,
        source_filter="monster",
        source_label="Monster",
    )


def search_jobs_talent_serpapi(
    query: str,
    location: str,
    country: str,
    api_key: str,
) -> list[dict[str, Any]]:
    return search_jobs_serpapi_filtered(
        query, location, country, api_key,
        source_filter="talent.com",
        source_label="Talent.com",
    )


def search_jobs_hellowork(
    query: str,
    location: str,
    contract_type: str,
    apify_token: str,
    *,
    serpapi_key: str = "",
    max_results: int = 30,
) -> list[dict[str, Any]]:
    """HelloWork via Apify (prioritaire) ou SerpApi."""
    if apify_token.strip() and query.strip():
        payload: dict[str, Any] = {
            "mode": "search",
            "searchQuery": query.strip(),
            "sortBy": "date",
            "maxItems": max(1, min(max_results, 50)),
        }
        city = location.strip()
        if city:
            payload["city"] = city
        contract_types = HELLOWORK_CONTRACT_MAP.get(contract_type.strip(), [])
        if contract_types:
            payload["contractTypes"] = contract_types
        items = _run_apify_actor_sync(APIFY_HELLOWORK_ACTOR, payload, apify_token)
        jobs = [
            _standard_job(
                _first_str(item, "title"),
                _first_str(item, "company"),
                _first_str(item, "location"),
                _first_str(item, "salary"),
                _first_str(item, "url"),
                contract_type=_first_str(item, "contractType"),
                source="HelloWork",
                published_at=item.get("postedDate") or item.get("postedDateRelative") or "",
            )
            for item in items
            if _first_str(item, "title") or _first_str(item, "url")
        ]
        if jobs:
            return jobs

    if serpapi_key.strip():
        return search_jobs_hellowork_serpapi(query, location, "France", serpapi_key)
    return []


def search_jobs_monster(
    query: str,
    location: str,
    country: str,
    apify_token: str,
    *,
    serpapi_key: str = "",
    contract_type: str = "",
    max_pages: int = 2,
) -> list[dict[str, Any]]:
    """Monster via Apify (prioritaire) ou SerpApi."""
    monster_country = MONSTER_COUNTRY_MAP.get(_normalize_country_key(country))
    if apify_token.strip() and query.strip() and monster_country:
        payload: dict[str, Any] = {
            "includeKeyword": query.strip(),
            "locationName": location.strip() or country.strip(),
            "countryName": monster_country,
            "pagesToFetch": max(1, min(max_pages, 3)),
            "datePosted": "month",
        }
        job_type = MONSTER_JOB_TYPE_MAP.get(contract_type.strip())
        if job_type:
            payload["jobType"] = job_type
        items = _run_apify_actor_sync(APIFY_MONSTER_ACTOR, payload, apify_token)
        jobs = [
            _standard_job(
                _first_str(item, "job_title", "jobTitle", "title"),
                _first_str(item, "company_name", "companyName", "company"),
                _first_str(item, "location"),
                _first_str(item, "description", "salary"),
                _first_str(item, "URL", "jobUrl", "url"),
                contract_type=_first_str(item, "job_type", "jobType"),
                source="Monster",
                published_at=item.get("date") or item.get("postedDate") or "",
            )
            for item in items
            if _first_str(item, "job_title", "jobTitle", "title") or _first_str(item, "URL", "jobUrl", "url")
        ]
        if jobs:
            return jobs

    if serpapi_key.strip():
        return search_jobs_monster_serpapi(query, location, country, serpapi_key)
    return []


def search_jobs_talent(
    query: str,
    location: str,
    country: str,
    apify_token: str,
    *,
    serpapi_key: str = "",
    max_results: int = 30,
) -> list[dict[str, Any]]:
    """Talent.com via Apify (prioritaire) ou SerpApi."""
    talent_country = TALENT_COUNTRY_CODES.get(_normalize_country_key(country))
    if apify_token.strip() and query.strip() and talent_country:
        payload: dict[str, Any] = {
            "mode": "search",
            "keyword": query.strip(),
            "location": location.strip() or country.strip(),
            "country": talent_country,
            "sortBy": "date",
            "maxItems": max(1, min(max_results, 50)),
            "maxPages": 3,
        }
        items = _run_apify_actor_sync(APIFY_TALENT_ACTOR, payload, apify_token)
        jobs = [
            _standard_job(
                _first_str(item, "title"),
                _first_str(item, "company"),
                _first_str(item, "location"),
                _first_str(item, "descriptionSnippet", "description", "salary"),
                _first_str(item, "jobUrl", "url"),
                contract_type=_first_str(item, "employmentType"),
                source="Talent.com",
                published_at=item.get("datePosted") or item.get("postedAgo") or "",
            )
            for item in items
            if _first_str(item, "title") or _first_str(item, "jobUrl", "url")
        ]
        if jobs:
            return jobs

    if serpapi_key.strip():
        return search_jobs_talent_serpapi(query, location, country, serpapi_key)
    return []


def search_jobs_jobteaser(
    query: str,
    location: str,
    contract_type: str,
    apify_token: str,
    max_results: int = 30,
) -> list[dict[str, Any]]:
    """Search JobTeaser via Apify actor (requires APIFY_API_TOKEN)."""
    if not apify_token.strip() or not query.strip():
        return []

    payload: dict[str, Any] = {
        "keyword": query.strip(),
        "location": location.strip(),
        "language": "fr",
        "results_wanted": max(1, min(max_results, 50)),
    }
    contract_types = JOBTEASER_CONTRACT_MAP.get(contract_type.strip(), [])
    if contract_types:
        payload["jobTypes"] = contract_types

    items = _run_apify_actor_sync(APIFY_JOBTEASER_ACTOR, payload, apify_token)
    jobs: list[dict[str, Any]] = []
    for item in items:
        jobs.append(
            _standard_job(
                _first_str(item, "title", "job_title"),
                _first_str(item, "company", "company_name"),
                _first_str(item, "location", "job_location"),
                _first_str(item, "description", "job_description"),
                _first_str(item, "url", "apply_url", "job_url"),
                contract_type=_first_str(item, "contract_type", "contractType"),
                source="JobTeaser",
            )
        )
    return jobs


def test_jooble_connection(api_key: str, query: str = "alternance") -> tuple[bool, str]:
    if not api_key.strip():
        return False, "JOOBLE_API_KEY manquante — inscrivez-vous sur fr.jooble.org/api/about"
    jobs = search_jobs_jooble(query, "", "France", api_key, max_pages=1, results_per_page=3)
    if jobs:
        return True, f"Jooble OK — {len(jobs)} offre(s) test pour « {query} »."
    return False, "Aucun résultat Jooble (clé invalide ou quota épuisé)."


def test_optioncarriere_connection(
    api_key: str,
    query: str = "alternance",
    *,
    user_ip: str = "",
    referer: str = "https://localhost/",
    client_ip: str = "",
) -> tuple[bool, str]:
    return probe_optioncarriere_connection(
        api_key,
        user_ip=user_ip,
        referer=referer,
        client_ip=client_ip,
        query=query,
    )


def test_serpapi_platform_connection(
    api_key: str,
    platform: str,
    query: str = "alternance",
) -> tuple[bool, str]:
    if not api_key.strip():
        return False, "SERPAPI_API_KEY manquante."
    searchers = {
        "indeed": search_jobs_indeed_serpapi,
        "linkedin": search_jobs_linkedin_serpapi,
        "glassdoor": search_jobs_glassdoor_serpapi,
        "hellowork": search_jobs_hellowork_serpapi,
        "monster": search_jobs_monster_serpapi,
        "talent": search_jobs_talent_serpapi,
        "france_travail": search_jobs_france_travail,
        "freelance": search_jobs_freelance_com,
    }
    fn = searchers.get(platform)
    if not fn:
        return False, f"Plateforme inconnue : {platform}"
    try:
        jobs = fn(query, "", "France", api_key)
    except Exception as exc:  # noqa: BLE001
        return False, f"Erreur SerpApi ({platform}) : {exc}"
    if jobs:
        return True, f"{platform.title()} OK — {len(jobs)} offre(s) test."
    return False, f"Aucun résultat {platform} via SerpApi pour « {query} »."


def test_hellowork_connection(
    apify_token: str,
    *,
    serpapi_key: str = "",
    query: str = "alternance",
) -> tuple[bool, str]:
    jobs = search_jobs_hellowork(
        query, "Paris", "Alternance", apify_token, serpapi_key=serpapi_key, max_results=3
    )
    if jobs:
        return True, f"HelloWork OK — {len(jobs)} offre(s) test pour « {query} »."
    if not apify_token.strip() and not serpapi_key.strip():
        return (
            False,
            "APIFY_API_TOKEN ou SERPAPI_API_KEY requis pour HelloWork.",
        )
    return False, "Aucun résultat HelloWork (token Apify/SerpApi ou acteur indisponible)."


def test_monster_connection(
    apify_token: str,
    *,
    serpapi_key: str = "",
    query: str = "alternance",
) -> tuple[bool, str]:
    jobs = search_jobs_monster(
        query, "Paris", "France", apify_token, serpapi_key=serpapi_key, max_pages=1
    )
    if jobs:
        return True, f"Monster OK — {len(jobs)} offre(s) test pour « {query} »."
    if not apify_token.strip() and not serpapi_key.strip():
        return False, "APIFY_API_TOKEN ou SERPAPI_API_KEY requis pour Monster."
    return False, "Aucun résultat Monster (token Apify/SerpApi ou acteur indisponible)."


def test_talent_connection(
    apify_token: str,
    *,
    serpapi_key: str = "",
    query: str = "alternance",
) -> tuple[bool, str]:
    jobs = search_jobs_talent(
        query, "Paris", "France", apify_token, serpapi_key=serpapi_key, max_results=3
    )
    if jobs:
        return True, f"Talent.com OK — {len(jobs)} offre(s) test pour « {query} »."
    if not apify_token.strip() and not serpapi_key.strip():
        return False, "APIFY_API_TOKEN ou SERPAPI_API_KEY requis pour Talent.com."
    return False, "Aucun résultat Talent.com (token Apify/SerpApi ou acteur indisponible)."


def test_jobteaser_connection(
    apify_token: str,
    query: str = "alternance",
) -> tuple[bool, str]:
    if not apify_token.strip():
        return (
            False,
            "APIFY_API_TOKEN manquant — créez un compte sur apify.com pour JobTeaser.",
        )
    jobs = search_jobs_jobteaser(query, "", "Alternance", apify_token, max_results=3)
    if jobs:
        return True, f"JobTeaser OK — {len(jobs)} offre(s) test pour « {query} »."
    return False, "Aucun résultat JobTeaser (token Apify ou acteur indisponible)."


def adzuna_enabled(get_secret: Callable[[str, str], str]) -> bool:
    """Off until Adzuna agrees in writing: its terms forbid showing its offers behind a login."""
    return get_secret("ADZUNA_ENABLED", "0").strip().lower() in ("1", "true", "yes")


def provider_secrets_from_getter(get_secret: Callable[[str, str], str]) -> dict[str, str]:
    """Collect provider credentials from a get_secret helper."""
    return {
        "adzuna_app_id": get_secret("ADZUNA_APP_ID", "") if adzuna_enabled(get_secret) else "",
        "adzuna_app_key": get_secret("ADZUNA_APP_KEY", "") if adzuna_enabled(get_secret) else "",
        "serpapi_api_key": get_secret("SERPAPI_API_KEY", ""),
        "jooble_api_key": get_secret("JOOBLE_API_KEY", ""),
        "careerjet_api_key": get_secret("CAREERJET_API_KEY", ""),
        "careerjet_user_ip": get_secret("CAREERJET_USER_IP", "127.0.0.1"),
        "careerjet_referer": get_secret("CAREERJET_REFERER", "https://localhost/"),
        "apify_api_token": get_secret("APIFY_API_TOKEN", ""),
        "france_travail_client_id": get_secret("FRANCE_TRAVAIL_CLIENT_ID", ""),
        "france_travail_client_secret": get_secret("FRANCE_TRAVAIL_CLIENT_SECRET", ""),
    }


def has_official_france_travail(secrets: dict[str, str]) -> bool:
    return bool(secrets.get("france_travail_client_id") and secrets.get("france_travail_client_secret"))


def configured_providers(
    has_adzuna: bool | None = None,
    has_serpapi: bool | None = None,
    wttj_enabled: bool = True,
    *,
    secrets: dict[str, str] | None = None,
) -> list[str]:
    """Return providers that can be used in « all » mode."""
    if secrets is not None:
        has_adzuna = bool(secrets.get("adzuna_app_id") and secrets.get("adzuna_app_key"))
        has_serpapi = bool(secrets.get("serpapi_api_key"))
        has_jooble = bool(secrets.get("jooble_api_key"))
        has_careerjet = bool(secrets.get("careerjet_api_key"))
        has_apify = bool(secrets.get("apify_api_token"))
    else:
        has_adzuna = bool(has_adzuna)
        has_serpapi = bool(has_serpapi)
        has_jooble = False
        has_careerjet = False
        has_apify = False

    available: list[str] = []
    if wttj_enabled:
        available.append(JOB_PROVIDER_WTTJ)
    if has_adzuna:
        available.append(JOB_PROVIDER_ADZUNA)
    if has_apify:
        available.append(JOB_PROVIDER_JOBTEASER)
    if secrets is not None and has_official_france_travail(secrets):
        available.append(JOB_PROVIDER_FRANCE_TRAVAIL)
    if secrets is not None:  # no key needed
        available.append(JOB_PROVIDER_PUBLIC_SERVICES)
    if has_jooble:
        available.append(JOB_PROVIDER_JOOBLE)
    if has_careerjet:
        available.append(JOB_PROVIDER_OPTIONCARRIERE)
    if has_serpapi:
        available.extend(
            [
                JOB_PROVIDER_INDEED,
                JOB_PROVIDER_LINKEDIN,
                JOB_PROVIDER_GLASSDOOR,
                JOB_PROVIDER_FREELANCE,
                JOB_PROVIDER_SERPAPI,
            ]
        )
        if JOB_PROVIDER_FRANCE_TRAVAIL not in available:
            available.append(JOB_PROVIDER_FRANCE_TRAVAIL)
    if has_apify or has_serpapi:
        for provider_id in (
            JOB_PROVIDER_HELLOWORK,
            JOB_PROVIDER_MONSTER,
            JOB_PROVIDER_TALENT,
        ):
            if provider_id not in available:
                available.append(provider_id)
    return available


def default_job_provider(
    has_adzuna: bool | None = None,
    has_serpapi: bool | None = None,
    *,
    secrets: dict[str, str] | None = None,
) -> str:
    """Pick a sensible default provider."""
    providers = configured_providers(
        has_adzuna=has_adzuna,
        has_serpapi=has_serpapi,
        secrets=secrets,
    )
    if len(providers) > 1:
        return JOB_PROVIDER_ALL
    if JOB_PROVIDER_WTTJ in providers:
        return JOB_PROVIDER_WTTJ
    return providers[0] if providers else JOB_PROVIDER_WTTJ
