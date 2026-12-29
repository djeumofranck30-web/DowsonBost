"""Every open offer of the companies, searched freely, and those a candidate keeps for later.

A search by job or by company also reads the offers collected on the career sites
(``services.offer_store``): the candidate applies to those on their own site.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Literal

from fastapi import Query

from database import adapt_sql, connect
from france_geo import FRANCE_REGIONS
from job_filters import infer_job_contract, normalize_text, parse_job_published_at
from services.ats_match import evaluate, title_score
from services.companies import CompanyError, now_iso
from services.company_offers import applications_of_candidate, candidate_of, open_offers, public_view
from services.offer_store import offers_named
from services.shared_reads import shared_list
from services.skills import mentions
from services.tracked_offers import statuses
from services.travel import MAX_MINUTES, journeys, within
from world_geo import profile_countries

Journey = Callable[[dict[str, Any]], dict[str, Any] | None]
PAGE_SIZE = 20
MAX_PLACES_TEXT = 400
MAX_SAVED = 200
# A title this close is the same job said otherwise: « Vendeuse » for « Vendeur ».
SAME_JOB = 60
_PLACES = {code: f"{name} {region}" for region, found in FRANCE_REGIONS.items() for code, name in found}
# « Vendeuse » finds « Vendeur »: the end of the word is left out, « title_matches » has the last word.
_ENDINGS = re.compile(r"(?:trices?|teurs?|teuses?|euses?|eurs?|ieres?|iers?|ennes?|iens?|ives?|ifs?|es?|s)$")


@dataclass
class Filters:
    """Query parameters. An empty one is not asked for."""

    title: str = Query("", max_length=160)
    company: str = Query("", max_length=160)
    # Several, separated by « ; »: any of them.
    place: str = Query("", max_length=MAX_PLACES_TEXT)
    contract: list[str] = Query(default_factory=list, max_length=10)
    work_mode: str = Query("", max_length=20)
    days: int = Query(0, ge=0, le=365)
    sort: Literal["recent", "score"] = Query("recent")
    page: int = Query(1, ge=1, le=1000)
    # Longest journey from home, see ``services.travel``. 0: whatever it takes.
    minutes: int = Query(0, ge=0, le=MAX_MINUTES)
    # Only the offers that say they welcome disabled people. Never kept: it would be health data.
    accessible: bool = Query(False)
    # Only the offers whose company accepts people who live in another country. The career sites do not say it.
    abroad: bool = Query(False)


def _has_words(title: str, wanted: str) -> bool:
    """A short word has to start one of the title: « IA » is not in « industrialisation »."""
    text = " " + " ".join(re.findall(r"[^\W_]+[+#]*", normalize_text(title)))
    return all(word in text if len(word) > 3 else f" {word}" in text for word in normalize_text(wanted).split())


def title_fits(offer: dict[str, Any], wanted: str) -> bool:
    if _has_words(offer["title"], wanted):
        return True
    skills = [*offer["required_skills"], *offer["preferred_skills"]]
    return any(mentions(normalize_text(skill), wanted) for skill in skills) or title_score(
        offer["title"], [wanted]
    ) >= SAME_JOB


def wanted_places(typed: str) -> list[list[str]]:
    """« Lyon;Paris » is one place or the other. Each one is given by its words: « Lyon, France »."""
    places = (normalize_text(place).replace(",", " ").split() for place in typed.split(";"))
    return [words for words in places if words]


def place_fits(place: str, wanted: str) -> bool:
    places = wanted_places(wanted)
    place = normalize_text(place)
    return not places or any(all(word in place for word in words) for words in places)


def recent_enough(published: datetime | None, days: int) -> bool:
    return not days or bool(published and published >= datetime.now(timezone.utc) - timedelta(days=days))


def recent(offer: dict[str, Any], days: int) -> bool:
    # The date is only read when asked for: every list goes through here for every offer.
    return not days or recent_enough(parse_job_published_at(offer), days)


def title_matches(title: str, wanted: str) -> bool:
    return _has_words(title, wanted) or title_score(title, [wanted]) >= SAME_JOB


@lru_cache(maxsize=16_384)
def contract_of(title: str, contract_type: str) -> str:
    # Not the description: many offers of a CDI mention an apprenticeship as past experience.
    return infer_job_contract({"title": title, "contract_type": contract_type})


@dataclass(frozen=True, slots=True)
class Ready:
    """An offer of a career site once read. The same for everyone, see ``services.shared_reads``."""

    job: dict[str, Any]
    view: dict[str, Any]
    published: datetime | None
    where: str
    key: tuple[str, ...]


def ready_offers(jobs: list[dict[str, Any]], title: str = "") -> list[Ready]:
    """Those whose title fits, newest first."""
    found = []
    for job in jobs:
        if title.strip() and not title_matches(str(job["title"]), title):
            continue
        published = parse_job_published_at(job)
        view = {
            **{key: job[key] for key in ("title", "company", "url", "source")},
            "location": ", ".join(part for part in map(str.strip, str(job["location"]).split(",")) if part),
            "contract_type": contract_of(str(job["title"]), str(job["contract_type"])),
            "published_at": published.isoformat() if published else "",
            "accessible": bool(job.get("_accessible")),
        }
        where = normalize_text(f"{job['location']} {_PLACES.get(job['_area'], '')}")
        key = tuple(normalize_text(str(view[name])) for name in ("title", "company", "location"))
        found.append(Ready(job, view, published, where, key))
    return sorted(found, key=lambda offer: offer.view["published_at"], reverse=True)


def fitting(
    offers: list[Ready], *, place: str = "", days: int = 0, contracts: list[str] | None = None,
    travel_to: Journey | None = None, minutes: int = 0,
) -> list[Ready]:
    """Once each: a company often publishes the same offer twice, the newest is kept.

    ``travel_to``: gives the journey from the home of the candidate, ``minutes`` at most.
    """
    places = wanted_places(place)
    found: dict[tuple[str, ...], Ready] = {}
    for offer in offers:
        if (
            offer.key not in found
            and (not contracts or offer.view["contract_type"] in contracts)
            and (not places or any(all(word in offer.where for word in words) for words in places))
            and recent_enough(offer.published, days)
            and (not minutes or within(travel_to(offer.job) if travel_to else None, minutes))
        ):
            found[offer.key] = offer
    return list(found.values())


def _word_groups(text: str) -> list[tuple[str, ...]]:
    """What an offer may be named for each word: its start, or a synonym."""
    from job_providers import plain_words, title_word_groups

    groups = []
    for word in [word for word in plain_words(text).split() if len(word) > 1][:8]:
        start = _ENDINGS.sub("", word)
        same = [name for group in title_word_groups(word) for name in group]
        groups.append(tuple(dict.fromkeys([start if len(start) >= 4 else word, *same])))
    return groups


def titled_offers(
    title: str, countries: list[str], company: str = "", *, accessible: bool = False
) -> list[dict[str, Any]]:
    """Offers of the career sites named so, in these countries, or in all without any."""
    from job_providers import board_offer_in_countries, known_country_codes

    if not (title.strip() or company or accessible):
        return []
    # Any letter where an accent may be: « colisee » finds « Colisée ».
    jobs = offers_named(_word_groups(title), re.sub("[aceinouy%]", "_", company), accessible=accessible)
    jobs = [job for job in jobs if company in normalize_text(str(job["company"]))]
    codes = known_country_codes(countries)
    if codes:
        wanted = frozenset(code.upper() for code in codes)
        jobs = [job for job in jobs if board_offer_in_countries(job, wanted)]
    return jobs


def titled_ready(title: str, countries: list[str], company: str = "", *, accessible: bool = False) -> list[Ready]:
    """The same, ready to be shown and shared by everyone who searches this."""
    title = " ".join(title.lower().split())
    return shared_list(
        ("titled", title, tuple(sorted(countries)), company, accessible),
        lambda: ready_offers(titled_offers(title, countries, company, accessible=accessible), title),
    )


def _elsewhere(filters: Filters, user: dict[str, Any], travel_to: Journey | None) -> list[Ready]:
    """Offers of the career sites. A place alone would ask for every offer of the region: a job is needed."""
    company = normalize_text(filters.company).strip()
    if filters.work_mode or filters.abroad:
        return []
    # A place says where to look, abroad too. Without one, the countries of the profile.
    countries = [] if filters.place.strip() else profile_countries(user)
    return fitting(
        titled_ready(filters.title, countries, company, accessible=filters.accessible),
        place=filters.place, days=filters.days, contracts=filters.contract, travel_to=travel_to,
        minutes=filters.minutes if travel_to else 0,
    )


def one_page(
    ours: list[dict[str, Any]], elsewhere: list[Ready], page: int, user: dict[str, Any] | None,
    travel_to: Journey | None = None,
) -> dict[str, Any]:
    """Offers of DowsonBost come first: the candidate applies without leaving the site.

    An offer from elsewhere has a ``url``, the page of its own site. Without ``user``: read by a school.
    """
    start = (page - 1) * PAGE_SIZE
    shown = ours[start : start + PAGE_SIZE]
    first = max(0, start - len(ours))
    # Copied: the offers read are shared by everyone, not the journey nor the follow-up.
    others = [
        {**offer.view, "travel": travel_to(offer.job) if travel_to else None}
        for offer in elsewhere[first : first + PAGE_SIZE - len(shown)]
    ]
    followed = statuses(int(user["id"]), [offer["url"] for offer in others]) if user else {}
    for offer in others if user else []:
        known = followed.get(offer["url"])
        offer["result_id"] = known["result_id"] if known else None
        offer["application_status"] = known["status"] if known else ""
    return {
        "offers": candidate_views(shown, user) + others,
        "total": len(ours) + len(elsewhere),
        "elsewhere": len(elsewhere),
        "page_size": PAGE_SIZE,
    }


def _fits(offer: dict[str, Any], filters: Filters) -> bool:
    return (
        (not filters.contract or offer["contract_type"] in filters.contract)
        and (not filters.work_mode or offer["work_mode"] == filters.work_mode)
        and (not filters.abroad or offer["open_abroad"])
        and (not filters.accessible or bool(offer["accommodations"]))
        and recent(offer, filters.days)
        and normalize_text(filters.company) in normalize_text(offer["company"]["name"])
        and place_fits(" ".join(str(offer.get(key) or "") for key in ("city", "region", "country")), filters.place)
        and (not filters.title.strip() or title_fits(offer, filters.title))
    )


def candidate_views(shown: list[dict[str, Any]], user: dict[str, Any] | None) -> list[dict[str, Any]]:
    """What the candidate reads of these offers, with the scores. A school has none."""
    offers = [{**public_view(offer), "company": offer["company"]} for offer in shown]
    if shown and user:
        candidate = candidate_of(user)
        applied = {item["offer_id"]: item["status"] for item in applications_of_candidate(int(user["id"]))}
        travel_to = journeys(int(user["id"]))
        for view, offer in zip(offers, shown, strict=True):
            # Without a CV nor a profile, the score would only discourage.
            view["score"] = evaluate(offer, candidate)["score"] if candidate["has_background"] else None
            view["application_status"] = applied.get(offer["id"], "")
            view["travel"] = travel_to(offer)
    return offers


def browse(filters: Filters, user: dict[str, Any]) -> dict[str, Any]:
    """One page, newest first unless the best scores are asked for. ``total``: on every page."""
    ours = [offer for offer in open_offers() if _fits(offer, filters)]
    travel_to = journeys(int(user["id"]))
    if filters.minutes:
        # From home, there is no journey at all.
        ours = [o for o in ours if o["work_mode"] == "remote" or within(travel_to(o), filters.minutes)]
    if filters.sort == "score":
        candidate = candidate_of(user)
        if candidate["has_background"]:
            ours.sort(key=lambda offer: evaluate(offer, candidate)["score"], reverse=True)
    return one_page(ours, _elsewhere(filters, user, travel_to), filters.page, user, travel_to)


def browse_as_visitor(filters: Filters) -> dict[str, Any]:
    """The same without an account: no score, no journey, and offers of the career sites without their link.

    Reading is free. An account is asked for to apply, there too: the candidate then follows the application here.
    """
    ours = [offer for offer in open_offers() if _fits(offer, filters)]
    page = one_page(ours, _elsewhere(filters, {}, None), filters.page, None)
    return {**page, "offers": [{**offer, "url": ""} if "url" in offer else offer for offer in page["offers"]]}


def save_offer(user_id: int, offer_id: int) -> None:
    offers = open_offers(offer_id)
    if not offers:
        raise CompanyError("api.offer_not_found", status=404)
    with connect() as conn:
        saved = conn.execute(
            adapt_sql("SELECT COUNT(*) AS n FROM company_saved_offers WHERE user_id = ?"), (int(user_id),)
        ).fetchone()
        if int(saved["n"]) >= MAX_SAVED:
            raise CompanyError("company.error.too_many_saved")
        conn.execute(
            adapt_sql(
                """
                INSERT INTO company_saved_offers (user_id, company_id, offer_id, created_at) VALUES (?, ?, ?, ?)
                ON CONFLICT (user_id, offer_id) DO NOTHING
                """
            ),
            (int(user_id), offers[0]["company_id"], int(offer_id), now_iso()),
        )


def forget_offer(user_id: int, offer_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM company_saved_offers WHERE user_id = ? AND offer_id = ?"),
            (int(user_id), int(offer_id)),
        )


def saved_offers(user_id: int) -> list[dict[str, Any]]:
    """Last saved first, without those applied to. ``online``: false once the offer is closed."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT s.offer_id AS id, s.created_at, o.title, c.name AS company
                FROM company_saved_offers s
                JOIN company_offers o ON o.id = s.offer_id
                JOIN companies c ON c.user_id = s.company_id
                WHERE s.user_id = ? AND NOT EXISTS (
                    SELECT 1 FROM company_applications a WHERE a.user_id = s.user_id AND a.offer_id = s.offer_id
                )
                ORDER BY s.created_at DESC, s.offer_id DESC
                """
            ),
            (int(user_id),),
        ).fetchall()
    online = {offer["id"]: offer for offer in open_offers()} if rows else {}
    return [
        {
            **{key: row[key] for key in ("id", "created_at", "title", "company")},
            "online": row["id"] in online,
            "closes_on": online[row["id"]]["closes_on"] if row["id"] in online else "",
        }
        for row in rows
    ]
