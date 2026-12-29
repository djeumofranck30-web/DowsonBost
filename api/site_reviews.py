"""Reviews of DowsonBost: written by those who use it, read by the administrators, shown once they decide so."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from api.deps import current_admin, current_user
from services import admin_journal, site_reviews

router = APIRouter(tags=["site-reviews"])


class ReviewBody(BaseModel):
    note: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=site_reviews.MAX_COMMENT)


class OnlineBody(BaseModel):
    online: bool


@router.get("/site-reviews")
def read_online(page: int = Query(default=0, ge=0, le=10_000)) -> dict[str, Any]:
    return site_reviews.online(page)


@router.get("/me/site-review")
def read_mine(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return site_reviews.mine(user)


@router.put("/me/site-review")
def write_mine(body: ReviewBody, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    site_reviews.write(user, body.note, body.comment)
    return site_reviews.mine(user)


@router.delete("/me/site-review")
def delete_mine(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    site_reviews.delete(int(user["id"]))
    return site_reviews.mine(user)


@router.get("/api/admin/site-reviews")
def read_all(_: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return site_reviews.for_admin()


@router.put("/api/admin/site-reviews/online")
def change_online(body: OnlineBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    admin["detail"] = "affichés sur le site" if body.online else "rendus privés"
    site_reviews.set_online(body.online)
    return site_reviews.for_admin()


@router.post("/api/admin/site-reviews/{review_id}/accept")
def accept(review_id: int, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    """To turn one down: the same measure as after a report, with its reasons (``/restrictions``)."""
    admin |= admin_journal.account_line(site_reviews.accept(review_id))
    return site_reviews.for_admin()
