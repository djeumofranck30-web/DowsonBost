"""Every open offer of the companies, searched freely, and those a candidate keeps for later."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Query

from database import adapt_sql, connect
from job_filters import normalize_text
from services.ats_match import evaluate, title_score
from services.companies import CompanyError, now_iso
from services.company_offers import applications_of_candidate, candidate_of, open_offers, public_view
from services.skills import mentions

PAGE_SIZE = 20
MAX_SAVED = 200
# A title this close is the same job said otherwise: « Vendeuse » for « Vendeur ».
SAME_JOB = 60


@dataclass
class Filters:
    """Query parameters. An empty one is not asked for."""

    title: str = Query("", max_length=160)
    company: str = Query("", max_length=160)
    place: str = Query("", max_length=160)
    contract: list[str] = Query(default_factory=list, max_length=10)
    work_mode: str = Query("", max_length=20)
    page: int = Query(1, ge=1, le=1000)


def title_fits(offer: dict[str, Any], wanted: str) -> bool:
    text = normalize_text(offer["title"])
    if all(word in text for word in normalize_text(wanted).split()):
        return True
    skills = [*offer["required_skills"], *offer["preferred_skills"]]
    return any(mentions(normalize_text(skill), wanted) for skill in skills) or title_score(
        offer["title"], [wanted]
    ) >= SAME_JOB


def place_fits(place: str, wanted: str) -> bool:
    place = normalize_text(place)
    return all(word in place for word in normalize_text(wanted).replace(",", " ").split())


def _fits(offer: dict[str, Any], filters: Filters) -> bool:
    return (
        (not filters.contract or offer["contract_type"] in filters.contract)
        and (not filters.work_mode or offer["work_mode"] == filters.work_mode)
        and normalize_text(filters.company) in normalize_text(offer["company"]["name"])
        and place_fits(" ".join(str(offer.get(key) or "") for key in ("city", "region", "country")), filters.place)
        and (not filters.title.strip() or title_fits(offer, filters.title))
    )


def candidate_views(shown: list[dict[str, Any]], user: dict[str, Any]) -> list[dict[str, Any]]:
    """What the candidate reads of these offers, with the scores."""
    offers = [{**public_view(offer), "company": offer["company"]} for offer in shown]
    if shown:
        candidate = candidate_of(user)
        applied = {item["offer_id"]: item["status"] for item in applications_of_candidate(int(user["id"]))}
        for view, offer in zip(offers, shown, strict=True):
            # Without a CV nor a profile, the score would only discourage.
            view["score"] = evaluate(offer, candidate)["score"] if candidate["has_background"] else None
            view["application_status"] = applied.get(offer["id"], "")
    return offers


def browse(filters: Filters, user: dict[str, Any]) -> dict[str, Any]:
    """One page of the open offers, newest first, with the scores of the candidate. ``total``: on every page."""
    found = [offer for offer in open_offers() if _fits(offer, filters)]
    shown = found[(filters.page - 1) * PAGE_SIZE : filters.page * PAGE_SIZE]
    return {"offers": candidate_views(shown, user), "total": len(found), "page_size": PAGE_SIZE}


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
