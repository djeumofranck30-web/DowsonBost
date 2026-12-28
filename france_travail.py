"""Official France Travail job API (« Offres d'emploi v2 »).

Free, but the access is granted on request on https://francetravail.io. It
answers for France only. Without these keys the app reads francetravail.fr
through SerpApi instead.
"""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from typing import Any

import requests

from france_geo import FRANCE_REGIONS
from observability import get_logger

logger = get_logger(__name__)

TOKEN_URL = "https://entreprise.francetravail.fr/connexion/oauth2/access_token?realm=%2Fpartenaire"
SEARCH_URL = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/search"
# Answers 204 for an offer that was withdrawn.
DETAIL_URL = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/{}"
OFFER_URL = "https://candidat.francetravail.fr/offres/recherche/detail/{}"
SCOPE = "api_offresdemploiv2 o2dsoffre"
TIMEOUT_SEC = 20
MAX_OFFERS = 150  # the most one request returns
MAX_PAGES = 20  # the API stops at 3,000 offers for one search
MAX_KEYWORDS = 7
PAUSE_SEC = 0.2  # the API allows 10 calls per second, shared with the analyses
DEPARTMENTS_PER_REQUEST = 5
PUBLISHED_WITHIN_DAYS = (1, 3, 7, 14, 31)
CONTRACT_CODES = {"CDI": "CDI", "CDD": "CDD", "Intérim": "MIS"}
CONTRACT_NAMES = {code: name for name, code in CONTRACT_CODES.items()}
_SMALL_WORDS = {"de", "du", "des", "la", "le", "les", "en", "et", "ou", "un", "une", "pour", "sur", "hf", "fh"}

_token_lock = threading.Lock()
_token: dict[str, Any] = {"value": "", "client": "", "expires_at": 0.0}


def _plain(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def departments_for(location: str) -> list[str]:
    """Department codes of « Gironde, France » or « Occitanie, France », empty when unknown."""
    place = _plain(location.split(",", 1)[0])
    for region, departments in FRANCE_REGIONS.items():
        if place == _plain(region):
            return [code for code, _name in departments]
        for code, name in departments:
            if place in {_plain(name), code.lower()}:
                return [code]
    return []


def _access_token(client_id: str, client_secret: str, *, renew: bool = False) -> str:
    """Token shared by the searches of this process until it expires."""
    with _token_lock:
        usable = _token["client"] == client_id and time.monotonic() < _token["expires_at"]
        if usable and not renew:
            return str(_token["value"])
        response = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
                "scope": SCOPE,
            },
            timeout=TIMEOUT_SEC,
        )
        if not response.ok:
            raise RuntimeError(
                f"France Travail refuse les clés (HTTP {response.status_code}). Vérifiez "
                "FRANCE_TRAVAIL_CLIENT_ID et FRANCE_TRAVAIL_CLIENT_SECRET, et que votre "
                "application est abonnée à « Offres d'emploi v2 »."
            )
        payload = response.json()
        lifetime = float(payload.get("expires_in") or 0)
        _token.update(
            value=str(payload["access_token"]),
            client=client_id,
            expires_at=time.monotonic() + max(0.0, lifetime - 60),
        )
        return str(_token["value"])


def _area(place: dict[str, Any]) -> str:
    """Department code of « 33 - Bordeaux », or of the postal code."""
    stated = re.match(r"(\d{2,3}|2[AB]) - ", str(place.get("libelle") or ""))
    if stated:
        return stated.group(1)
    code = str(place.get("codePostal") or "")
    return code[: 3 if code.startswith(("97", "98")) else 2]


def _job_from_offer(offer: dict[str, Any]) -> dict[str, Any]:
    company = offer.get("entreprise") or {}
    place = offer.get("lieuTravail") or {}
    salary = str((offer.get("salaire") or {}).get("libelle") or "").strip()
    experience = str(offer.get("experienceLibelle") or "").strip()
    details = [
        str(offer.get("description") or "").strip(),
        f"Expérience : {experience}" if experience else "",
        f"Salaire : {salary}" if salary else "",
    ]
    code = str(offer.get("typeContrat") or "")
    # « 33 - Bordeaux » + 33000: the geographic filters read the postal code.
    label = re.sub(r"^\w{2,3} - ", "", str(place.get("libelle") or "")).strip()
    location = ", ".join(part for part in (label, str(place.get("codePostal") or ""), "France") if part)
    return {
        "title": str(offer.get("intitule") or "N/A").strip(),
        "company": str(company.get("nom") or "N/A").strip(),
        "location": location,
        "description": "\n\n".join(part for part in details if part),
        "url": OFFER_URL.format(offer["id"]),
        "contract_type": "Alternance" if offer.get("alternance") else CONTRACT_NAMES.get(code, code),
        "source": "France Travail",
        "published_at": offer.get("dateCreation") or "",
        "_accessible": bool(offer.get("accessibleTH") or company.get("entrepriseAdaptee")),
    }


