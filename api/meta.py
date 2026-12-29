"""Public reference data for the web interface: form options and geography."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status

from france_geo import FRANCE_REGIONS, fetch_commune_names, find_region_for_department_code
from config import collect_raw_provider_api_keys, get_secret
from constants import (
    AI_CACHE_DAYS,
    ANALYSIS_JOB_MAX_PDF_BYTES,
    ANALYSIS_RETENTION_MONTHS,
    COMPANY_RETENTION_MONTHS,
    INACTIVE_ACCOUNT_MONTHS,
    REPORT_RETENTION_MONTHS,
    SCHOOL_OUTCOME_MONTHS,
    SCHOOL_RETENTION_MONTHS,
)
from services import analysis_sizes, features
from services.ai_services import SERVICES, keys_of
from services.minors import MINOR_SERVICE
from services.google_sign_in import google_configured
from i18n import LOCALE_LABELS, analysis_depth_label, experience_label, job_age_label, job_provider_label, sector_label, t
from job_providers import (
    JOB_PROVIDER_ALL,
    configured_providers,
    countries_with_few_offers,
    default_job_provider,
    provider_secrets_from_getter,
)
from currencies import pay_options
from offer_places import french_cities_like
from persistence import APPLICATION_STATUSES
from services.companies import POSTAL_COUNTRIES
from job_filters import (
    CONTRACT_TYPES,
    EXPERIENCE_LEVELS,
    JOB_MAX_AGE_DAYS_OPTIONS,
    SECTOR_OPTIONS,
    WORK_MODES,
)
from world_cities import fetch_cities_for_zone
from world_geo import COUNTRY_NAME_TO_CODE, COUNTRY_OPTIONS, country_geo_schema, normalize_country_name

router = APIRouter(tags=["meta"])

_DEPARTMENT_NAMES = {code: name for departments in FRANCE_REGIONS.values() for code, name in departments}
_DEPARTMENT_CODES = set(_DEPARTMENT_NAMES)


@router.get("/meta/options")
def form_options(lang: str = Query("fr", min_length=2, max_length=8)) -> dict[str, Any]:
    """Values accepted by the register / profile forms, with display labels."""
    return {
        "contract_types": list(CONTRACT_TYPES),
        "work_modes": list(WORK_MODES),
        "experience_levels": [
            {"value": level, "label": experience_label(level)} for level in EXPERIENCE_LEVELS
        ],
        "sectors": [{"value": sector, "label": sector_label(sector)} for sector in SECTOR_OPTIONS],
        "job_max_age_days": [
            {"value": days, "label": job_age_label(days)} for days in JOB_MAX_AGE_DAYS_OPTIONS
        ],
        "countries": list(COUNTRY_OPTIONS),
        "postal_countries": sorted(POSTAL_COUNTRIES),
        "pay": pay_options(COUNTRY_NAME_TO_CODE),
        "countries_with_few_offers": countries_with_few_offers(provider_secrets_from_getter(get_secret)),
        "languages": [{"value": code, "label": label} for code, label in LOCALE_LABELS.items()],
        "lang": lang,
        "application_statuses": [
            {"value": status_key, "label": t(f"status.{status_key}")} for status_key in APPLICATION_STATUSES
        ],
    }


@router.get("/meta/analysis")
def analysis_options() -> dict[str, Any]:
    """Job search engines configured on this server and analysis depths."""
    secrets = provider_secrets_from_getter(get_secret)
    available = configured_providers(secrets=secrets)
    sizes = analysis_sizes.sizes()
    providers = ([JOB_PROVIDER_ALL] if len(available) > 1 else []) + available
    return {
        "providers": [
            {"value": key, "label": job_provider_label(key)} for key in providers
        ],
        "default_provider": default_job_provider(secrets=secrets),
        "depths": [
            {
                "value": depth,
                "label": analysis_depth_label(depth, offers),
                "offers": offers,
            }
            for depth in features.open_depths()
            for offers in [sizes[depth]]
        ],
        "default_depth": features.open_depth("standard"),
        "max_pdf_mb": ANALYSIS_JOB_MAX_PDF_BYTES // (1024 * 1024),
    }


def _backup_keep_days() -> int:
    try:
        return int(get_secret("BACKUP_KEEP_DAYS", "14"))
    except ValueError:
        return 14


@router.get("/meta/features")
def closed_features() -> dict[str, Any]:
    """Parts of the site closed for a while: the interface takes them out of its menus."""
    return {"closed": features.for_interface()}


@router.get("/meta/sign-in")
def sign_in_options() -> dict[str, bool]:
    return {"google": google_configured()}


@router.get("/meta/privacy")
def privacy_facts() -> dict[str, Any]:
    """What the privacy page must say about this server: who runs it, services used, durations."""
    in_use = [one for name, one in SERVICES.items() if collect_raw_provider_api_keys(name) or name == MINOR_SERVICE and keys_of(name)]
    return {
        "operator_name": get_secret("PRIVACY_OPERATOR_NAME"),
        "contact_email": get_secret("PRIVACY_CONTACT_EMAIL"),
        "ai_services": [one.legal_name for one in in_use],
        "ai_services_in_europe": [one.legal_name for one in in_use if one.in_europe],
        "google_sign_in": google_configured(),
        "analysis_retention_months": ANALYSIS_RETENTION_MONTHS,
        "company_retention_months": COMPANY_RETENTION_MONTHS,
        "report_retention_months": REPORT_RETENTION_MONTHS,
        "school_retention_months": SCHOOL_RETENTION_MONTHS,
        "school_outcome_months": SCHOOL_OUTCOME_MONTHS,
        "ai_cache_days": AI_CACHE_DAYS,
        "backup_days": _backup_keep_days(),
        "inactive_account_months": INACTIVE_ACCOUNT_MONTHS,
    }


@router.get("/meta/legal")
def legal_notice() -> dict[str, str]:
    """Publisher and host shown on the legal notice page. Empty values are not displayed."""
    return {
        "operator_name": get_secret("PRIVACY_OPERATOR_NAME"),
        "contact_email": get_secret("PRIVACY_CONTACT_EMAIL"),
        "address": get_secret("LEGAL_ADDRESS"),
        "phone": get_secret("LEGAL_PHONE"),
        "host": get_secret("LEGAL_HOST"),
        "publisher": get_secret("LEGAL_PUBLISHER"),
    }


@router.get("/geo/fr/regions")
def france_regions() -> list[dict[str, Any]]:
    return [
        {
            "name": region,
            "departments": [{"code": code, "name": name} for code, name in departments],
        }
        for region, departments in FRANCE_REGIONS.items()
    ]


@lru_cache(maxsize=128)
def _communes(code: str) -> tuple[str, ...]:
    return fetch_commune_names(code)


@router.get("/geo/fr/departments/{code}/communes")
def france_communes(code: str) -> list[str]:
    code = code.strip().upper()
    if code not in _DEPARTMENT_CODES:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Département inconnu")
    names = _communes(code)
    if not names:
        # Do not cache an upstream failure (geo.api.gouv.fr down or unreachable).
        _communes.cache_clear()
    return list(names)


@router.get("/geo/fr/cities")
def france_cities(q: str = Query("", max_length=80)) -> list[dict[str, Any]]:
    """Communes whose name or postal code is being typed, with the department and the region they are in."""
    return [
        {
            "name": name,
            "department": {"code": code, "name": _DEPARTMENT_NAMES[code], "region": find_region_for_department_code(code)},
        }
        for name, code in french_cities_like(q)
    ]


def _known_country(country: str) -> str:
    name = normalize_country_name(country)
    if name not in COUNTRY_OPTIONS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pays inconnu")
    return name


@router.get("/geo/countries/{country}")
def country_geo(country: str) -> dict[str, Any]:
    """Zones offered for a country other than France (regions, states, cantons…)."""
    name = _known_country(country)
    schema = country_geo_schema(name) or {}
    return {
        "country": name,
        "level1_label": schema.get("level1_label", ""),
        "level1_options": list(schema.get("level1_options") or []),
        "level2_label": schema.get("level2_label", ""),
        "level2_options": list(schema.get("level2_options") or []),
    }


@router.get("/geo/countries/{country}/cities")
def country_cities(
    country: str,
    level1: list[str] = Query(default=[]),
    level2: list[str] = Query(default=[]),
) -> list[str]:
    """City names of the selected zones, or of the whole country without zones."""
    name = _known_country(country)
    zones = [z.strip() for z in level1 if z.strip()] or [""]
    subzones = [z.strip() for z in level2 if z.strip()] or [""]
    names: set[str] = set()
    for zone in zones:
        for sub in subzones:
            names.update(fetch_cities_for_zone(name, zone, sub))
    return sorted(names, key=str.casefold)
