"""Official French register of companies (public API "Recherche d'entreprises", free, no key)."""

from __future__ import annotations

from typing import Any

import requests

from job_filters import normalize_text
from observability import get_logger

logger = get_logger(__name__)

REGISTRY_URL = "https://recherche-entreprises.api.gouv.fr/search"
TIMEOUT_SECONDS = 8


def look_up_siret(siret: str) -> dict[str, Any]:
    """``state``: "found", "closed", "missing", or "unavailable" when the register does not answer."""
    try:
        response = requests.get(REGISTRY_URL, params={"q": siret, "per_page": 5}, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        results = response.json().get("results") or []
    except (requests.RequestException, ValueError, AttributeError) as exc:
        logger.warning("Company register unavailable: %s", exc)
        return {"state": "unavailable"}
    for company in results:
        places = [company.get("siege") or {}, *(company.get("matching_etablissements") or [])]
        place = next((item for item in places if item.get("siret") == siret), None)
        if place:
            closed = "F" in (place.get("etat_administratif"), company.get("etat_administratif")) or (
                company.get("etat_administratif") == "C"
            )
            return {
                "state": "closed" if closed else "found",
                "name": str(company.get("nom_complet") or company.get("nom_raison_sociale") or ""),
                "address": str(place.get("adresse") or ""),
            }
    return {"state": "missing"}


def same_name(declared: str, official: str) -> bool:
    """"Acme" and "ACME SAS (ACME)" are the same company."""
    left, right = (set(normalize_text(name).replace("(", " ").replace(")", " ").split()) for name in (declared, official))
    legal_forms = set(
        "sas sasu sarl eurl sa sci snc srl bv nv gmbh ag ug kg spa sl slu lda ab oy oyj aps as doo sro ltd".split()
    )
    return bool(left - legal_forms) and left - legal_forms <= right
