"""Admin REST routes for the DowsonBost dashboard."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field

from api.deps import current_admin
from api.security import create_admin_token
from api.throttle import LoginAttempt
from auth import authenticate_admin, get_user_by_id, require_code
from services.admin import (
    admin_delete_user,
    list_registered_users,
    platform_overview,
    platform_statistics,
    public_user_record,
)
from services.admin_events import (
    list_admin_alerts,
    list_admin_events,
    mark_admin_events_read,
    record_two_factor_change,
)
from services.company_registry import look_up_siret, same_name
from services.eu_vat import clean_vat_number, look_up_vat
from services.companies import STATUS_PENDING, get_company, list_companies, notify, set_company_status
from services.company_images import remove_by_admin
from services.company_showcase import list_posts, set_post_removed
from services.two_factor import admin_account, disable, user_account
from services.support import (
    admin_support_conversations,
    admin_support_thread,
    get_support_conversation,
    mark_admin_support_read,
    public_support_message,
    send_admin_support_reply,
    start_admin_support_conversation,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


class AdminLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)
    otp: str = Field(default="", max_length=40)


class AdminTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class SupportReplyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class CompanyStatusRequest(BaseModel):
    status: str


class PostRemovedRequest(BaseModel):
    removed: bool


class AlertReadRequest(BaseModel):
    event_ids: list[int] = Field(default_factory=list)
    all_unread: bool = False


@router.post("/login", response_model=AdminTokenResponse)
def admin_login(body: AdminLoginRequest, request: Request) -> AdminTokenResponse:
    attempt = LoginAttempt(request, str(body.email), "admin")
    ok, message, admin = authenticate_admin(body.email, body.password)
    if not ok or not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=message)
    protected = require_code(admin_account(str(admin["email"])), body.otp, str(admin["email"]))
    attempt.accepted()
    token = create_admin_token(str(admin["email"]), int(admin.get("id") or 0), two_factor=protected)
    return AdminTokenResponse(access_token=token)


@router.get("/overview")
def admin_overview(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    payload = platform_overview()
    payload["viewer"] = {
        "id": int(user.get("id") or 0),
        "email": user.get("email") or "",
        "full_name": user.get("full_name") or "",
    }
    return payload


@router.get("/statistics")
def admin_statistics(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return platform_statistics()


@router.get("/events")
def admin_events(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return {"events": list_admin_events(limit=200)}


@router.get("/alerts")
def admin_alerts(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return {"alerts": list_admin_alerts(limit=100)}


@router.post("/alerts/read")
def admin_alerts_read(
    body: AlertReadRequest,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    updated = mark_admin_events_read(body.event_ids, all_unread=body.all_unread)
    return {"updated": updated, "alerts": list_admin_alerts(limit=100)}


@router.get("/users")
def admin_users(user: dict[str, Any] = Depends(current_admin)) -> list[dict[str, Any]]:
    return [public_user_record(item) for item in list_registered_users()]


@router.delete("/users/{user_id}")
def admin_remove_user(user_id: int, user: dict[str, Any] = Depends(current_admin)) -> dict[str, str]:
    ok, message = admin_delete_user(user, int(user_id))
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    return {"message": message}


@router.get("/companies")
def admin_companies(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return {"companies": list_companies()}


@router.get("/companies/{company_id}/registry")
def admin_company_registry(company_id: int, user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    """Compare a company with the French register, or with VIES for the rest of the European Union."""
    company = get_company(int(company_id)) or {"country": "", "vat_number": ""}
    vat_number = clean_vat_number(company["vat_number"], company["country"])
    if company["country"] == "France":
        found = look_up_siret(company["registration_number"])
    elif vat_number:
        found = look_up_vat(vat_number)
    else:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Aucun numéro SIRET ou de TVA européen à vérifier."
        )
    return {**found, "same_name": same_name(company["name"], found.get("name", ""))}


@router.post("/companies/{company_id}/status")
def admin_company_status(
    company_id: int,
    body: CompanyStatusRequest,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    before = (get_company(int(company_id)) or {}).get("status")
    company = set_company_status(int(company_id), body.status)
    if company["status"] != before and company["status"] != STATUS_PENDING:
        background.add_task(notify, int(company_id), company["status"], "/", company=company["name"])
    return {"company": company}


@router.delete("/company-images/{token}")
def admin_remove_company_image(
    token: str, background: BackgroundTasks, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    """Unsuitable logo or picture: the company is told by e-mail."""
    background.add_task(notify, remove_by_admin(token), "image_removed", "/support")
    return {"companies": list_companies()}


@router.get("/companies/{company_id}/posts")
def admin_company_posts(company_id: int, user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    """News, testimonials and job sheets of a company, taken down or not."""
    return {"posts": list_posts(int(company_id), removed=True)}


@router.put("/company-posts/{post_id}/removed")
def admin_remove_company_post(
    post_id: int,
    body: PostRemovedRequest,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, bool]:
    """Take a post down, or put it back. The company is told by e-mail when it is taken down."""
    company_id = set_post_removed(post_id, body.removed)
    if company_id and body.removed:
        background.add_task(notify, company_id, "post_removed", "/support")
    return {"removed": body.removed}


@router.post("/companies/{company_id}/two-factor/reset")
def admin_reset_company_two_factor(
    company_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    """The company lost its phone and its recovery codes."""
    company = get_company(int(company_id))
    if not company or not disable(user_account(company_id)):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aucune double authentification active.")
    owner = get_user_by_id(int(company_id)) or {}
    record_two_factor_change(user_id=int(company_id), email=str(owner.get("email") or ""), enabled=False, by_admin=True)
    background.add_task(notify, int(company_id), "two_factor_off", "/profil")
    return {"companies": list_companies()}


@router.get("/support/conversations")
def admin_support_inbox(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return {"conversations": admin_support_conversations()}


@router.get("/support/conversations/{user_id}")
def admin_support_user_thread(
    user_id: int,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    target = get_user_by_id(int(user_id))
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")
    mark_admin_support_read(int(user_id))
    thread = admin_support_thread(int(user_id))
    return {
        "user_id": int(user_id),
        "user": public_user_record(target),
        "messages": [public_support_message(item) for item in thread],
    }


@router.post("/support/conversations/{user_id}")
def admin_support_user_reply(
    user_id: int,
    body: SupportReplyRequest,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    ok, message, saved = send_admin_support_reply(
        int(user_id),
        body.body,
        admin_id=int(user.get("id") or 0) or None,
        admin_email=str(user.get("email") or ""),
    )
    if not ok or not saved:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    return {"message": message, "item": public_support_message(saved)}


@router.post("/support/users/{user_id}/conversations")
def admin_create_support_conversation(
    user_id: int,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    created = start_admin_support_conversation(int(user_id))
    if not created:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")
    return {"conversation": created}


@router.get("/support/threads/{conversation_id}")
def admin_support_conversation_thread(
    conversation_id: int,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    space = get_support_conversation(int(conversation_id))
    if not space:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable.")
    target = get_user_by_id(int(space["user_id"]))
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")
    mark_admin_support_read(int(space["user_id"]), conversation_id=int(conversation_id))
    thread = admin_support_thread(int(space["user_id"]), conversation_id=int(conversation_id))
    return {
        "user_id": int(space["user_id"]),
        "conversation_id": int(conversation_id),
        "user": public_user_record(target),
        "messages": [public_support_message(item) for item in thread],
    }


@router.post("/support/threads/{conversation_id}")
def admin_support_conversation_reply(
    conversation_id: int,
    body: SupportReplyRequest,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    space = get_support_conversation(int(conversation_id))
    if not space:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable.")
    ok, message, saved = send_admin_support_reply(
        int(space["user_id"]),
        body.body,
        admin_id=int(user.get("id") or 0) or None,
        admin_email=str(user.get("email") or ""),
        conversation_id=int(conversation_id),
    )
    if not ok or not saved:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    return {"message": message, "item": public_support_message(saved)}
