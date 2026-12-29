"""Candidate support chat REST routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.deps import current_user
from i18n import t
from api.throttle import check_failure_limit
from services.account_failures import record_page_failure
from services.companies import tell_admins_of_support_message
from services.help_desk import close_by_user
from services.support import (
    get_support_conversation,
    mark_user_support_read,
    open_request,
    public_support_message,
    send_user_support_message,
    start_user_support_conversation,
    user_support_conversations,
    user_support_thread,
)

router = APIRouter(prefix="/api/support", tags=["support"])


class SupportMessageRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None


class NewRequest(BaseModel):
    subject: str = Field(default="", max_length=200)
    category: str = "other"
    body: str = Field(min_length=1, max_length=4000)


class PageFailure(BaseModel):
    page: str = Field(max_length=2000)
    error: str = Field(max_length=300)
    place: str = Field(default="", max_length=300)


class SolvedBody(BaseModel):
    solved: bool


@router.get("/conversations")
def read_my_support_conversations(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"conversations": user_support_conversations(int(user["id"]))}


@router.post("/conversations")
def create_my_support_conversation(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    created = start_user_support_conversation(int(user["id"]))
    if not created:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=t("api.conversation_failed"))
    return {"conversation": created}


@router.post("/requests")
def open_my_request(
    body: NewRequest, background: BackgroundTasks, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    request = open_request(int(user["id"]), body.subject, body.category, body.body)
    background.add_task(tell_admins_of_support_message, int(user["id"]))
    return {"conversation": request}


@router.post("/requests/{conversation_id}/solved")
def close_my_request(
    conversation_id: int, body: SolvedBody, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    return {"conversation": close_by_user(int(user["id"]), conversation_id, body.solved)}


@router.post("/failures", status_code=status.HTTP_204_NO_CONTENT)
def tell_page_failure(body: PageFailure, user: dict[str, Any] = Depends(current_user)) -> None:
    """Sent by the interface itself when a page stops."""
    check_failure_limit(int(user["id"]))
    record_page_failure(user, page=body.page, error=body.error, place=body.place)


@router.get("/messages")
def read_my_support_thread(
    user: dict[str, Any] = Depends(current_user),
    conversation_id: int | None = None,
) -> dict[str, Any]:
    if conversation_id is not None:
        owned = get_support_conversation(int(conversation_id), user_id=int(user["id"]))
        if not owned:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.conversation_not_found"))
    mark_user_support_read(int(user["id"]), conversation_id=conversation_id)
    thread = user_support_thread(int(user["id"]), conversation_id=conversation_id)
    return {"messages": [public_support_message(item) for item in thread]}


@router.post("/messages")
def send_my_support_message(
    body: SupportMessageRequest,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    ok, message, saved = send_user_support_message(
        int(user["id"]),
        body.body,
        conversation_id=body.conversation_id,
    )
    if not ok or not saved:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    background.add_task(tell_admins_of_support_message, int(user["id"]))
    return {"message": message, "item": public_support_message(saved)}
