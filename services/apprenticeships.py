"""Work-study offers of the country of the candidate: those of the companies of DowsonBost, then those collected in advance.

Free for every candidate. Only the sources of ``services.offer_store`` are read, because their terms
allow it. « La bonne alternance » is left out on purpose: its API is refused to services with a paid
option for candidates, even when the work-study offers stay free.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import Query

from job_filters import normalize_text
from services.company_offers import open_offers
from services.offer_browse import MAX_PLACES_TEXT, Ready, fitting, one_page, place_fits, ready_offers, recent, title_fits, title_matches
from services.offer_store import work_study_offers
from services.shared_reads import shared_list
from services.travel import journeys

CONTRACT = "Alternance"

# Words that start in the title, without accents. An offer may be in two domains, or in none.
_DOMAIN_WORDS = {
    "sales": r"vend|vente|commerc|magasin|boutique|conseill|caiss|sales|business dev|achet|achats?\b|merchandis|retail|relation client",
    "finance": r"compta|financ|gestion\b|audit|banqu|bancaire|assuranc|tresor|paie\b|fisca|accountant|credit",
    "tech": r"informati|developpeu|developer|developpement (?:web|logiciel|appli|informati)|logiciel|data|cyber|reseau|systemes?\b|devops|web|software|cloud|full ?stack|front|back|\bia\b|support it",
    "office": r"assistan|rh\b|ressources humaines|recrut|secretar|administrat|juri|droit|formation|human resources|\bhr\b|office manager",
    "communication": "communic|marketing|graphi|design|media|digital|evenement|redact|journalis|seo|content|creat|motion",
    "industry": r"industri|mainten|technicien|mecan|usin|soud|chaudronn|production|qualite|qhse|hse\b|electro|automati|operateur|ingenieur|methodes|energ",
    "building": "batiment|btp|macon|electricien|plomb|chauffag|menuis|peintre|couvr|travaux|chantier|genie civil|conduct|architect|charpent|carrel|immobil",
    "food": r"cuisin|restaur|serveu|barman|barista|patiss|boulang|bouch|hotel|reception|tourism|traiteur|equipier|salle\b",
    "logistics": r"logisti|transport|chauffeur|cariste|entrepot|supply|magasinier|prepar\w* de command|livr|exploitation|douan|approvision",
    "care": "soign|infirm|sante|medic|pharma|sanitaire|petite enfance|auxiliaire|educat|social|coiff|esthet|sport|animat|dietet|optic",
}
_DOMAINS = {name: re.compile(rf"\b(?:{words})") for name, words in _DOMAIN_WORDS.items()}


@dataclass
class Filters:
    title: str = Query("", max_length=160)
    place: str = Query("", max_length=MAX_PLACES_TEXT)
    domain: Literal["", "sales", "finance", "tech", "office", "communication", "industry", "building", "food", "logistics", "care"] = Query("")
    days: int = Query(0, ge=0, le=365)
    page: int = Query(1, ge=1, le=1000)


def in_domain(title: str, domain: str) -> bool:
    return not domain or bool(_DOMAINS[domain].search(normalize_text(title)))


def narrowed(offers: list[Ready], title: str, domain: str) -> list[Ready]:
    return [
        offer
        for offer in offers
        if in_domain(offer.view["title"], domain) and (not title or title_matches(offer.view["title"], title))
    ]


def _collected(title: str, domain: str) -> list[Ready]:
    """Of the career sites, shared by everyone who searches this."""
    title = " ".join(title.lower().split())
    every = shared_list("work-study", lambda: ready_offers(work_study_offers()))
    if not (title or domain):
        return every
    return shared_list(("work-study", title, domain), lambda: narrowed(every, title, domain))


def browse(filters: Filters, user: dict[str, Any]) -> dict[str, Any]:
    """One page, the offers of DowsonBost first. Outside France the internships are there too: work-study is rarer."""
    country = str(user.get("country") or "France")
    if country != "France":
        from services import student_offers

        abroad = student_offers.Filters(**vars(filters), contract=list(student_offers.STUDENT_CONTRACTS))
        return student_offers.browse(abroad, country, user)
    ours = [
        offer
        for offer in open_offers()
        if offer["contract_type"] == CONTRACT
        and offer["country"] == "France"
        and in_domain(offer["title"], filters.domain)
        and recent(offer, filters.days)
        and place_fits(" ".join(str(offer.get(key) or "") for key in ("city", "region", "country")), filters.place)
        and (not filters.title.strip() or title_fits(offer, filters.title))
    ]
    elsewhere = fitting(
        _collected(filters.title, filters.domain), place=filters.place, days=filters.days, contracts=[CONTRACT]
    )
    return one_page(ours, elsewhere, filters.page, user, journeys(int(user["id"])))
