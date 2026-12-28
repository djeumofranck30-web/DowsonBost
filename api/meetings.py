"""Video interviews inside the site, and the calendar that Google and Outlook read."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from api.deps import current_user
from services import calendar_feed, video_rooms

router = APIRouter(tags=["meetings"])


class Signal(BaseModel):
    to: str = Field(max_length=40)
    body: str = Field(max_length=video_rooms.MAX_SIGNAL)


class Exchange(BaseModel):
    peer: str = Field(max_length=40)
    after: int = 0
    signals: list[Signal] = Field(default_factory=list, max_length=60)
    leaving: bool = False


class CalendarBody(BaseModel):
    enabled: bool


@router.get("/interview-rooms/{application_id}")
def read_room(application_id: int, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return video_rooms.read_room(user, application_id)


@router.post("/interview-rooms/{application_id}")
def exchange(application_id: int, body: Exchange, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """Asked about once a second while the browsers find each other, then to say that the person is still there."""
    return video_rooms.exchange(
        user, application_id, body.peer, after=body.after, leaving=body.leaving,
        signals=[signal.model_dump() for signal in body.signals],
    )


@router.get("/me/calendar")
def read_calendar_address(user: dict[str, Any] = Depends(current_user)) -> dict[str, str]:
    return calendar_feed.read_address(int(user["id"]))


@router.put("/me/calendar")
def change_calendar_address(body: CalendarBody, user: dict[str, Any] = Depends(current_user)) -> dict[str, str]:
    return calendar_feed.change_address(int(user["id"]), body.enabled)


@router.api_route("/calendar/{token}.ics", methods=["GET", "HEAD"])
def read_calendar(token: str) -> Response:
    """Without sign-in: the calendar programs only have the address."""
    return Response(
        calendar_feed.build(token),
        media_type="text/calendar; charset=utf-8",
        headers={"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex"},
    )
