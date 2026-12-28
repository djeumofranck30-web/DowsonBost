"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from auth import AccountBlocked, admin_password_mark, get_user_by_id
from i18n import t
from api.security import decode_access_token
from services import admin_journal, company_roles
from services.admin_team import allowed, role_of
from services.two_factor import admin_account, is_enabled

bearer = HTTPBearer(auto_error=False)


def _require_second_factor(payload: dict[str, Any], enabled: bool) -> None:
    """Sessions opened with the password alone end when two-factor authentication is turned on."""
    if enabled and not payload.get("mfa"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=t("two_factor.sign_in_again"))


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token")
    payload = decode_access_token(credentials.credentials)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    user = get_user_by_id(int(payload["sub"]))
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    if payload.get("pwd") != user["password_mark"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=t("auth.session.password_changed"))
    if user["blocked_at"]:
        raise AccountBlocked
    _require_second_factor(payload, user["two_factor"])
    return user


def optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict[str, Any] | None:
    """For the routes open to visitors: None without a token."""
    return current_user(credentials) if credentials else None


def current_candidate(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    if user["account_type"] != "candidate":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=t("company.error.candidates_only"))
    return user


def current_company(request: Request, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """A recruiter, for what their role allows: see ``services.company_roles``."""
    if user["account_type"] != "company":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=t("company.error.companies_only"))
    company_roles.check(user, request.method, request.url.path, request.path_params)
    return user


def current_school(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    if user["account_type"] != "school":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=t("school.error.schools_only"))
    return user


def school_owner(user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    """Legal details, public page and team: only for the account that created the school."""
    if user["school_id"] != user["id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=t("company.error.owner_only"))
    return user


def company_owner(user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    """Legal details, public page and team: only for the account that created the company."""
    if user["company_id"] != user["id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=t("company.error.owner_only"))
    return user


def approved_company(user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    """Data about candidates is closed to a company that is waiting for approval or suspended."""
    from services.company_offers import require_approved

    require_approved(int(user["company_id"]))
    return user


def approved_school(user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    """Its students, and what it sends them, are closed to a school waiting for approval, refused or suspended."""
    from services.companies import STATUS_APPROVED
    from services.schools import get_school

    if (get_school(int(user["school_id"])) or {}).get("status") != STATUS_APPROVED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=t("school.error.not_approved"))
    return user


def current_admin(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> Iterator[dict[str, Any]]:
    """An administrator, for what their role allows. What they change is written in ``services.admin_journal``,
    where a route can add a few words with ``user["detail"]``, or a better ``user["target"]``."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token")
    payload = decode_access_token(credentials.credentials)
    if not payload or not payload.get("adm"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès réservé aux administrateurs.",
        )
    mark = admin_password_mark(str(payload.get("email") or ""))
    if not mark or payload.get("pwd") != mark:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=t("auth.session.password_changed"))
    _require_second_factor(payload, is_enabled(admin_account(str(payload.get("email") or ""))))
    role = role_of(str(payload.get("email") or ""))
    if not allowed(role, request.method, request.url.path.split("/api/admin", 1)[-1]):
        if request.method != "GET":
            admin_journal.record_refusal(
                str(payload["email"]), role, request.method, request.scope["route"].path, request.path_params
            )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Votre rôle n'ouvre pas cette partie.")
    try:
        user_id = int(payload.get("sub") or 0)
    except (TypeError, ValueError):
        user_id = 0
    admin = {
        "id": user_id,
        "email": str(payload.get("email") or ""),
        "full_name": "Administrateur",
        "is_admin": True,
        "admin_authenticated": True,
        "admin_role": role,
    }
    line = admin_journal.begin(admin, request.method, request.scope["route"].path, request.path_params)
    yield admin  # a refusal of the route is raised here: nothing changed, nothing is written
    if line:
        line |= {key: admin[key] for key in ("target", "account_id", "detail") if key in admin}
        admin_journal.record(**line)
