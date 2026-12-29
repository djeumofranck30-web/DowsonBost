"""Offers a school sends to its students, whatever the contract.

Those of the companies of DowsonBost come first. The career sites follow: the work-study offers and the
internships at any time, and every contract once a job is asked for (without one, that would be
every offer of the country).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Query

from services import apprenticeships
from services.apprenticeships import in_domain, narrowed
from services.company_offers import open_offers
from services.offer_browse import (
    Ready,
    fitting,
    one_page,
    place_fits,
    ready_offers,
    recent,
    title_fits,
    titled_ready,
)
from services.offer_store import student_contract_offers
from services.shared_reads import shared_list
from services.travel import journeys

COUNTRY = "France"
STUDENT_CONTRACTS = ("Alternance", "Stage")


@dataclass
class Filters(apprenticeships.Filters):
    contract: list[str] = Query(default_factory=list, max_length=10)


def _every_student_offer(country: str) -> list[Ready]:
    """Work-study offers and internships of the career sites."""
    from job_providers import known_country_codes

    def read() -> list[Ready]:
        jobs = [job for code in known_country_codes([country]) for job in student_contract_offers(code.upper())]
        return [offer for offer in ready_offers(jobs) if offer.view["contract_type"] in STUDENT_CONTRACTS]

    return shared_list(("students", country), read)


def _collected(title: str, domain: str, country: str, students: bool) -> list[Ready]:
    """Of the career sites, newest first, shared by everyone who searches this."""
    title = " ".join(title.lower().split())

    def read() -> list[Ready]:
        named = narrowed(titled_ready(title, [country]), "", domain) if title else []
        found = named + (narrowed(_every_student_offer(country), title, domain) if students else [])
        return sorted(found, key=lambda offer: offer.view["published_at"], reverse=True)

    if title or domain:
        return shared_list(("school", title, domain, country, students), read)
    return _every_student_offer(country) if students else []


def browse(filters: Filters, country: str = COUNTRY, user: dict[str, Any] | None = None) -> dict[str, Any]:
    """One page, the offers of DowsonBost first, in the country of the school or of the candidate."""
    ours = [
        offer
        for offer in open_offers()
        if offer["country"] == country
        and (not filters.contract or offer["contract_type"] in filters.contract)
        and in_domain(offer["title"], filters.domain)
        and recent(offer, filters.days)
        and place_fits(" ".join(str(offer.get(key) or "") for key in ("city", "region", "country")), filters.place)
        and (not filters.title.strip() or title_fits(offer, filters.title))
    ]
    students = not filters.contract or bool(set(filters.contract) & set(STUDENT_CONTRACTS))
    elsewhere = fitting(
        _collected(filters.title, filters.domain, country, students),
        place=filters.place, days=filters.days, contracts=filters.contract,
    )
    if user is None:
        return one_page(ours, elsewhere, filters.page, None)
    return one_page(ours, elsewhere, filters.page, user, journeys(int(user["id"])))
