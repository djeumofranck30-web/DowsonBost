"""Administration: journal, closed features, added career sites, follow-up of the requests."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from pydantic import BaseModel, Field

from api.deps import current_admin
from api.slow_routes import waits
from services import admin_journal, analysis_sizes, career_sites, features, help_desk
from services.offer_collection import collect_board, collection_report

router = APIRouter(prefix="/api/admin", tags=["admin"])


class FeatureChange(BaseModel):
    open: bool
    message: str = Field(default="", max_length=features.MESSAGE_LENGTH)
    hours: int = 0


class AnalysisSizes(BaseModel):
    rapide: int
    standard: int
    etendu: int


class CareerSite(BaseModel):
    source: str = Field(max_length=120)
    company: str = Field(default="", max_length=120)


class RequestChange(BaseModel):
    status: str | None = None
    assigned_to: str | None = None
    urgent: bool | None = None
    category: str | None = None


class NoteBody(BaseModel):
    body: str = Field(max_length=help_desk.NOTE_LENGTH)


class JournalFilters:
    def __init__(
        self,
        q: str = Query(default="", max_length=200),
        email: str = Query(default="", max_length=200),
        group: str = Query(default="", max_length=40),
        days: int = Query(default=0, ge=0, le=3650),
        sensitive: bool = False,
    ) -> None:
        self.values = {"query": q, "email": email, "group": group, "days": days, "sensitive": sensitive}


@router.get("/journal")
def read_journal(
    filters: JournalFilters = Depends(),
    before: int = Query(default=0, ge=0, le=2_000_000_000),
    _: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    return admin_journal.read(**filters.values, before=before)


@router.get("/journal/csv")
def export_journal(filters: JournalFilters = Depends(), _: dict[str, Any] = Depends(current_admin)) -> Response:
    return Response(
        admin_journal.as_csv(**filters.values),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="journal-administration.csv"'},
    )


@router.get("/features")
def read_features(_: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return {"features": features.for_admin(), "analyses": analysis_sizes.for_admin()}


@router.put("/features/{key}")
def change_feature(key: str, body: FeatureChange, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    admin["detail"] = features.change(key, body.open, admin["email"], body.message, body.hours)
    admin["target"] = features.FEATURES[key].label
    return {"features": features.for_admin()}


@router.put("/analysis-sizes")
def change_analysis_sizes(body: AnalysisSizes, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    admin["detail"] = analysis_sizes.change(body.model_dump())
    return {"analyses": analysis_sizes.for_admin()}


@router.get("/career-sites/search")
@waits
def search_career_sites(
    q: str = Query(min_length=2, max_length=300), _: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    return {"found": career_sites.find(q)}


@router.post("/career-sites")
@waits
def add_career_site(
    body: CareerSite, background: BackgroundTasks, admin: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    admin["target"] = career_sites.add(body.source, body.company, admin["email"])
    background.add_task(collect_board, body.source)
    return collection_report()


@router.post("/career-sites/remove")
def remove_career_site(body: CareerSite, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    admin["target"] = career_sites.remove(body.source)
    return collection_report()


@router.patch("/support/threads/{conversation_id}")
def follow_request(
    conversation_id: int, body: RequestChange, admin: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    request, admin["detail"] = help_desk.follow(conversation_id, body.model_dump())
    admin |= admin_journal.account_line(request["user_id"])
    return {"request": request}


@router.post("/support/threads/{conversation_id}/notes")
def write_note(
    conversation_id: int, body: NoteBody, admin: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    help_desk.add_note(conversation_id, admin["email"], body.body)
    return {"notes": help_desk.notes(conversation_id)}
