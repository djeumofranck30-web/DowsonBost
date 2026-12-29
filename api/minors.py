"""REST routes of the age of the candidates and of the agreement of a parent."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field

from api.deps import current_candidate
from api.throttle import check_parent_mail_limit, check_public_form_limit
from services import minors

router = APIRouter(tags=["minors"])


class BirthDate(BaseModel):
    birth_date: str = Field(max_length=10)


class ParentRequest(BaseModel):
    parent_email: EmailStr


class ParentLink(BaseModel):
    # In the body: an address is written in the logs of the servers.
    token: str = Field(min_length=20, max_length=100)


class ParentAnswer(ParentLink):
    agree: bool
    parent_name: str = Field(default="", max_length=120)


@router.get("/me/ai-access")
def read_access(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return minors.ai_access(int(user["id"]))


@router.put("/me/birth-date")
def say_birth_date(body: BirthDate, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    minors.set_birth_date(int(user["id"]), body.birth_date)
    return minors.ai_access(int(user["id"]))


@router.post("/me/parental-consent")
def ask_parent(body: ParentRequest, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    check_parent_mail_limit(int(user["id"]))
    minors.ask_parent(int(user["id"]), str(body.parent_email))
    return minors.ai_access(int(user["id"]))


@router.post("/parental-consent/read", dependencies=[Depends(check_public_form_limit)])
def read_request(body: ParentLink) -> dict[str, Any]:
    return minors.read_request(body.token)


@router.post("/parental-consent/answer", dependencies=[Depends(check_public_form_limit)])
def answer_request(body: ParentAnswer) -> dict[str, Any]:
    """A click of the parent, never the opening of the link: some mailboxes open every link by themselves."""
    return minors.answer_request(body.token, body.agree, body.parent_name)
