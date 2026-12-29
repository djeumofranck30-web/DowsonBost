"""Candidate data API used by the React interface."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel, EmailStr, Field, field_validator

from api.deps import current_candidate, current_user
from api.serializers import (
    public_analysis_job,
    public_analysis_summary,
    public_job_account,
    public_user,
)
from api.security import create_access_token
from api.slow_routes import waits
from api.throttle import LoginAttempt, check_public_form_limit
from auth import (
    change_password,
    delete_user_account,
    get_user_by_id,
    update_user_cv_style,
    update_user_preferred_language,
    update_user_profile,
)
from constants import ANALYSIS_JOB_MAX_PDF_BYTES
from cv_layout import application_document, pdf_picture
from database import connect
from i18n import get_locale, t
from job_filters import profile_ready_for_matching
from latex_engine import LatexError
from persistence import (
    already_applied_to_company,
    already_applied_to_offer,
    analysis_to_session_dict,
    applications_csv,
    applications_needing_followup,
    best_open_offers,
    connect_job_account,
    control_center_counts,
    count_user_applications,
    disconnect_job_account,
    get_active_cv_document,
    get_analysis,
    get_analysis_apply_context,
    get_analysis_result,
    get_analysis_results_by_ids,
    get_notification_settings,
    list_analyses,
    list_connected_job_accounts,
    list_dashboard_results,
    list_user_applications,
    record_application,
    save_generated_documents,
    save_notification_settings,
    update_application_status,
)
from services import new_job, push, school_outcomes, school_report, school_shares, tracked_offers
from services.analysis_queue import (
    enqueue_analysis_job,
    get_analysis_job,
    get_latest_analysis_job,
)
from services.company_chat import CANDIDATE, unread_count
from services.cv_import import detect_document_kind
from services.email_change import confirm_change, request_change, tell_former_address
from services.hunter import find_recruiter_email, hunter_configured
from services.live_results import analysis_status
from services.match_details import MatchDetailsUnavailable, ensure_match_details
from services.my_week import MAX_GOAL, read_week, save_week
from services.support import user_support_unread
from services.travel import journeys

router = APIRouter(tags=["candidate"])


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(min_length=2)
    home_city: str = ""
    postal_code: str = ""
    admin_regions: list[str] = Field(default_factory=list)
    selected_departments: list[dict[str, Any]] = Field(default_factory=list)
    selected_cities: list[str] = Field(default_factory=list)
    all_cities: bool = False
    country: str = "France"
    contract_type: str = "CDI"
    # Every contract accepted. None: ``contract_type`` alone.
    contract_types: list[str] | None = None
    geo_filter_mode: str = "departement"
    search_radius_km: int = 20
    experience_level: str = ""
    target_sectors: list[str] = Field(default_factory=list)
    target_job_title: str = ""
    job_max_age_days: int = 7
    selected_countries: list[str] | None = None
    geo_by_country: dict[str, dict[str, Any]] | None = None
    phone: str | None = None
    work_mode: str = "tous"
    salary_min: int = 0
    # Instead, in another currency than the euro.
    pay_min: int = 0
    pay_currency: str = Field(default="", max_length=3)
    daily_rate: int = 0
    # Detailed profile (``services.candidate_profile``). None: not changed.
    background: dict[str, Any] | None = None


class LanguageUpdateRequest(BaseModel):
    preferred_language: str = Field(min_length=2, max_length=8)


class CvStyleRequest(BaseModel):
    """Values read by ``cv_layout.chosen_template``."""

    cv_template: Literal["classic", "modern", "profession"]
    cv_color: Literal["black", "navy", "blue", "green", "burgundy"] = "navy"


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8)


class EmailChangeRequest(BaseModel):
    email: EmailStr
    # Empty for an account opened with Google.
    password: str = ""


class EmailChangeConfirm(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    # Sent to the current address, only when the account has no password.
    current_code: str = Field(default="", max_length=32)


class NotificationSettingsRequest(BaseModel):
    email_alerts_enabled: bool = False
    alert_min_score: int = 70
    alert_frequency: str = "after_search"
    auto_search_enabled: bool = False
    auto_search_weekday: str = "monday"
    auto_search_hour: int = 8
    auto_search_provider: str = ""
    auto_search_depth: str = "standard"
    auto_search_daily_limit: int = 10
    followup_emails_enabled: bool = False
    watch_enabled: bool = False
    watch_min_score: int = 75
    watch_interval_hours: int = 24
    company_offers_enabled: bool = False
    week_summary_enabled: bool = False


class WeekRequest(BaseModel):
    """None: not changed. A goal of 0 removes it."""

    goal: int | None = Field(default=None, ge=0, le=MAX_GOAL)
    summary: bool | None = None


class PushChoices(BaseModel):
    messages: bool = True
    interviews: bool = True
    offers: bool = True
    week: bool = False


class PushEndpoint(BaseModel):
    """The address the browser gave. In the body: whoever knows it could erase it."""

    endpoint: str = Field(max_length=2000)

    @field_validator("endpoint")
    @classmethod
    def of_a_known_service(cls, value: str) -> str:
        if not push.valid_endpoint(value):
            raise ValueError("unknown push service")
        return value


class PushDevice(PushEndpoint):
    p256dh: str = Field(pattern=r"^[A-Za-z0-9_-]{87}=?$")
    auth: str = Field(pattern=r"^[A-Za-z0-9_-]{22}(==)?$")
    choices: PushChoices


class ApplicationRecordRequest(BaseModel):
    result_id: int
    channel: str = "manual"
    status: str = "applied"
    # None: the notes already written stay.
    notes: str | None = None
    # Which CV the candidate sent on the site of the offer. None: not said.
    cv: Literal["original", "adapted"] | None = None


class TrackedOfferRequest(BaseModel):
    """An offer found elsewhere, or an application sent outside DowsonBost."""

    title: str = Field(min_length=1, max_length=200)
    company: str = Field(default="", max_length=160)
    location: str = Field(default="", max_length=160)
    # Shown as a link: nothing but a web page.
    url: str = Field(default="", max_length=2000, pattern=r"^(https?://\S+)?$")
    source: str = Field(default="", max_length=80)
    contract_type: str = Field(default="", max_length=40)
    published_at: str = Field(default="", max_length=40)
    # Read on the page of the offer by the browser extension.
    description: str = Field(default="", max_length=20000)
    status: Literal["saved", "applied", "interview", "offer", "rejected"] = "applied"
    applied_on: date | None = None
    notes: str = Field(default="", max_length=5000)

    @field_validator("title", "url", mode="before")
    @classmethod
    def _trim(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class ApplicationStatusRequest(BaseModel):
    status: str
    # None: the notes already written stay.
    notes: str | None = None


class GeneratedDocumentsRequest(BaseModel):
    cover_letter_text: str = ""
    adapted_cv_text: str = ""


class HunterLookupRequest(BaseModel):
    job: dict[str, Any]


class JobAccountRequest(BaseModel):
    provider: str
    account_email: str = Field(min_length=2)
    has_existing_account: bool = False
    profile_url: str = ""


class EnqueueAnalysisRequest(BaseModel):
    job_provider: str = "all"
    analysis_depth: str = "standard"
    cv_fingerprint: str = ""
    cv_text: str = ""
    extraction_method: str = "native"
    trigger_source: str = "ui"


def _need_search(user: dict[str, Any]) -> None:
    """The account is created without a search: an analysis needs one."""
    ready, message = profile_ready_for_matching(user)
    _http_error(ready, message)


def _http_error(ok: bool, message: str, *, code: int = status.HTTP_400_BAD_REQUEST) -> None:
    if not ok:
        raise HTTPException(status_code=code, detail=message)


@router.get("/me/workspace")
def read_workspace(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    """One round-trip for the interface shell: profile + dashboard counts."""
    user_id = int(user["id"])
    # One connection for the whole page instead of one per block.
    with connect():
        return {
            "profile": public_user(user),
            "analyses": [public_analysis_summary(row) for row in list_analyses(user_id)],
            "notifications": get_notification_settings(user_id),
            "control_center": control_center_counts(user_id),
            "application_count": count_user_applications(user_id),
            "support_unread": user_support_unread(user_id),
            "company_unread": unread_count(CANDIDATE, user_id),
            "job_accounts": [public_job_account(row) for row in list_connected_job_accounts(user_id)],
            "hunter_configured": hunter_configured(),
            "latest_job": public_analysis_job(get_latest_analysis_job(user_id)),
        }


@router.get("/me/today")
def read_today(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    """Home page: what is worth doing now."""
    user_id = int(user["id"])
    with connect():
        return {
            "offers": best_open_offers(user_id),
            "followups": applications_needing_followup(user_id),
            "school": school_shares.sent_to(user),
            "school_question": school_report.question_for(user_id),
            "school_outcome": school_outcomes.question_for(user_id),
            "new_job": new_job.for_home(user_id),
        }


@router.get("/me/week")
def read_my_week(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    with connect():
        return read_week(user)


@router.put("/me/week")
def put_my_week(body: WeekRequest, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    save_week(int(user["id"]), goal=body.goal, summary=body.summary)
    return read_week(user)


@router.patch("/users/me")
def patch_current_user(
    body: ProfileUpdateRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    ok, message, updated = update_user_profile(
        int(user["id"]),
        body.full_name,
        body.home_city,
        body.postal_code,
        body.admin_regions,
        body.selected_departments,
        body.selected_cities,
        body.all_cities,
        body.country,
        body.contract_type,
        body.geo_filter_mode,
        body.search_radius_km,
        body.experience_level,
        body.target_sectors,
        body.target_job_title,
        body.job_max_age_days,
        selected_countries=body.selected_countries,
        geo_by_country=body.geo_by_country,
        phone=body.phone,
        work_mode=body.work_mode,
        salary_min=body.salary_min,
        pay_min=body.pay_min,
        pay_currency=body.pay_currency,
        daily_rate=body.daily_rate,
        background=body.background,
        contract_types=body.contract_types,
    )
    _http_error(ok, message)
    return {"message": message, "user": public_user(updated or user)}


@router.patch("/users/me/language")
def patch_language(
    body: LanguageUpdateRequest,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    ok, message, updated = update_user_preferred_language(
        int(user["id"]), body.preferred_language
    )
    _http_error(ok, message)
    return {"message": message, "user": public_user(updated or user)}


@router.patch("/users/me/cv-style")
def patch_cv_style(
    body: CvStyleRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    """Look of the next CVs and letters, downloaded or sent."""
    updated = update_user_cv_style(int(user["id"]), body.cv_template, body.cv_color)
    return {"user": public_user(updated or user)}


@router.get("/users/me/cv-style/preview")
@waits
def preview_cv_style(user: dict[str, Any] = Depends(current_candidate)) -> Response:
    """Picture of an example CV with the saved look and the name of the candidate."""
    french = str(user.get("preferred_language") or "fr") == "fr"
    profile = {**public_user(user), "preferred_language": "fr" if french else "en"}
    title = str(user.get("target_job_title") or "")
    try:
        _, pdf, _ = application_document(
            "cv", t("cv.example", locale=profile["preferred_language"]), job={"title": title}, user_profile=profile
        )
    except LatexError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=t("api.documents_failed", reason=exc)
        ) from exc
    return Response(pdf_picture(pdf), media_type="image/png", headers={"Cache-Control": "no-store"})


_PHOTO_ERRORS = {"empty", "too_large", "invalid"}


@router.get("/users/me/photo")
def get_photo(user: dict[str, Any] = Depends(current_candidate)) -> Response:
    from persistence import get_user_profile_photo

    record = get_user_profile_photo(int(user["id"]))
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.photo.missing"))
    return Response(
        content=bytes(record["image_data"]),
        media_type=record.get("mime_type") or "image/jpeg",
        headers={"Cache-Control": "private, no-cache"},
    )


@router.put("/users/me/photo")
def put_photo(
    photo: UploadFile = File(...),
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, str]:
    from constants import PROFILE_PHOTO_MAX_UPLOAD_BYTES
    from services.profile_photo import save_profile_photo

    raw = photo.file.read(PROFILE_PHOTO_MAX_UPLOAD_BYTES + 1)
    ok, reason = save_profile_photo(int(user["id"]), raw, photo.content_type or "")
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=t(f"api.photo.{reason if reason in _PHOTO_ERRORS else 'refused'}"),
        )
    return {"message": t("api.photo.saved")}


@router.delete("/users/me/photo")
def delete_photo(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, str]:
    from services.profile_photo import remove_profile_photo

    remove_profile_photo(int(user["id"]))
    return {"message": t("api.photo.removed")}


@router.post("/users/me/password")
def post_password(
    request: Request,
    body: PasswordChangeRequest,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, str]:
    """The other open sessions are closed; ``access_token`` replaces the one of this session."""
    attempt = LoginAttempt(request, str(user["email"]), "password-change")
    ok, message = change_password(
        int(user["id"]), body.current_password, body.new_password
    )
    _http_error(ok, message)
    attempt.accepted()
    renewed = get_user_by_id(int(user["id"])) or user
    # Two-factor sessions only get here after a code.
    return {"message": message, "access_token": create_access_token(renewed, two_factor=user["two_factor"])}


@router.post("/users/me/email", dependencies=[Depends(check_public_form_limit)])
def post_email(
    body: EmailChangeRequest, request: Request, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, str]:
    """The address only changes once the code sent to it is given to ``/users/me/email/confirm``."""
    attempt = LoginAttempt(request, str(user["email"]), "email-change")
    ok, message = request_change(user, str(body.email), body.password)
    _http_error(ok, message)
    attempt.accepted()
    return {"message": message}


@router.post("/users/me/email/confirm")
def post_email_confirm(
    body: EmailChangeConfirm, background: BackgroundTasks, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    ok, message = confirm_change(int(user["id"]), body.code, body.current_code)
    _http_error(ok, message)
    background.add_task(tell_former_address, user)
    return {"message": message, "user": public_user(get_user_by_id(int(user["id"])))}


@router.get("/me/notifications")
def read_notifications(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return get_notification_settings(int(user["id"]))


@router.put("/me/notifications")
def put_notifications(
    body: NotificationSettingsRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    settings = body.model_dump()
    save_notification_settings(int(user["id"]), settings)
    return get_notification_settings(int(user["id"]))


@router.get("/me/push")
def read_push_key(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"key": push.public_key()}


@router.put("/me/push")
def put_push_device(body: PushDevice, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"choices": push.save_device(user, body.endpoint, body.p256dh, body.auth, body.choices.model_dump())}


@router.post("/me/push/check")
def check_push_device(body: PushEndpoint, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """After each sign-in, companies included: a shared browser may announce someone else's messages."""
    return {"choices": push.check_device(user, body.endpoint)}


