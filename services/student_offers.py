"""Offers a school sends to its students, whatever the contract.

Those of the companies of DowsonBost come first. The career sites follow: the work-study offers and the
internships at any time, and every contract once a job is asked for (without one, that would be
every offer of the country).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Query

from job_filters import parse_job_published_at
from services import apprenticeships
from services.apprenticeships import in_domain
from services.company_offers import open_offers
from services.offer_browse import (
    collected_views,
    contract_of,
    one_page,
    place_fits,
    recent_enough,
    title_fits,
    titled_offers,
)
from services.offer_store import student_contract_offers

COUNTRY = "France"
STUDENT_CONTRACTS = ("Alternance", "Stage")


@dataclass
class Filters(apprenticeships.Filters):
    contract: list[str] = Query(default_factory=list, max_length=10)


def browse(filters: Filters, country: str = COUNTRY) -> dict[str, Any]:
    """One page, the offers of DowsonBost first, in the country of the school."""
    from job_providers import known_country_codes

    ours = [
        offer
        for offer in open_offers()
        if offer["country"] == country
        and (not filters.contract or offer["contract_type"] in filters.contract)
        and in_domain(offer["title"], filters.domain)
        and recent_enough(parse_job_published_at(offer), filters.days)
        and place_fits(" ".join(str(offer.get(key) or "") for key in ("city", "region", "country")), filters.place)
        and (not filters.title.strip() or title_fits(offer, filters.title))
    ]
    jobs = titled_offers(filters.title, [country])
    if not filters.contract or set(filters.contract) & set(STUDENT_CONTRACTS):
        jobs += [
            job
            for code in known_country_codes([country])
            for job in student_contract_offers(code.upper())
            if contract_of(str(job["title"]), str(job["contract_type"])) in STUDENT_CONTRACTS
        ]
    elsewhere = collected_views(
        [job for job in jobs if in_domain(str(job["title"]), filters.domain)],
        title=filters.title,
        place=filters.place,
        days=filters.days,
        contracts=filters.contract,
    )
    return one_page(ours, elsewhere, filters.page, None)