def search_words(query: str, contract_type: str = "") -> list[str]:
    """Words the API is asked for."""
    words = [word for word in re.findall(r"[^\W_][\w+#.]*", query) if _plain(word) not in _SMALL_WORDS]
    if contract_type.strip() == "Alternance":
        words.append("alternance")
    return [word for word in dict.fromkeys(words) if len(word) >= 2][:MAX_KEYWORDS]


def search_key(words: list[str]) -> str:
    """Name of this search among the offers collected in advance."""
    return "france_travail:" + ",".join(sorted({word.lower() for word in words}))


def _search_page(params: dict[str, Any], client_id: str, client_secret: str) -> requests.Response:
    for renew in (False, True):  # one retry when the token was revoked early
        token = _access_token(client_id, client_secret, renew=renew)
        response = requests.get(
            SEARCH_URL,
            params=params,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=TIMEOUT_SEC,
        )
        if response.status_code != 401:
            break
    return response


def offer_is_online(offer_id: str, client_id: str, client_secret: str) -> bool | None:
    """None when the service does not answer."""
    try:
        token = _access_token(client_id, client_secret)
        response = requests.get(
            DETAIL_URL.format(offer_id),
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=TIMEOUT_SEC,
        )
    except (requests.RequestException, RuntimeError):
        return None
    if response.status_code in (204, 404):
        return False
    return True if response.status_code == 200 else None


def _without_contact(text: str) -> str:
    """The licence of the API covers the offers, not the contact details written in them."""
    text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[e-mail sur l'annonce]", text)
    return re.sub(r"(?<!\d)(?:\+33|0033|0)[ .-]?[1-9](?:[ .-]?\d{2}){4}(?!\d)", "[téléphone sur l'annonce]", text)


def collect_offers(words: list[str], client_id: str, client_secret: str) -> tuple[list[dict[str, Any]], bool]:
    """Every offer of the last month for these words in France, and whether it is really every one."""
    jobs: list[dict[str, Any]] = []
    for page in range(MAX_PAGES):
        first = page * MAX_OFFERS
        params = {
            "motsCles": ",".join(words),
            "range": f"{first}-{first + MAX_OFFERS - 1}",
            "sort": 1,
            "publieeDepuis": PUBLISHED_WITHIN_DAYS[-1],
        }
        response = _search_page(params, client_id, client_secret)
        if response.status_code == 204:
            return jobs, True
        if not response.ok:
            raise RuntimeError(f"France Travail answered {response.status_code}: {response.text[:200]}")
        offers = response.json().get("resultats") or []
        for offer in offers:
            if offer.get("id"):
                job = _job_from_offer(offer)
                job.update(
                    description=_without_contact(job["description"]),
                    _area=_area(offer.get("lieuTravail") or {}),
                    _country="FR",
                )
                jobs.append(job)
        if len(offers) < MAX_OFFERS:
            return jobs, True
        time.sleep(PAUSE_SEC)
    return jobs, False


def search_offers(
    query: str,
    location: str,
    client_id: str,
    client_secret: str,
    *,
    contract_type: str = "",
    max_age_days: int = 0,
) -> list[dict[str, Any]]:
    """Offers of France Travail and its partners, newest first."""
    contract = contract_type.strip()
    words = search_words(query, contract)
    if not words:
        return []
    params: dict[str, Any] = {
        "motsCles": ",".join(words),
        "range": f"0-{MAX_OFFERS - 1}",
        "sort": 1,
    }
    if contract in CONTRACT_CODES:
        params["typeContrat"] = CONTRACT_CODES[contract]
    window = next((days for days in PUBLISHED_WITHIN_DAYS if days >= max_age_days), 0)
    if max_age_days > 0 and window:
        params["publieeDepuis"] = window

    departments = departments_for(location)
    groups = [
        departments[start : start + DEPARTMENTS_PER_REQUEST]
        for start in range(0, len(departments), DEPARTMENTS_PER_REQUEST)
    ] or [[]]
    jobs: list[dict[str, Any]] = []
    for group in groups:
        where = {"departement": ",".join(group)} if group else {}
        response = _search_page({**params, **where}, client_id, client_secret)
        if response.status_code == 204:  # nothing matches
            continue
        if not response.ok:
            logger.warning("France Travail answered %s: %s", response.status_code, response.text[:200])
            break
        offers = response.json().get("resultats") or []
        jobs.extend(_job_from_offer(offer) for offer in offers if offer.get("id"))
    return jobs
