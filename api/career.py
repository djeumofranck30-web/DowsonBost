"""REST routes of what a candidate alone sees: the journeys to the offers, the jobs near their own,
and their first weeks in a new job."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from api.deps import current_candidate
from persistence import get_active_cv_document
from services import career_changes, new_job, travel

router = APIRouter(tags=["career"])


class TravelBody(BaseModel):
    city: str = Field(min_length=1, max_length=200)
    postal_code: str = Field(default="", max_length=20)
    country: str = Field(max_length=100)
    mode: str = Field(max_length=20)


@router.get("/me/travel")
def read_travel(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"home": travel.read_home(int(user["id"]))}


@router.put("/me/travel")
def save_travel(body: TravelBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"home": travel.save_home(int(user["id"]), body.city, body.postal_code, body.country, body.mode)}


@router.delete("/me/travel")
def forget_travel(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    travel.forget_home(int(user["id"]))
    return {"home": None}


@router.get("/me/career-changes")
def read_career_changes(
    title: str = Query(default="", max_length=160), user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    return career_changes.suggest(user, get_active_cv_document(int(user["id"])), title)


@router.get("/me/career-changes/offers")
def count_career_offers(
    code: list[str] = Query(max_length=career_changes.SHOWN),
    country: str = Query(default="France", max_length=80),
    _: dict[str, Any] = Depends(current_candidate),
) -> dict[str, int]:
    return career_changes.open_now(code, country)


@router.get("/me/career-changes/{code}")
def read_career_change(
    code: str,
    place: str = Query(default="", max_length=160),
    country: str = Query(default="France", max_length=80),
    _: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    return career_changes.details(code, place, country)


class NewJobBody(BaseModel):
    title: str = Field(max_length=160)
    company: str = Field(default="", max_length=160)
    contract: Literal["cdi", "cdd", "interim", "apprenticeship", "other"]
    status: Literal["employee", "supervisor", "manager"] = "employee"
    started_on: str = Field(max_length=10)
    contract_end: str = Field(default="", max_length=10)
    trial_end: str = Field(default="", max_length=10)
    remind: bool = True


class MoodBody(BaseModel):
    mood: int = Field(ge=1, le=new_job.MOODS)
    note: str = Field(default="", max_length=new_job.MAX_NOTE)
    day: str = Field(max_length=10)


class StepBody(BaseModel):
    step: Literal["contract", "papers", "people", "goals", "payslip", "health", "talk", "decision"]
    done: bool


class EndingBody(BaseModel):
    ending: Literal["", "kept", "stopped"]


@router.get("/me/new-job")
def read_new_job(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"job": new_job.read(int(user["id"]))}


@router.put("/me/new-job")
def save_new_job(body: NewJobBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"job": new_job.save(int(user["id"]), body.model_dump())}


@router.delete("/me/new-job")
def forget_new_job(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    new_job.forget(int(user["id"]))
    return {"job": None}


@router.put("/me/new-job/steps")
def tick_new_job_step(body: StepBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"job": new_job.set_step(int(user["id"]), body.step, body.done)}


@router.post("/me/new-job/moods")
def add_new_job_mood(body: MoodBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"job": new_job.add_mood(int(user["id"]), body.mood, body.note, body.day)}


@router.put("/me/new-job/ending")
def end_new_job(body: EndingBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"job": new_job.set_ending(int(user["id"]), body.ending)}
