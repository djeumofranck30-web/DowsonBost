"""Turning two-factor authentication on and off: same routes for every account and for administrators."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from api.deps import current_admin, current_user
from api.security import create_access_token, create_admin_token
from api.throttle import LoginAttempt
from auth import authenticate_admin, user_password_matches
from i18n import t
from services import two_factor
from services.admin_events import record_two_factor_change
from services.companies import notify

router = APIRouter(tags=["two-factor"])


@dataclass(frozen=True)
class Owner:
    account: str
    email: str
    user_id: int | None
    password_matches: Callable[[str], bool]
    new_token: Callable[[], str]
    # Opened with Google: a password must be chosen first.
    needs_password: bool = False


def account_owner(user: dict[str, Any] = Depends(current_user)) -> Owner:
    user_id, email = int(user["id"]), str(user["email"])
    return Owner(
        account=two_factor.user_account(user_id),
        email=email,
        user_id=user_id,
        password_matches=lambda password: user_password_matches(user_id, password),
        new_token=lambda: create_access_token(user, two_factor=True),
        needs_password=not user["has_password"],
    )


def admin_owner(admin: dict[str, Any] = Depends(current_admin)) -> Owner:
    email = str(admin["email"])
    return Owner(
        account=two_factor.admin_account(email),
        email=email,
        user_id=None,
        password_matches=lambda password: authenticate_admin(email, password)[0],
        new_token=lambda: create_admin_token(email, int(admin["id"]), two_factor=True),
    )


class PasswordBody(BaseModel):
    password: str = Field(min_length=1)


class CodeBody(BaseModel):
    code: str = Field(min_length=1, max_length=40)


class DisableBody(PasswordBody, CodeBody):
    pass


def _check_password(owner: Owner, password: str, request: Request) -> None:
    """An open session is not enough to change how the account is protected."""
    attempt = LoginAttempt(request, owner.email, "two-factor")
    if owner.needs_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=t("two_factor.password_first"))
    if not owner.password_matches(password):
        # Not 401: the interface would close the session.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=t("auth.password.current_wrong"))
    attempt.accepted()


def _check_code(check: Callable[[str, str], Any], owner: Owner, code: str) -> Any:
    try:
        return check(owner.account, code)
    except two_factor.TwoFactorError as exc:
        if exc.status == status.HTTP_401_UNAUTHORIZED:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        raise


def _add_routes(prefix: str, owner_of: Callable[..., Owner]) -> None:
    @router.get(prefix)
    def read(owner: Owner = Depends(owner_of)) -> dict[str, Any]:
        return two_factor.status(owner.account)

    @router.post(f"{prefix}/setup")
    def setup(body: PasswordBody, request: Request, owner: Owner = Depends(owner_of)) -> dict[str, str]:
        _check_password(owner, body.password, request)
        return two_factor.begin(owner.account, owner.email, owner.user_id)

    @router.post(f"{prefix}/enable")
    def enable(body: CodeBody, owner: Owner = Depends(owner_of)) -> dict[str, Any]:
        """The other open sessions are closed; ``access_token`` replaces the one of this session."""
        codes = _check_code(two_factor.enable, owner, body.code)
        record_two_factor_change(user_id=owner.user_id, email=owner.email, enabled=True)
        return {"recovery_codes": codes, "access_token": owner.new_token()}

    @router.post(f"{prefix}/disable")
    def disable(
        body: DisableBody, request: Request, background: BackgroundTasks, owner: Owner = Depends(owner_of)
    ) -> dict[str, Any]:
        _check_password(owner, body.password, request)
        _check_code(two_factor.check_code, owner, body.code)
        two_factor.disable(owner.account)
        record_two_factor_change(user_id=owner.user_id, email=owner.email, enabled=False)
        if owner.user_id:
            background.add_task(notify, owner.user_id, "two_factor_off", "/profil?onglet=compte")
        return two_factor.status(owner.account)


_add_routes("/me/two-factor", account_owner)
_add_routes("/api/admin/two-factor", admin_owner)
