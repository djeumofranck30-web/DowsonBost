"""FastAPI REST API for DowsonBost."""

from __future__ import annotations

import json
import re
from base64 import b64encode
from functools import lru_cache
from hashlib import sha256
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from psycopg import DataError
from pydantic import BaseModel, EmailStr, Field
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

import email_service
from auth import (
    account_exists,
    AccountBlocked,
    EmailNotConfirmed,
    authenticate_user,
    delete_user_account,
    init_db,
    register_user,
    request_password_reset_code,
    request_password_reset_email,
    reset_password_with_token,
    user_is_admin,
    verify_password_reset_code,
)
from config import get_database_password, get_database_url
from database import configure_database
from i18n import set_locale, t
from observability import get_logger, setup_logging
from persistence import list_analyses as list_user_analyses
from services import referrals
from services.saved_keys import KeyChangeError
from services.gdpr_export import export_user_data
from api.admin import router as admin_router
from api.admin_tools import router as admin_tools_router
from api.candidate import router as candidate_router
from api.meta import router as meta_router
from api.offer_pages import router as offer_pages_router
from api.applying import router as applying_router
from api.background import router as background_router
from api.deps import current_user
from api.google import router as google_router
from api.schemas import RegisterRequest, TokenResponse
from api.security import create_access_token, decode_access_token
from api.single_host import PAGE_POLICY
from api.serializers import public_analysis_summary, public_user
from api.throttle import LoginAttempt, check_public_form_limit
from api.company import router as company_router
from api.minors import router as minors_router
from api.meetings import router as meetings_router
from api.ai_services import router as ai_services_router
from api.service_keys import router as service_keys_router
from api.follow_up import router as follow_up_router
from api.student_life import router as student_life_router
from api.recruitment_link import router as recruitment_router
from api.reports import router as reports_router
from api.recommendations import router as recommendations_router
from api.practice import router as practice_router
from api.career import router as career_router
from api.schools import router as schools_router
from api.site_reviews import router as site_reviews_router
from api.support import router as support_router
from api.two_factor import router as two_factor_router
from services import account_failures, features
from services.admin import ADMIN_INDEX_PATH
from services.companies import CompanyError
from services.site_health import site_problems
from services.two_factor import TwoFactorError

setup_logging()
logger = get_logger(__name__)

