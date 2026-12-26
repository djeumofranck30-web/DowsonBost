"""Is an offer still online? Asked when the candidate is about to apply.

The recruiting software and France Travail say it for sure. Elsewhere the page is
read: a missing page, a closing date gone by or a clear sentence means closed.
Anything else is « unknown », and the candidate is told nothing.
"""

from __future__ import annotations

import html
import json
import re
from datetime import date
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

import requests

from company_boards import GREENHOUSE_BOARDS
from config import get_secret
from france_travail import offer_is_online
from job_filters import normalize_text
from job_providers import has_official_france_travail, provider_secrets_from_getter
from observability import get_logger
from services.application import _PAGE_FETCH_HEADERS

logger = get_logger(__name__)

OPEN, CLOSED, UNKNOWN = "open", "closed", "unknown"
TIMEOUT_SEC = 6
_PAGE_LIMIT = 600_000

_FRANCE_TRAVAIL = re.compile(r"francetravail\.fr/offres/recherche/detail/(\w+)", re.I)
_LEVER = re.compile(r"^https?://jobs\.lever\.co/([\w.-]+)/([\w-]{20,})", re.I)
_SMARTRECRUITERS = re.compile(r"^https?://jobs\.smartrecruiters\.com/([\w.-]+)/(\d+)", re.I)
_GREENHOUSE = re.compile(r"^https?://(?:job-)?boards\.greenhouse\.io/([\w-]+)/jobs/(\d+)", re.I)
_JSON_LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.I | re.S)
_NOT_READ = re.compile(r"<(script|style|template|noscript)\b.*?</\1>|<[^>]+>", re.I | re.S)
# Without accents. Each sentence speaks of this offer, not of offers in general.
_GONE = re.compile(
    r"\b(?:cette (?:offre|annonce)(?: d.emploi)?|l.offre (?:d.emploi )?(?:que vous \w+|demandee))"
    r" (?:n.est (?:malheureusement )?plus (?:disponible|en ligne|active|d.actualite)|n.existe plus"
    r"|a expire|est (?:expiree|pourvue|cloturee|fermee))"
    r"|\bthis (?:job|position|posting|vacancy|role|job posting|job offer|job ad)"
    r" (?:is no longer|has expired|has been (?:filled|closed|removed)|is closed)"
    r"|\bthe job (?:you are looking for|you requested) is no longer"
    r"|\bno longer accepting applications"
    r"|\bdiese (?:stelle|stellenanzeige|anzeige) ist (?:leider )?nicht mehr"
    r"|\besta oferta (?:ya no (?:esta|existe)|ha (?:caducado|expirado))"
    r"|\bquest.offerta non e piu|\bquesta offerta (?:non e piu|e scaduta)"
    r"|\besta (?:vaga|oferta) (?:ja nao esta|nao esta mais|expirou)"
)


def _from_software(address: str) -> str:
    """Public address of one offer in the recruiting software: 404 once it is closed."""
    try:
        response = requests.get(address, timeout=TIMEOUT_SEC)
    except requests.RequestException:
        return UNKNOWN
    if response.status_code in (404, 410):
        return CLOSED
    if not response.ok:
        return UNKNOWN
    offer = response.json()
    # SmartRecruiters may keep a closed offer readable.
    return CLOSED if isinstance(offer, dict) and offer.get("active") is False else OPEN


def _software_address(url: str, company: str) -> str:
    if found := _LEVER.match(url):
        return f"https://api.lever.co/v0/postings/{found[1]}/{found[2]}"
    if found := _SMARTRECRUITERS.match(url):
        return f"https://api.smartrecruiters.com/v1/companies/{found[1]}/postings/{found[2]}"
    if found := _GREENHOUSE.match(url):
        token, number = found.groups()
    else:
        # Greenhouse offers shown on the own site of the company.
        number = parse_qs(urlparse(url).query).get("gh_jid", [""])[0]
        token = next((ident for ident, name in GREENHOUSE_BOARDS if name == company), "")
    if token and number.isdigit():
        return f"https://boards-api.greenhouse.io/v1/boards/{quote(token)}/jobs/{number}"
    return ""


def _postings(page: str) -> list[dict[str, Any]]:
    """``JobPosting`` data of a page, the one Google reads."""
    found: list[dict[str, Any]] = []
    for block in _JSON_LD.findall(page):
        try:
            waiting = [json.loads(block)]
        except ValueError:
            continue
        while waiting:
            item = waiting.pop()
            if isinstance(item, list):
                waiting.extend(item)
            elif isinstance(item, dict):
                waiting.extend(item.get("@graph") or [])
                if item.get("@type") == "JobPosting":
                    found.append(item)
    return found


def _from_page(url: str) -> str:
    try:
        response = requests.get(url, timeout=TIMEOUT_SEC, headers=_PAGE_FETCH_HEADERS)
    except requests.RequestException:
        return UNKNOWN
    if response.status_code in (404, 410):
        return CLOSED
    if not response.ok:
        return UNKNOWN
    page = response.text[:_PAGE_LIMIT]
    # A page may also describe similar offers: only one posting is surely this offer.
    postings = _postings(page)
    if len(postings) == 1:
        until = str(postings[0].get("validThrough") or "")[:10]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", until):
            return CLOSED if until < date.today().isoformat() else OPEN
    text = normalize_text(html.unescape(_NOT_READ.sub(" ", page)))
    return CLOSED if _GONE.search(text) else UNKNOWN


def _check_link(url: str, company: str) -> str:
    if not url.startswith(("http://", "https://")):
        return UNKNOWN
    if found := _FRANCE_TRAVAIL.search(url):
        secrets = provider_secrets_from_getter(get_secret)
        if has_official_france_travail(secrets):
            online = offer_is_online(
                found[1], secrets["france_travail_client_id"], secrets["france_travail_client_secret"]
            )
            return UNKNOWN if online is None else OPEN if online else CLOSED
    address = _software_address(url, company)
    return _from_software(address) if address else _from_page(url)


def check_offer(job: dict[str, Any]) -> str:
    """``open``, ``closed`` or ``unknown``. Never raises.

    The link shown to the candidate decides; the other sites only when it says nothing.
    """
    links = [job.get("apply_url") or job.get("url"), *(copy.get("url") for copy in job.get("other_sources") or [])]
    for link in dict.fromkeys(str(link).strip() for link in links if link):
        try:
            answer = _check_link(link, str(job.get("company") or ""))
        except Exception:  # noqa: BLE001 — the candidate can always apply
            logger.warning("Offer not checked", exc_info=True)
            continue
        if answer != UNKNOWN:
            return answer
    return UNKNOWN
