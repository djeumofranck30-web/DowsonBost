"""Work-study offers in France: those of the companies of DowsonBost, then those collected in advance.

Free for every candidate. Only the sources of ``services.offer_store`` are read, because their terms
allow it. « La bonne alternance » is left out on purpose: its API is refused to services with a paid
option for candidates, even when the work-study offers stay free.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from fastapi import Query

from france_geo import FRANCE_REGIONS
from job_filters import infer_job_contract, normalize_text, parse_job_published_at
from services.ats_match import title_score
from services.company_offers import open_offers
from services.offer_browse import PAGE_SIZE, SAME_JOB, candidate_views, place_fits, title_fits
from services.offer_store import work_study_offers

CONTRACT = "Alternance"
_PLACES = {code: f"{name} {region}" for region, found in FRANCE_REGIONS.items() for code, name in found}


@dataclass
class Filters:
    title: str = Query("", max_length=160)
    place: str = Query("", max_length=160)
    page: int = Query(1, ge=1, le=1000)


@lru_cache(maxsize=16_384)
def _is_work_study(title: str, contract_type: str) -> bool:
    # Not the description: many offers of a CDI mention an apprenticeship as past experience.
    return infer_job_contract({"title": title, "contract_type": contract_type}) == CONTRACT


def _title_matches(title: str, wanted: str) -> bool:
    text = normalize_text(title)
    return all(word in text for word in normalize_text(wanted).split()) or title_score(title, [wanted]) >= SAME_JOB


def _collected(filters: Filters) -> list[dict[str, Any]]:
    """Newest first, once each: a company often publishes the same offer twice."""
    found: dict[tuple[str, ...], dict[str, Any]] = {}
    for job in work_study_offers():
        title, place = str(job["title"]), f"{job['location']} {_PLACES.get(job['_area'], '')}"
        if (
            not _is_work_study(title, str(job["contract_type"]))
            or not place_fits(place, filters.place)
            or (filters.title.strip() and not _title_matches(title, filters.title))
        ):
            continue
        published = parse_job_published_at(job)
        view = {
            **{key: job[key] for key in ("title", "company", "location", "url", "source")},
            "published_at": published.isoformat() if published else "",
        }
        key = tuple(normalize_text(str(view[name])) for name in ("title", "company", "location"))
        if key not in found or found[key]["published_at"] < view["published_at"]:
            found[key] = view
    return sorted(found.values(), key=lambda view: view["published_at"], reverse=True)


def browse(filters: Filters, user: dict[str, Any]) -> dict[str, Any]:
    """One page. Offers of DowsonBost come first: the candidate applies without leaving the site.

    An offer from elsewhere has a ``url``, the page of its own site.
    """
    ours = [
        offer
        for offer in open_offers()
        if offer["contract_type"] == CONTRACT
        and offer["country"] == "France"
        and place_fits(" ".join(str(offer.get(key) or "") for key in ("city", "region", "country")), filters.place)
        and (not filters.title.strip() or title_fits(offer, filters.title))
    ]
    elsewhere = _collected(filters)
    start = (filters.page - 1) * PAGE_SIZE
    shown = ours[start : start + PAGE_SIZE]
    first = max(0, start - len(ours))
    return {
        "offers": candidate_views(shown, user) + elsewhere[first : first + PAGE_SIZE - len(shown)],
        "total": len(ours) + len(elsewhere),
        "page_size": PAGE_SIZE,
    }
