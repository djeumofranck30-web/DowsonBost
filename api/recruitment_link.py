"""``/v1``: what the recruitment software of a company reads and writes with its key.

Kept apart from the routes of the site: these answers must not change under the feet of the software that reads them.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import Field

from api.company import OfferBody, StatusBody, cv_response
from api.throttle import check_software_limit
from i18n import t
from services import companies, company_api, company_offers, cv_files

router = APIRouter(prefix="/v1", tags=["recruitment software"])


def company_of_request(request: Request, authorization: str = Header(default="")) -> int:
    kind, _, key = authorization.partition(" ")
    company_id = company_api.company_of_key(key.strip()) if kind.lower() == "bearer" else None
    check_software_limit(request, company_id)
    if company_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=t("company.error.api_key"))
    company_offers.require_approved(company_id)
    return company_id


class SoftwareOffer(OfferBody):
    # Number of the offer in the software.
    external_id: str = Field(default="", max_length=120)


_OFFER = (
    "id", "status", "title", "description", "contract_type", "work_mode", "country", "region", "city", "salary_min",
    "salary_max", "pay_min", "pay_max", "pay_currency", "pay_period", "required_skills", "preferred_skills", "min_experience_years", "min_diploma", "languages",
    "open_abroad", "openings", "closes_on", "published_at", "created_at", "updated_at",
)
_APPLICATION = ("id", "offer_id", "offer_title", "name", "status", "score", "created_at")


def _offer(offer: dict[str, Any], refs: dict[int, str]) -> dict[str, Any]:
    return {**{key: offer[key] for key in _OFFER}, "external_id": refs.get(offer["id"], "")}


@router.get("/offers")
def list_offers(company_id: int = Depends(company_of_request)) -> dict[str, Any]:
    refs = company_api.refs_of(company_id)
    return {"offers": [_offer(offer, refs) for offer in company_offers.list_offers(company_id)]}


@router.post("/offers")
def write_offer(body: SoftwareOffer, company_id: int = Depends(company_of_request)) -> dict[str, Any]:
    """Creates the offer, or changes the one already sent with the same ``external_id``."""
    known = company_api.offer_of_ref(company_id, body.external_id) if body.external_id else None
    saved = company_offers.save_offer(company_id, body.model_dump(), body.status, known)
    if body.external_id:
        company_api.keep_ref(company_id, body.external_id, saved["id"])
    return {"offer": _offer(saved, company_api.refs_of(company_id))}


@router.put("/offers/{offer_id}")
def change_offer(offer_id: int, body: SoftwareOffer, company_id: int = Depends(company_of_request)) -> dict[str, Any]:
    saved = company_offers.save_offer(company_id, body.model_dump(), body.status, offer_id)
    return {"offer": _offer(saved, company_api.refs_of(company_id))}


@router.get("/applications")
def list_applications(
    offer_id: int | None = Query(default=None),
    since: str = Query(default="", max_length=40, description="ISO date: only those changed after it"),
    company_id: int = Depends(company_of_request),
) -> dict[str, Any]:
    found = company_offers.applications_since(company_id, since, offer_id)
    return {"applications": [{key: one[key] for key in (*_APPLICATION, "updated_at")} for one in found]}


@router.get("/applications/{application_id}")
def read_application(application_id: int, company_id: int = Depends(company_of_request)) -> dict[str, Any]:
    one = company_offers.get_application(company_id, application_id)
    company_offers.mark_application_seen(application_id)
    keys = (*_APPLICATION, "email", "phone", "message", "cv_text", "cv_file", "answers")
    return {"application": {key: one[key] for key in keys}}


@router.get("/applications/{application_id}/cv")
def read_cv(application_id: int, company_id: int = Depends(company_of_request)) -> Response:
    name = company_offers.get_application(company_id, application_id)["name"]
    return cv_response(*cv_files.read_application_cv(company_id, application_id), name)


@router.patch("/applications/{application_id}")
def move_application(
    application_id: int, body: StatusBody, background: BackgroundTasks, company_id: int = Depends(company_of_request)
) -> dict[str, bool]:
    """The candidate is told, as when a recruiter does it on the site."""
    changed = company_offers.set_application_status(company_id, application_id, body.status)
    if changed and body.status != "received":
        name = (companies.get_company(company_id) or {}).get("name", "")
        background.add_task(
            companies.notify, changed["candidate_id"], body.status, "/candidatures",
            sender=name, title=changed["offer_title"],
        )
    return {"ok": True}
