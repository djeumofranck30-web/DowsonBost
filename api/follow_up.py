"""Routes of the team of administrators, of what the site costs, of its results and of the testimonials."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, EmailStr, Field

from api.deps import current_admin, current_candidate, current_user
from api.throttle import check_public_form_limit
from persistence import get_active_cv_document
from services import admin_team, ai_costs, job_market, journey, testimonials

router = APIRouter(tags=["follow-up"])


class AdminBody(BaseModel):
    email: EmailStr
    full_name: str = Field(default="", max_length=200)
    role: str


class RoleBody(BaseModel):
    email: EmailStr
    role: str


class AddressBody(BaseModel):
    email: EmailStr


class PasswordBody(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=200)


class CostBody(BaseModel):
    prices: dict[str, tuple[float, float]]
    dollars: float
    budget: float


class DecisionBody(BaseModel):
    accepted: bool


class TestimonialBody(BaseModel):
    body: str = Field(max_length=2000)
    job: str = Field(default="", max_length=200)
    agreed: bool = False


@router.get("/api/admin/team")
def read_team(_: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return {"members": admin_team.list_members()}


@router.post("/api/admin/team")
def invite(body: AdminBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    admin["target"], admin["detail"] = str(body.email), f"rôle : {admin_team.ROLE_NAMES.get(body.role, body.role)}"
    link = admin_team.invite(str(body.email), body.full_name, body.role)
    return {"link": link, "members": admin_team.list_members()}


@router.put("/api/admin/team")
def change_role(body: RoleBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    admin["target"], admin["detail"] = str(body.email), f"rôle : {admin_team.ROLE_NAMES.get(body.role, body.role)}"
    admin_team.set_role(str(body.email), body.role)
    return {"members": admin_team.list_members()}


@router.post("/api/admin/team/remove")
def remove(body: AddressBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    admin["target"] = str(body.email)
    admin_team.remove(str(body.email))
    return {"members": admin_team.list_members()}


@router.post("/api/admin/invitation", dependencies=[Depends(check_public_form_limit)])
def accept(body: PasswordBody) -> dict[str, str]:
    """Without a session: the link is the proof."""
    return {"email": admin_team.accept(body.token, body.password)}


@router.get("/api/admin/costs")
def read_costs(_: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return ai_costs.costs()


@router.put("/api/admin/costs")
def save_costs(body: CostBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    admin["detail"] = f"alerte : {body.budget:g} € par mois"
    ai_costs.save_settings(body.prices, body.dollars, body.budget)
    return ai_costs.costs()


@router.get("/api/admin/journey")
def read_journey(days: int = Query(default=90, ge=0, le=3650), _: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return journey.journey(days)


@router.get("/api/admin/testimonials")
def read_testimonials(_: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return {"testimonials": testimonials.to_look_at()}


@router.post("/api/admin/testimonials/{user_id}")
def decide(user_id: int, body: DecisionBody, admin: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    admin["detail"] = "publié" if body.accepted else "refusé"
    testimonials.decide(user_id, body.accepted)
    return {"testimonials": testimonials.to_look_at()}


@router.get("/testimonials")
def read_online() -> dict[str, Any]:
    return {"testimonials": testimonials.online()}


@router.get("/me/testimonial")
def read_mine(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"testimonial": testimonials.mine(int(user["id"]))}


@router.put("/me/testimonial")
def write_mine(body: TestimonialBody, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    testimonials.write(user, body.body, body.job, body.agreed)
    return {"testimonial": testimonials.mine(int(user["id"]))}


@router.delete("/me/testimonial")
def take_back(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    testimonials.take_back(int(user["id"]))
    return {"testimonial": None}


@router.get("/me/salaries")
def read_salaries(
    title: str = Query(max_length=160, min_length=2),
    place: str = Query(default="", max_length=160),
    country: str = Query(default="France", max_length=80),
    _: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    return job_market.salaries(title, place, country)


@router.get("/me/skills-to-learn")
def read_skills(
    title: str = Query(default="", max_length=160),
    country: str = Query(default="France", max_length=80),
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    return job_market.skills_to_learn(user, get_active_cv_document(int(user["id"])), title, country)
