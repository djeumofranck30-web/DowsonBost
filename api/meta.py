"""Public reference data for the web interface: form options and French geography."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status

from france_geo import FRANCE_REGIONS, fetch_commune_names
from config import get_secret
from constants import ANALYSIS_DEPTH_OPTIONS, ANALYSIS_DEPTH_POOL
from i18n import analysis_depth_label, experience_label, job_age_label, sector_label, t
from job_providers import (
    JOB_PROVIDER_ALL,
    JOB_PROVIDER_LABELS,
    configured_providers,
    default_job_provider,
    provider_secrets_from_getter,
)
from persistence import APPLICATION_STATUSES
from job_filters import (
    CONTRACT_TYPES,
    EXPERIENCE_LEVELS,
    JOB_MAX_AGE_DAYS_OPTIONS,
    SECTOR_OPTIONS,
    WORK_MODES,
)
from world_geo import COUNTRY_OPTIONS

router = APIRouter(tags=["meta"])

_DEPARTMENT_CODES = {code for departments in FRANCE_REGIONS.values() for code, _ in departments}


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
        "languages": ["fr", "en"],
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
    providers = ([JOB_PROVIDER_ALL] if len(available) > 1 else []) + available
    return {
        "providers": [
            {"value": key, "label": JOB_PROVIDER_LABELS.get(key, key)} for key in providers
        ],
        "default_provider": default_job_provider(secrets=secrets),
        "depths": [
            {
                "value": depth,
                "label": analysis_depth_label(depth),
                "offers": ANALYSIS_DEPTH_POOL[depth],
            }
            for depth in ANALYSIS_DEPTH_OPTIONS
        ],
        "default_depth": "standard",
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