@router.post("/me/push/remove")
def remove_push_device(body: PushEndpoint, user: dict[str, Any] = Depends(current_user)) -> dict[str, bool]:
    push.remove_device(int(user["id"]), body.endpoint)
    return {"ok": True}


@router.post("/me/push/test")
def test_push_device(body: PushEndpoint, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    return {"sent": push.send_test(user, body.endpoint)}


@router.get("/analyses/{analysis_id}")
def read_analysis(
    analysis_id: int,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    stored = get_analysis(int(user["id"]), int(analysis_id))
    if not stored:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.analysis_not_found"))
    return analysis_to_session_dict(stored)


@router.get("/analyses/{analysis_id}/dashboard")
def read_analysis_dashboard(
    analysis_id: int,
    limit: int = 200,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    status = analysis_status(int(user["id"]), int(analysis_id))
    rows = list_dashboard_results(
        int(user["id"]),
        analysis_id=int(analysis_id),
        limit=max(1, min(int(limit), 400)),
    )
    travel_to = journeys(int(user["id"]))
    for row in rows:
        row["travel"] = travel_to(row["job"]) if "location" in row["job"] else None
    # Read before the offers: with « completed », they are the final ones.
    return {"results": rows, "status": status}


@router.get("/analyses/{analysis_id}/apply-context")
def read_apply_context(
    analysis_id: int,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    ctx = get_analysis_apply_context(int(user["id"]), int(analysis_id))
    if not ctx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.analysis_not_found"))
    return ctx


@router.get("/results/{result_id}")
def read_result(
    result_id: int,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    row = get_analysis_result(int(user["id"]), int(result_id))
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.offer_not_found"))
    return row


@router.post("/results/{result_id}/analysis")
@waits
def write_result_analysis(
    result_id: int,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    """Full ATS report of one offer; the AI writes it the first time only."""
    row = get_analysis_result(int(user["id"]), int(result_id))
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.offer_not_found"))
    try:
        return ensure_match_details(int(user["id"]), row)
    except MatchDetailsUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=t("api.report_failed", reason=exc),
        ) from exc


@router.get("/results")
def read_results(
    ids: str = "",
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    parsed: list[int] = []
    for part in (ids or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            parsed.append(int(part))
        except ValueError:
            continue
    loaded = get_analysis_results_by_ids(int(user["id"]), parsed)
    return {"results": {str(key): value for key, value in loaded.items()}}


@router.post("/results/{result_id}/documents")
def post_result_documents(
    result_id: int,
    body: GeneratedDocumentsRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, str]:
    save_generated_documents(
        int(user["id"]),
        int(result_id),
        cover_letter_text=body.cover_letter_text,
        adapted_cv_text=body.adapted_cv_text,
    )
    return {"message": "ok"}


@router.get("/applications")
def read_applications(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"applications": list_user_applications(int(user["id"]))}


@router.get("/applications/control-center")
def read_control_center(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return control_center_counts(int(user["id"]))


@router.get("/applications/followups")
def read_followups(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"applications": applications_needing_followup(int(user["id"]))}


@router.get("/applications/csv")
def read_applications_csv(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, str]:
    return {"csv": applications_csv(int(user["id"]))}


class DuplicateCheckRequest(BaseModel):
    company: str = ""
    job: dict[str, Any] = Field(default_factory=dict)
    exclude_result_id: int | None = None


@router.post("/applications/duplicates")
def read_duplicates(
    body: DuplicateCheckRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    user_id = int(user["id"])
    return {
        "company": already_applied_to_company(
            user_id, body.company, exclude_result_id=body.exclude_result_id
        ),
        "offer": already_applied_to_offer(
            user_id, body.job, exclude_result_id=body.exclude_result_id
        ),
    }


@router.post("/applications")
def post_application(
    body: ApplicationRecordRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    saved = record_application(
        int(user["id"]),
        int(body.result_id),
        body.channel,
        status=body.status,
        notes=body.notes,
        cv=body.cv,
    )
    if not saved:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=t("api.save_failed"))
    return {"ok": True}


@router.post("/applications/tracked")
def post_tracked_offer(
    body: TrackedOfferRequest, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    return tracked_offers.track(
        int(user["id"]), body.model_dump(), body.status, applied_on=body.applied_on, notes=body.notes.strip()
    )


@router.delete("/applications/tracked/{result_id}")
def delete_tracked_offer(result_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    tracked_offers.untrack(int(user["id"]), result_id)
    return {"ok": True}


@router.patch("/applications/{result_id}")
def patch_application(
    result_id: int,
    body: ApplicationStatusRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    saved = update_application_status(
        int(user["id"]),
        int(result_id),
        body.status,
        notes=body.notes,
    )
    if not saved:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=t("api.update_failed"))
    return {"ok": True}


@router.get("/job-accounts")
def read_job_accounts(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"accounts": [public_job_account(row) for row in list_connected_job_accounts(int(user["id"]))]}


@router.post("/job-accounts")
def post_job_account(
    body: JobAccountRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    ok, message = connect_job_account(
        int(user["id"]),
        body.provider,
        str(body.account_email),
        has_existing_account=body.has_existing_account,
        profile_url=body.profile_url,
    )
    _http_error(ok, message)
    return {"message": message}


@router.delete("/job-accounts/{provider}")
def delete_job_account(
    provider: str,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, str]:
    ok, message = disconnect_job_account(int(user["id"]), provider)
    _http_error(ok, message)
    return {"message": message}


@router.get("/me/cv")
def read_active_cv(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    doc = get_active_cv_document(int(user["id"]))
    return {"document": doc}


@router.post("/hunter/email")
@waits
def post_hunter_email(
    body: HunterLookupRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    del user
    email = find_recruiter_email(body.job or {})
    return {"email": email or "", "configured": hunter_configured()}


@router.get("/analysis-jobs/latest")
def read_latest_job(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"job": public_analysis_job(get_latest_analysis_job(int(user["id"])))}


@router.get("/analysis-jobs/{job_id}")
def read_analysis_job(
    job_id: int,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    job = get_analysis_job(int(job_id), int(user["id"]))
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.analysis_not_found"))
    return {"job": public_analysis_job(job)}


@router.post("/analysis-jobs")
def post_analysis_job(
    body: EnqueueAnalysisRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    _need_search(user)
    job_id, err = enqueue_analysis_job(
        int(user["id"]),
        {**public_user(user), "interface_language": get_locale()},
        job_provider=body.job_provider,
        analysis_depth=body.analysis_depth,
        cv_fingerprint=body.cv_fingerprint,
        cv_text=body.cv_text,
        extraction_method=body.extraction_method,
        trigger_source=body.trigger_source,
    )
    if err and err != "already":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err)
    return {"job_id": job_id, "error": err}


@router.post("/analysis-jobs/upload")
def post_analysis_job_upload(
    job_provider: str = Form("all"),
    analysis_depth: str = Form("standard"),
    cv_fingerprint: str = Form(""),
    extraction_method: str = Form("native"),
    trigger_source: str = Form("ui"),
    pdf: UploadFile | None = File(None),
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    # Plain ``def`` route: the database write must not block the other requests.
    pdf_bytes = pdf.file.read(ANALYSIS_JOB_MAX_PDF_BYTES + 1) if pdf is not None else None
    if pdf_bytes and detect_document_kind(pdf_bytes) == "unknown":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="unsupported_cv")
    _need_search(user)
    job_id, err = enqueue_analysis_job(
        int(user["id"]),
        {**public_user(user), "interface_language": get_locale()},
        job_provider=job_provider,
        analysis_depth=analysis_depth,
        cv_fingerprint=cv_fingerprint,
        pdf_bytes=pdf_bytes,
        extraction_method=extraction_method,
        trigger_source=trigger_source,
    )
    if err and err != "already":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err)
    return {"job_id": job_id, "error": err}
