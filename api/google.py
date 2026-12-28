"""Sign in and sign up with Google (candidates)."""

from __future__ import annotations

import hmac
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from api.schemas import GoogleRegisterRequest
from api.security import create_access_token, read_ticket, sign_ticket
from api.serializers import public_user
from api.throttle import LoginAttempt, check_public_form_limit
from auth import (
    authenticate_user,
    find_google_account,
    link_google_account,
    open_session,
    register_user,
    require_code,
)
from i18n import t
from services import referrals
from services.google_sign_in import GoogleSignInError, authorize_url, fetch_identity, google_configured
from services.two_factor import is_enabled, user_account

router = APIRouter(prefix="/auth/google", tags=["google"])

# Kinds of tickets. The first goes with the trip to Google, the second with the end of the sign-in,
# the last one waits for the code of the phone.
_TRIP, _IDENTITY, _SECOND_STEP = "google-trip", "google-identity", "google-second-step"


class GoogleReturn(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(max_length=200)
    # Kept by the tab that left for Google: a link made by someone else cannot be finished here.
    trip: str = Field(max_length=4096)


class GoogleLink(BaseModel):
    ticket: str = Field(max_length=4096)
    password: str = Field(min_length=1)
    # Only with two-factor authentication.
    otp: str = Field(default="", max_length=40)


class GoogleCode(BaseModel):
    ticket: str = Field(max_length=4096)
    otp: str = Field(min_length=1, max_length=40)


def _signed_in(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "signed_in",
        "access_token": create_access_token(user, two_factor=user["two_factor"]),
        "user": public_user(user),
    }


def _enter(account: dict[str, Any], email: str) -> dict[str, Any]:
    """Google replaces the password, not the code of the phone."""
    user_id = int(account["id"])
    if is_enabled(user_account(user_id)):
        return {"status": "code", "ticket": sign_ticket(_SECOND_STEP, {"user_id": user_id, "email": email}, minutes=10)}
    return _signed_in(open_session(user_id))


def _refuse_company(account: dict[str, Any] | None) -> None:
    if account and account["account_type"] != "candidate":
        raise HTTPException(status.HTTP_409_CONFLICT, detail=t("auth.google.company"))


def _identity_from(ticket: str) -> dict[str, Any]:
    identity = read_ticket(_IDENTITY, ticket)
    if not identity:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=t("auth.google.expired"))
    return identity


@router.post("/start")
def start() -> dict[str, str]:
    if not google_configured():
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=t("auth.google.failed"))
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    return {
        "url": authorize_url(state, nonce),
        "trip": sign_ticket(_TRIP, {"state": state, "nonce": nonce}, minutes=15),
    }


@router.post("/return")
def come_back(body: GoogleReturn, request: Request) -> dict[str, Any]:
    """``status``: signed_in, password (existing account to link) or sign_up (new candidate)."""
    attempt = LoginAttempt(request, "", "google")
    trip = read_ticket(_TRIP, body.trip)
    if not google_configured() or not trip or not hmac.compare_digest(trip["state"].encode(), body.state.encode()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=t("auth.google.expired"))
    try:
        identity = fetch_identity(body.code, trip["nonce"])
    except GoogleSignInError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=t("auth.google.failed")) from exc
    attempt.accepted()

    account = find_google_account(identity.sub, identity.email)
    _refuse_company(account)
    if account and account["google_sub"] == identity.sub:
        return _enter(account, identity.email)
    if account and not account["google_sub"] and identity.owns_mailbox:
        link_google_account(account["id"], identity.sub)
        return _enter(account, identity.email)
    ticket = sign_ticket(_IDENTITY, {"google_sub": identity.sub, "email": identity.email}, minutes=60)
    # Google only checked this address once, or another Google account is linked: the password decides.
    return {
        "status": "password" if account else "sign_up",
        "ticket": ticket,
        "email": identity.email,
        "full_name": identity.full_name,
    }


@router.post("/code")
def give_code(body: GoogleCode, request: Request) -> dict[str, Any]:
    """Second step after Google, for an account with two-factor authentication."""
    step = read_ticket(_SECOND_STEP, body.ticket)
    if not step:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=t("auth.google.expired"))
    attempt = LoginAttempt(request, step["email"], "google-code")
    require_code(user_account(step["user_id"]), body.otp, step["email"])
    attempt.accepted()
    return _signed_in(open_session(int(step["user_id"])))


@router.post("/link")
def link(body: GoogleLink, request: Request) -> dict[str, Any]:
    """Link Google to an existing account, with the password of this account."""
    identity = _identity_from(body.ticket)
    attempt = LoginAttempt(request, identity["email"])
    _refuse_company(find_google_account(identity["google_sub"], identity["email"]))
    ok, message, user = authenticate_user(identity["email"], body.password, otp=body.otp)
    if not ok or not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=message)
    attempt.accepted()
    link_google_account(int(user["id"]), identity["google_sub"])
    return _signed_in({**user, "google_linked": True})


@router.post("/register", dependencies=[Depends(check_public_form_limit)])
def register(body: GoogleRegisterRequest) -> dict[str, Any]:
    identity = _identity_from(body.ticket)
    profile = body.model_dump(exclude={"ticket", "invited_by"})
    ok, message = register_user(email=identity["email"], password="", google_sub=identity["google_sub"], **profile)
    account = find_google_account(identity["google_sub"], identity["email"]) if ok else None
    if not account:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=message)
    referrals.remember(identity["email"], body.invited_by)
    return _signed_in(open_session(account["id"]))
