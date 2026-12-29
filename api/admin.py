"""Admin REST routes for the DowsonBost dashboard."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field

from api.deps import current_admin
from api.security import create_admin_token
from api.throttle import LoginAttempt
from auth import authenticate_admin, get_user_by_id, require_code
from services.admin_team import TABS, only_open, role_of
from services.admin import (
    admin_delete_user,
    list_candidates,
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
from services.organisation_stats import organisation_statistics
from services.fairness import check_fairness
from services.offer_collection import collection_report
from services.company_registry import look_up_siret, same_name
from services.eu_vat import clean_vat_number, look_up_vat
from services.companies import (
    STATUS_APPROVED,
    STATUS_PENDING,
    get_company,
    list_companies,
    notify,
    set_company_status,
    tell_refusal,
)
from services import admin_journal, help_desk, minors, offer_checks, recommendations, reports
from services.company_team import notify_team
from services.company_showcase import list_posts
from services.push import tell_support_reply
from services.schools import get_school, list_schools, set_school_status
from services.two_factor import admin_account, disable, user_account
from services.support import (
    admin_support_conversations,
    admin_support_thread,
    admin_support_unread,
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


class BirthDateRequest(BaseModel):
    birth_date: str = Field(max_length=10)


class AdminTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class SupportReplyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class CompanyStatusRequest(BaseModel):
    status: str
    reason: str = Field(default="", max_length=6000)


class Reasoning(BaseModel):
    """Sent to the author with the decision."""

    measure: str = ""
    ground: str = ""
    basis: str = Field(default="", max_length=1000)
    explanation: str = Field(default="", max_length=6000)


class ReportDecision(Reasoning):
    outcome: str


class Restriction(Reasoning):
    kind: str
    target_id: str


class AlertReadRequest(BaseModel):
    event_ids: list[int] = Field(default_factory=list)
    all_unread: bool = False


@router.post("/login", response_model=AdminTokenResponse)
def admin_login(body: AdminLoginRequest, request: Request) -> AdminTokenResponse:
    attempt = LoginAttempt(request, str(body.email), "admin")
    ok, message, admin = authenticate_admin(body.email, body.password)
    if not ok or not admin:
        admin_journal.record("sign_in.refused", email=str(body.email).lower())
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=message)
    protected = require_code(admin_account(str(admin["email"])), body.otp, str(admin["email"]))
    attempt.accepted()
    admin_journal.record("sign_in", email=str(admin["email"]).lower(), role=role_of(str(admin["email"]).lower()))
    token = create_admin_token(str(admin["email"]), int(admin.get("id") or 0), two_factor=protected)
    return AdminTokenResponse(access_token=token)


@router.get("/overview")
def admin_overview(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    role = str(user["admin_role"])
    payload = only_open(platform_overview(), role)
    payload["viewer"] = {
        "id": int(user.get("id") or 0),
        "email": user.get("email") or "",
        "full_name": user.get("full_name") or "",
        "role": role,
        "tabs": TABS[role],
    }
    return payload


@router.get("/statistics")
def admin_statistics(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return platform_statistics()


@router.get("/organisations/statistics")
def admin_organisation_statistics(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return organisation_statistics()


@router.get("/fairness")
def admin_fairness(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    """The same CV with another name, age, origin…: does the score move?"""
    return check_fairness()


@router.get("/collection")
def admin_collection(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return collection_report()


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
def admin_users(
    q: str = Query(default="", max_length=200),
    blocked: bool = False,
    page: int = Query(default=1, ge=1, le=1_000_000),
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    return list_candidates(q, blocked_only=blocked, page=page)


@router.post("/users/{user_id}/unblock")
def admin_unblock_user(
    user_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    """Blocking goes through ``/restrictions``, with the reasons told to the candidate."""
    decision = reports.unblock(user_id)
    if decision:
        background.add_task(reports.tell_decision, decision)
    return _after_decision()


@router.post("/users/{user_id}/two-factor/reset")
def admin_reset_user_two_factor(
    user_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, bool]:
    _reset_two_factor(get_user_by_id(int(user_id)), int(user_id), background)
    return {"ok": True}


@router.put("/users/{user_id}/birth-date")
def admin_correct_birth_date(
    user_id: int, body: BirthDateRequest, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, bool]:
    """Candidates say it once: a mistake is corrected here. The date itself is not written in the journal."""
    minors.correct_birth_date(user_id, body.birth_date)
    return {"ok": True}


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
    company = set_company_status(int(company_id), body.status, body.reason)
    user["detail"] = _STATUS_NAMES.get(body.status, body.status)
    if company["status"] != before and company["status"] != STATUS_PENDING:
        if company["status"] == STATUS_APPROVED:
            background.add_task(notify, int(company_id), "approved", "/", company=company["name"])
            background.add_task(recommendations.thank, int(company_id), company["name"])
        else:
            background.add_task(tell_refusal, int(company_id), "refused", company["name"], company["refusal_reason"])
    return {"company": company}


@router.get("/schools/{school_id}/registry")
def admin_school_registry(school_id: int, user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    school = get_school(int(school_id)) or {"name": "", "registration_number": ""}
    found = look_up_siret(school["registration_number"])
    return {**found, "same_name": same_name(school["name"], found.get("name", ""))}


@router.post("/schools/{school_id}/status")
def admin_school_status(
    school_id: int,
    body: CompanyStatusRequest,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    school, changed = set_school_status(int(school_id), body.status, body.reason)
    user["detail"] = _STATUS_NAMES.get(body.status, body.status)
    if changed and school["status"] != STATUS_PENDING:
        if school["status"] == STATUS_APPROVED:
            background.add_task(notify, int(school_id), "school_approved", "/", company=school["name"])
            background.add_task(recommendations.thank, int(school_id), school["name"])
        else:
            background.add_task(tell_refusal, int(school_id), "school_refused", school["name"], school["refusal_reason"])
    return {"schools": list_schools()}


@router.get("/reports")
def admin_reports(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    return {"reports": reports.list_reports()}


_STATUS_NAMES = {"approved": "validée", "refused": "refusée ou suspendue", "pending": "remise en attente"}
_CONTENT_NAMES = {
    "offer": "Offre", "company": "Page d’entreprise", "school": "Page d’école", "school_account": "École",
    "message": "Message", "post": "Publication", "review": "Avis", "image": "Image", "candidate": "Compte",
}


def _name_content(user: dict[str, Any], report: dict[str, Any], outcome: str) -> None:
    """For the journal: the reference leads to the whole decision."""
    if report["author_id"]:
        user |= admin_journal.account_line(int(report["author_id"]))
    kind = _CONTENT_NAMES.get(str(report["kind"]), str(report["kind"]))
    user["detail"] = ", ".join(part for part in (kind, outcome, f"référence {report['reference']}") if part)


def _after_decision() -> dict[str, Any]:
    return {"reports": reports.list_reports(), "companies": list_companies(), "schools": list_schools()}


@router.post("/reports/{report_id}/decision")
def admin_decide_report(
    report_id: int,
    body: ReportDecision,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    decided = reports.decide(report_id, body.model_dump())
    _name_content(user, decided[0], "retiré" if body.outcome == reports.REMOVED else "laissé en ligne")
    background.add_task(reports.tell_decision, decided)
    return _after_decision()


@router.post("/reports/{report_id}/restore")
def admin_restore_content(
    report_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    restored = reports.restore(report_id)
    if restored:
        _name_content(user, restored[0], "")
    background.add_task(reports.tell_decision, restored)
    return _after_decision()


@router.get("/offers/checking")
def admin_offers_to_check(user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    """Offers that look like a fraud: they wait for a person before going online."""
    return {"offers": offer_checks.waiting_offers()}


@router.post("/offers/{offer_id}/accept")
def admin_accept_offer(
    offer_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    """To refuse it: the same measure as after a report, with its reasons (``/restrictions``)."""
    offer = offer_checks.accept(offer_id)
    user |= admin_journal.account_line(int(offer["company_id"]))
    user["detail"] = str(offer["title"])
    background.add_task(
        notify_team, offer["company_id"], "offer_accepted", f"/offres/{offer_id}", offers={offer_id}, title=offer["title"]
    )
    return {"offers": offer_checks.waiting_offers()}


@router.post("/restrictions")
def admin_restrict_content(
    body: Restriction, background: BackgroundTasks, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    """Suspended company, blocked candidate, unsuitable picture or post, without any report: they are told why."""
    decision = reports.restrict(body.model_dump())
    _name_content(user, decision, "")
    background.add_task(reports.tell_decision, [decision])
    return _after_decision()


@router.get("/companies/{company_id}/posts")
def admin_company_posts(company_id: int, user: dict[str, Any] = Depends(current_admin)) -> dict[str, Any]:
    """News, testimonials and job sheets of a company, or news of a school, taken down or not."""
    return {"posts": list_posts(int(company_id), removed=True)}


@router.post("/companies/{company_id}/two-factor/reset")
def admin_reset_company_two_factor(
    company_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    _reset_two_factor(get_company(int(company_id)), int(company_id), background)
    return {"companies": list_companies()}


@router.post("/schools/{school_id}/two-factor/reset")
def admin_reset_school_two_factor(
    school_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(current_admin)
) -> dict[str, Any]:
    _reset_two_factor(get_school(int(school_id)), int(school_id), background)
    return {"schools": list_schools()}


def _reset_two_factor(owner: dict[str, Any] | None, user_id: int, background: BackgroundTasks) -> None:
    """The person lost their phone and their recovery codes."""
    if not owner or not disable(user_account(user_id)):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aucune double authentification active.")
    account = get_user_by_id(user_id) or {}
    record_two_factor_change(user_id=user_id, email=str(account.get("email") or ""), enabled=False, by_admin=True)
    background.add_task(notify, user_id, "two_factor_off", "/profil?onglet=compte")


@router.get("/support/conversations")
def admin_support_inbox(
    q: str = Query(default="", max_length=200),
    state: str = Query(default="", max_length=20),
    mine: bool = False,
    user: dict[str, Any] = Depends(current_admin),
) -> dict[str, Any]:
    """``state``: ``todo``, or one of ``help_desk.STATUSES``."""
    statuses = help_desk.TO_DO if state == "todo" else (state,) if state else ()
    figures = help_desk.figures()
    return {
        "conversations": admin_support_conversations(q, statuses=statuses, assigned_to=user["email"] if mine else ""),
        "unread": admin_support_unread(),
        "to_do": figures["to_do"],
        "figures": figures,
        "helpers": help_desk.helpers(),
        "categories": help_desk.CATEGORIES,
        "statuses": help_desk.STATUSES,
    }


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
    background: BackgroundTasks,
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
    background.add_task(tell_support_reply, int(user_id), str(saved["body"]))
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
        "request": space,
        "notes": help_desk.notes(int(conversation_id)),
        "user": public_user_record(target),
        "messages": [public_support_message(item) for item in thread],
    }


@router.post("/support/threads/{conversation_id}")
def admin_support_conversation_reply(
    conversation_id: int,
    body: SupportReplyRequest,
    background: BackgroundTasks,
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
    user |= admin_journal.account_line(int(space["user_id"]))
    background.add_task(tell_support_reply, int(space["user_id"]), str(saved["body"]))
    return {"message": message, "item": public_support_message(saved)}
