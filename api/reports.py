"""Reporting a content: open to everybody, as the European regulation asks."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field

from api.deps import optional_user
from api.throttle import check_report_limit
from services import reports

router = APIRouter(tags=["reports"])


class ReportBody(BaseModel):
    kind: str = Field(max_length=40)
    target_id: str = Field(max_length=64)
    reason: str = Field(max_length=40)
    details: str = Field(max_length=reports.MAX_DETAILS)
    # The person believes in good faith that the report is accurate and complete.
    good_faith: bool = False
    # Only for a visitor: an account has its own.
    name: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=254)


@router.post("/reports", dependencies=[Depends(check_report_limit)])
def post_report(
    body: ReportBody, background: BackgroundTasks, user: dict[str, Any] | None = Depends(optional_user)
) -> dict[str, str]:
    saved = reports.report(body.model_dump(), user)
    if not saved["again"]:
        background.add_task(reports.tell_received, saved)
    return {"reference": saved["reference"]}
