"""REST routes of the companies and schools that recommend DowsonBost."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import current_user
from services import recommendations
from services.companies import CompanyError

router = APIRouter(tags=["recommendations"])


class RecommendationCode(BaseModel):
    code: str = Field(min_length=1, max_length=100)


@router.get("/recommendations")
def read_recommendations(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """Shared by the recruiters of a company."""
    if user["account_type"] not in ("company", "school"):
        raise CompanyError("company.error.companies_only", status=403)
    return recommendations.recommendation_home(int(user.get("company_id") or user["id"]))


@router.post("/auth/recommendation")
def read_recommendation_link(body: RecommendationCode) -> dict[str, str]:
    """Open to visitors: the name of the organisation, before creating an account."""
    return recommendations.read_link(body.code)
