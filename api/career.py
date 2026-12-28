"""REST routes of what a candidate alone sees: the journeys to the offers."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import current_candidate
from services import travel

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
