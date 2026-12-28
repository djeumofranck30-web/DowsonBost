"""REST routes of what a candidate alone sees: the journeys to the offers, and the jobs near their own."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from api.deps import current_candidate
from persistence import get_active_cv_document
from services import career_changes, travel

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
