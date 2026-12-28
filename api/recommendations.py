"""REST routes of the companies and schools that recommend DowsonBost, and of the candidates who invite their friends."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import current_candidate, current_user
from services import recommendations, referrals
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


class SeenFriends(BaseModel):
    count: int = Field(ge=0)


@router.get("/me/referrals")
def read_referrals(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return referrals.home(int(user["id"]))


@router.put("/me/referrals/seen")
def see_referrals(body: SeenFriends, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    referrals.mark_seen(int(user["id"]), body.count)
    return {"ok": True}


@router.post("/auth/referral")
def read_referral_link(body: RecommendationCode) -> dict[str, str]:
    """Open to visitors: the first name of the friend, before creating an account."""
    return referrals.read_link(body.code)
