"""Request and response bodies shared by the sign-up and sign-in routes."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, EmailStr, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict[str, Any] | None = None


class SignUpProfile(BaseModel):
    """Same names as the parameters of ``auth.register_user``. Only the name is needed."""

    full_name: str = Field(min_length=2)
    home_city: str = ""
    postal_code: str = ""
    admin_regions: list[str] | None = None
    selected_departments: list[dict[str, Any]] | None = None
    selected_cities: list[str] | None = None
    all_cities: bool = False
    admin_region: str = ""
    department_code: str = ""
    department_name: str = ""
    country: str = "France"
    contract_type: str = "CDI"
    geo_filter_mode: str = "departement"
    search_radius_km: int = 20
    # "": not chosen yet, like the job title and the places.
    experience_level: str = ""
    target_sectors: list[str] | None = None
    target_job_title: str = ""
    job_max_age_days: int = 7
    selected_countries: list[str] | None = None
    geo_by_country: dict[str, dict[str, Any]] | None = None
    preferred_language: str = "fr"
    phone: str = ""
    skills_text: str = Field(default="", max_length=4000)
    # "2009-05-31". Empty: asked after the sign-in, and no AI until then (``services.minors``).
    birth_date: str = Field(default="", max_length=10)
    # End of the link of a friend; not a parameter of ``register_user``.
    invited_by: str = Field(default="", max_length=100)


class RegisterRequest(SignUpProfile):
    email: EmailStr
    password: str = Field(min_length=8)


class GoogleRegisterRequest(SignUpProfile):
    ticket: str
