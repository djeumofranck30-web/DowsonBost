"""Offers of the European public employment services that open them to everyone, without a key.

- Belgium: Le Forem, open data (CC BY-SA 4.0). Wallonia first, with offers of Brussels and
  Flanders. It gives a summary of each offer; the full text stays on its site.
- Sweden: JobSearch API of Arbetsförmedlingen, made for job boards.

France has its own module (``france_travail.py``). The other services were left out on
purpose: the German one forbids it, the Finnish one gives a key on request only, and EURES
is open to its members only.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Callable

import requests

from world_geo import country_geo_schema

FOREM_URL = (
    "https://leforem-digitalwallonia.opendatasoft.com/api/explore/v2.1/catalog/datasets/"
    "offres-d-emploi-forem/records"
)
SWEDEN_URL = "https://jobsearch.api.jobtechdev.se/search"
SWEDEN_ID = "i46j_HmG_v64"  # Sweden in the list of countries of this API
TIMEOUT_SEC = 20
MAX_OFFERS = 100  # the most one request returns, for both

# Regions of Belgium: European code -> name in the forms.
_BELGIAN_REGIONS = {"BE1": "Bruxelles-Capitale", "BE2": "Flandre", "BE3": "Wallonie"}
# Added to every query by ``job_filters.enrich_search_query``; no title holds them.
_CONTRACT_WORDS = {"alternance", "stage", "cdd", "cdi", "interim", "freelance", "mission", "consultant", "contract"}


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text or "")
    return "".join(char for char in folded if not unicodedata.combining(char)).lower().strip()


def _title_words(query: str) -> str:
    words = re.findall(r"[^\W_][\w+#.]*", query)
    return " ".join(word for word in words if _plain(word) not in _CONTRACT_WORDS)


def _place(location: str) -> str:
    """« Liège, Belgique » -> « Liège »; empty for the country as a whole."""
    parts = [part.strip() for part in location.split(",") if part.strip()]
    if not parts or _plain(parts[0]) in {"belgique", "suede"}:
        return ""
    return parts[0]


def _oldest(max_age_days: int) -> str:
    return (date.today() - timedelta(days=max_age_days)).isoformat() if max_age_days > 0 else ""


def _belgian_contract(label: str) -> str:
    text = _plain(label)
    for word, contract in (
        ("stagiaire", "Stage"),
        ("independant", "Freelance"),
        ("interim", "Intérim"),
        ("indeterminee", "CDI"),
        ("statutaire", "CDI"),
        ("determinee", "CDD"),
        ("remplacement", "CDD"),
        ("journali", "CDD"),
    ):
        if word in text:
            return contract
    return ""


def _belgian_offer(offer: dict[str, Any]) -> dict[str, Any]:
    codes = offer.get("lieuxtravailregionnuts") or []
    region = next((_BELGIAN_REGIONS[code] for code in codes if code in _BELGIAN_REGIONS), "")
    towns = ", ".join(str(town).title() for town in (offer.get("lieuxtravaillocalite") or [])[:3])
    provinces = [
        str(name) for name in offer.get("lieuxtravailregion") or [] if str(name).startswith("Province")
    ]
    contract = _belgian_contract(str(offer.get("typecontrat") or ""))
    details = (
        ("Métier", offer.get("metier")),
        ("Contrat", contract or offer.get("typecontrat")),
        ("Régime de travail", offer.get("regimetravail")),
        ("Expérience", offer.get("experiencerequise")),
        ("Études", offer.get("niveauxetudes")),
        ("Langues", offer.get("langues")),
        ("Permis de conduire", offer.get("permisdeconduire")),
        ("Secteur", offer.get("secteurs")),
        ("Lieu", provinces),
    )
    lines = [
        f"{label} : {', '.join(map(str, value)) if isinstance(value, list) else value}"
        for label, value in details
        if value
    ]
    return {
        "title": str(offer.get("titreoffre") or "N/A").strip(),
        "company": str(offer.get("nomemployeur") or "N/A").strip(),
        "location": ", ".join(part for part in (towns, region, "Belgique") if part),
        "description": "\n".join([*lines, "Résumé : l'annonce complète est sur le site du Forem."]),
        "url": str(offer["url"]),
        "contract_type": contract,
        "source": "Le Forem",
        "published_at": offer.get("datedebutdiffusion") or "",
    }


def _search_belgium(words: str, place: str, max_age_days: int) -> list[dict[str, Any]]:
    # Only letters, digits, + # . and - reach the query language of the site.
    title = re.sub(r"[^\w+#. -]", " ", words)
    town = re.sub(r"[^\w -]", " ", place)
    where = [f'search(titreoffre, "{title}")']
    region = next((code for code, name in _BELGIAN_REGIONS.items() if _plain(name) == _plain(place)), "")
    if region:
        where.append(f'lieuxtravailregionnuts = "{region}"')
    elif town:
        where.append(f'(search(lieuxtravaillocalite, "{town}") or search(lieuxtravailregion, "{town}"))')
    else:
        where.append('lieuxtravailregionnuts = "BE"')
    if oldest := _oldest(max_age_days):
        where.append(f"datedebutdiffusion >= date'{oldest}'")
    response = requests.get(
        FOREM_URL,
        params={"where": " and ".join(where), "order_by": "datedebutdiffusion desc", "limit": MAX_OFFERS},
        timeout=TIMEOUT_SEC,
    )
    response.raise_for_status()
    return [_belgian_offer(offer) for offer in response.json().get("results") or [] if offer.get("url")]


def _swedish_offer(offer: dict[str, Any]) -> dict[str, Any]:
    def label(field: str) -> str:
        return str((offer.get(field) or {}).get("label") or "")

    place = offer.get("workplace_address") or {}
    town = str(place.get("municipality") or place.get("city") or "").strip().title()
    # « Stockholms län » is « Stockholm » in the forms.
    county = str(place.get("region") or "")
    names = (country_geo_schema("Suede") or {}).get("level1_options") or []
    region = next((name for name in names if county.startswith(name)), county)
    if label("duration") == "Tills vidare" or label("employment_type").startswith("Tillsvidare"):
        contract = "CDI"
    else:
        contract = "CDD" if label("duration") or label("employment_type") else ""
    text = str((offer.get("description") or {}).get("text") or "").strip()
    return {
        "title": str(offer.get("headline") or "N/A").strip(),
        "company": str((offer.get("employer") or {}).get("name") or "N/A").strip(),
        "location": ", ".join(part for part in (town, region, "Suède") if part),
        "description": f"{text}\n\nContrat : {contract}" if contract else text,
        "url": str(offer["webpage_url"]),
        "contract_type": contract,
        "source": "Arbetsförmedlingen",
        "published_at": offer.get("publication_date") or "",
    }


def _search_sweden(words: str, place: str, max_age_days: int) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "q": f"{words} {place}".strip(),
        "country": SWEDEN_ID,
        "limit": MAX_OFFERS,
    }
    if oldest := _oldest(max_age_days):
        params["published-after"] = f"{oldest}T00:00:00"
    response = requests.get(
        SWEDEN_URL, params=params, headers={"Accept": "application/json"}, timeout=TIMEOUT_SEC
    )
    response.raise_for_status()
    return [_swedish_offer(offer) for offer in response.json().get("hits") or [] if offer.get("webpage_url")]


_SERVICES: dict[str, Callable[[str, str, int], list[dict[str, Any]]]] = {
    "be": _search_belgium,
    "se": _search_sweden,
}
COUNTRIES = frozenset(_SERVICES)


def search_offers(query: str, location: str, code: str, *, max_age_days: int = 0) -> list[dict[str, Any]]:
    """Offers of the service of this country (ISO code in lowercase)."""
    words = _title_words(query)
    service = _SERVICES.get(code)
    return service(words, _place(location), max_age_days) if service and words else []