app = FastAPI(title="DowsonBost API", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RequestLocale:
    """Server messages follow the candidate's language (sent by the interface)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            request = Request(scope)
            lang = request.headers.get("x-dowsonbost-lang") or request.query_params.get("lang") or ""
            if lang:
                set_locale(lang)
        await self.app(scope, receive, send)


class ClosedFeatures:
    """Answers in place of the parts of the site that the administrators closed (services/features.py)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] != "OPTIONS" and not scope["path"].startswith("/health"):
            known = features.cached()
            if known is None:
                known = await run_in_threadpool(_saved_features)
            message = features.closed_message(scope["method"], scope["path"], known)
            if message:
                answer = JSONResponse({"detail": message}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
                await answer(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _saved_features() -> dict[str, dict[str, Any]]:
    try:
        return features.saved()
    except Exception:  # noqa: BLE001 — the route tells what is wrong with the database
        logger.warning("Closed features not read", exc_info=True)
        return {}


class FailureWatch:
    """The administrators learn of each answer 5xx, with the account it was for: services/account_failures.py.

    Not of a 503: the part is closed, or a setting is missing on the server.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        code, body, failure = 0, b"", None

        async def watched(message: Message) -> None:
            nonlocal code, body
            if message["type"] == "http.response.start":
                code = message["status"]
            elif code >= 500 and len(body) < 4000:
                body += message.get("body", b"")
            await send(message)

        try:
            await self.app(scope, receive, watched)
        except ClientDisconnect:
            raise
        except Exception as exc:  # noqa: BLE001 — raised again below, for the logs
            failure = exc
            if not code:
                answer = JSONResponse({"detail": t("api.technical_problem")}, status_code=500)
                await answer(scope, receive, watched)
        if failure or (code >= 500 and code != status.HTTP_503_SERVICE_UNAVAILABLE):
            await run_in_threadpool(_tell_failure, Request(scope), code if code >= 500 else 500, body, failure)
        if failure:
            raise failure


def _tell_failure(request: Request, code: int, body: bytes, failure: Exception | None) -> None:
    token = request.headers.get("authorization", "").partition(" ")[2]
    session = (decode_access_token(token) if token else None) or {}
    try:
        shown = str(json.loads(body)["detail"])
    except (ValueError, KeyError, TypeError):
        shown = ""
    account_failures.record_server_failure(
        user_id=0 if session.get("adm") else int(session.get("sub") or 0),
        method=request.method,
        route=getattr(request.scope.get("route"), "path", "") or "adresse inconnue",
        path=request.url.path,
        page=request.headers.get("referer", ""),
        status=code,
        exc=failure,
        shown=shown,
    )


app.add_middleware(ClosedFeatures)
app.add_middleware(RequestLocale)
app.add_middleware(FailureWatch)


app.include_router(admin_router)
app.include_router(admin_tools_router)
app.include_router(support_router)
app.include_router(candidate_router)
app.include_router(meta_router)
app.include_router(applying_router)
app.include_router(company_router)
app.include_router(meetings_router)
app.include_router(recruitment_router)
app.include_router(offer_pages_router)
app.include_router(background_router)
app.include_router(google_router)
app.include_router(two_factor_router)
app.include_router(reports_router)
app.include_router(site_reviews_router)
app.include_router(schools_router)
app.include_router(student_life_router)
app.include_router(follow_up_router)
app.include_router(ai_services_router)
app.include_router(service_keys_router)
app.include_router(recommendations_router)
app.include_router(career_router)
app.include_router(practice_router)
app.include_router(minors_router)


@app.exception_handler(CompanyError)
@app.exception_handler(TwoFactorError)
@app.exception_handler(KeyChangeError)
@app.exception_handler(AccountBlocked)
def refused_request(_request: Request, exc: CompanyError | TwoFactorError | AccountBlocked) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.exception_handler(DataError)
def refused_value(request: Request, exc: DataError) -> JSONResponse:
    """A value PostgreSQL cannot store: a NUL character, a number too large."""
    logger.warning("Value refused by the database on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse({"detail": t("api.invalid_value")}, status_code=status.HTTP_400_BAD_REQUEST)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)
    # Only for a new account: the code that proves the address.
    code: str = Field(default="", max_length=32)
    # Only with two-factor authentication: the code of the phone app, or a recovery code.
    otp: str = Field(default="", max_length=40)


class PasswordResetCodeRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2)


class PasswordResetVerifyRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=4, max_length=16)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=8)
    new_password: str = Field(min_length=8)


class MessageResponse(BaseModel):
    message: str


@app.on_event("startup")
def _startup() -> None:
    configure_database(get_database_url(), password=get_database_password())
    init_db()
    logger.info("API startup complete")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/full")
def full_health(response: Response) -> dict[str, Any]:
    """For the check from outside (.github/workflows/watch-site.yml): 503 when something is stopped."""
    problems = site_problems()
    if problems:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "down" if problems else "ok", "problems": problems}


@app.get("/dashboard", include_in_schema=False)
@app.get("/dashboard/", include_in_schema=False)
def admin_dashboard_page() -> FileResponse:
    if not ADMIN_INDEX_PATH.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard introuvable")
    return FileResponse(
        ADMIN_INDEX_PATH, media_type="text/html", headers={"Content-Security-Policy": _dashboard_policy()}
    )


@lru_cache(maxsize=1)
def _dashboard_policy() -> str:
    """The scripts written in this page run, no other one: each is named by its fingerprint."""
    page = ADMIN_INDEX_PATH.read_text(encoding="utf-8")
    scripts = re.findall(r"<script>(.*?)</script>", page, flags=re.DOTALL)
    names = " ".join(f"'sha256-{b64encode(sha256(script.encode()).digest()).decode()}'" for script in scripts)
    return PAGE_POLICY.replace("script-src 'self'", f"script-src {names}")


@app.post(
    "/auth/register",
    response_model=MessageResponse,
    dependencies=[Depends(check_public_form_limit)],
)
def register(body: RegisterRequest) -> MessageResponse:
    known = account_exists(str(body.email))
    ok, message = register_user(**body.model_dump(exclude={"invited_by"}))
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    if not known:
        referrals.remember(str(body.email), body.invited_by)
    return MessageResponse(message=message)


@app.post("/auth/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request) -> TokenResponse:
    """403 means the password is right but the address must be confirmed with ``code``,
    428 that the account also asks for ``otp``.
    """
    attempt = LoginAttempt(request, str(body.email))
    try:
        ok, message, user = authenticate_user(body.email, body.password, body.code, body.otp)
    except EmailNotConfirmed as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if not ok or not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=message)
    attempt.accepted()
    token = create_access_token(user, two_factor=user["two_factor"])
    return TokenResponse(access_token=token, user=public_user(user))


@app.post(
    "/auth/password-reset/code",
    response_model=MessageResponse,
    dependencies=[Depends(check_public_form_limit)],
)
def password_reset_code(body: PasswordResetCodeRequest, background: BackgroundTasks) -> MessageResponse:
    """The same answer, as fast, with or without an account: nobody learns who is registered."""
    if not email_service.email_configured():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=t("email.service_not_configured"))
    background.add_task(request_password_reset_code, str(body.email), body.full_name)
    return MessageResponse(message=t("auth.reset.code_sent"))


@app.post("/auth/password-reset/verify")
def password_reset_verify(body: PasswordResetVerifyRequest) -> dict[str, Any]:
    ok, message, reset_token = verify_password_reset_code(str(body.email), body.code)
    if not ok or not reset_token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    return {"message": message, "reset_token": reset_token}


@app.post(
    "/auth/password-reset/request",
    response_model=MessageResponse,
    dependencies=[Depends(check_public_form_limit)],
)
def password_reset_request(body: PasswordResetRequest, background: BackgroundTasks) -> MessageResponse:
    background.add_task(request_password_reset_email, body.email)
    return MessageResponse(message=t("auth.reset.email_sent"))


@app.post("/auth/password-reset/confirm", response_model=MessageResponse)
def password_reset_confirm(body: PasswordResetConfirm) -> MessageResponse:
    ok, message = reset_password_with_token(body.token, body.new_password)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    return MessageResponse(message=message)


@app.get("/users/me")
def read_current_user(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    payload = public_user(user)
    payload["is_admin"] = user_is_admin(user)
    return payload


@app.get("/users/me/export")
def export_current_user(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """RGPD data portability: JSON export of the candidate's own records."""
    return export_user_data(user)


@app.delete("/users/me", response_model=MessageResponse)
def delete_current_user(user: dict[str, Any] = Depends(current_user)) -> MessageResponse:
    ok, message = delete_user_account(int(user["id"]))
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    return MessageResponse(message=message)


@app.get("/analyses")
def list_my_analyses(user: dict[str, Any] = Depends(current_user)) -> list[dict[str, Any]]:
    return [public_analysis_summary(row) for row in list_user_analyses(int(user["id"]))]
