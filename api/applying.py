"""Application documents and automatic e-mail applications for the web interface.

Same behaviour as the former job cards: generate a cover letter and an
adapted CV with the LLM, then send the application to the recruiter mailbox
found on the listing or through Hunter, and record it.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from api.deps import current_candidate
from api.serializers import public_user
from api.slow_routes import waits
from freelance_platforms import is_freelance_mode
from cv_layout import application_document, pdf_picture
from document_generation import (
    generate_followup_message,
    generate_freelance_proposal,
    honest_match,
    skills_to_confirm,
)
from email_service import email_configured, send_application_email
from i18n import t
from latex_engine import LatexError
from observability import get_logger
from persistence import (
    already_applied_to_company,
    already_applied_to_offer,
    applications_needing_followup,
    cancel_daily_sending,
    claim_application_sending,
    count_daily_sendings,
    get_active_cv_document,
    get_analysis_apply_context,
    get_analysis_result,
    record_application,
    record_followup,
    release_application_sending,
    reserve_daily_sending,
    save_confirmed_skills,
    save_generated_documents,
    save_interview_prep,
    save_result_recruiter_email,
    set_result_offline,
)
from services.tracked_offers import with_text
from services.application import (
    auto_apply_readiness,
    ensure_application_documents,
    extract_apply_email,
    find_apply_email,
    stored_recruiter_email,
    submit_application_automatically,
)
from services.refused_applications import is_refused_address, watch_application
from services.interview_prep import InterviewPrepUnavailable, write_interview_prep
from services.llm import call_llm
from services.llm_errors import public_llm_error
from services.llm_usage import bind_usage_user_id
from services.minors import require_ai
from services.offer_status import CLOSED, UNKNOWN, check_offer
from services.match_details import MatchDetailsUnavailable, ensure_match_details

router = APIRouter(tags=["applying"])
logger = get_logger(__name__)


# Statuses that say the recruiter already has this application.
_SENT_STATUSES = ("applied", "interview", "offer", "rejected")


# Every application is two e-mails from the address of the platform, whose provider has a quota.
DAILY_APPLICATIONS_LIMIT = 20


def _daily_limit() -> int:
    """``DAILY_APPLICATIONS_LIMIT`` of the server; 0 stops the automatic applications."""
    try:
        return max(0, int(os.getenv("DAILY_APPLICATIONS_LIMIT", "") or DAILY_APPLICATIONS_LIMIT))
    except ValueError:
        return DAILY_APPLICATIONS_LIMIT


def _limit_reached() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=t("api.daily_applications_limit", limit=_daily_limit()),
    )


class DocumentsRequest(BaseModel):
    # Skills missing from the CV that the candidate says are real. None: not asked.
    confirmed_skills: list[str] | None = Field(default=None, max_length=100)
    regenerate: bool = False


class ApplyRequest(BaseModel):
    """What the candidate has on screen when confirming: nothing else is sent."""

    cover_letter_text: str = Field(default="", max_length=30_000)
    adapted_cv_text: str = Field(default="", max_length=30_000)
    to_email: str = Field(default="", max_length=320)


def _with_details(user_id: int, result: dict[str, Any]) -> dict[str, Any]:
    """Full ATS report; without it nobody knows which skills are missing from the CV."""
    try:
        return ensure_match_details(user_id, result)
    except MatchDetailsUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=t("api.documents_failed", reason=exc)
        ) from exc


def _refuse_second_sending(user_id: int, result: dict[str, Any]) -> None:
    job = dict(result.get("job") or {})
    if (
        result.get("application_method") == "auto_email"
        or result.get("application_status") in _SENT_STATUSES
        or already_applied_to_offer(user_id, job, exclude_result_id=int(result["result_id"]))
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=t("api.already_applied"))


def _load(user: dict[str, Any], result_id: int) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Stored offer, CV text used for its analysis, and the candidate profile."""
    user_id = int(user["id"])
    bind_usage_user_id(user_id)  # tokens are counted for this candidate
    result = get_analysis_result(user_id, int(result_id))
    if not result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.offer_not_found"))
    ctx = get_analysis_apply_context(user_id, int(result["analysis_id"])) or {}
    cv_text = str(ctx.get("cv_text") or "").strip()
    if not cv_text:
        active = get_active_cv_document(user_id) or {}
        cv_text = str(active.get("extracted_text") or "").strip()
    if not cv_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=t("api.cv_not_found"),
        )
    result = with_text(user_id, result)
    profile = {**dict(ctx.get("user_profile") or {}), **public_user(user)}
    return result, cv_text, profile


@router.get("/apply/readiness")
def read_apply_readiness(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    """Which server keys automatic applications need (Hunter, e-mail, LLM)."""
    del user
    return auto_apply_readiness()


@router.post("/results/{result_id}/availability")
@waits
def check_availability(result_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, str]:
    """Whether the offer is still on its site: ``open``, ``closed`` or ``unknown``. Never blocks."""
    user_id = int(user["id"])
    result = get_analysis_result(user_id, int(result_id))
    if not result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.offer_not_found"))
    answer = check_offer(dict(result.get("job") or {}))
    if answer != UNKNOWN:
        set_result_offline(user_id, int(result_id), answer == CLOSED)
    return {"status": answer}


@router.post("/results/{result_id}/skills")
@waits
def read_skills_to_confirm(
    result_id: int, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, list[str]]:
    """Skills of the offer that the CV does not show, and those already confirmed."""
    result, cv_text, profile = _load(user, result_id)
    result = _with_details(int(user["id"]), result)
    unknown = skills_to_confirm(cv_text, dict(result.get("match") or {}), profile)
    confirmed = result.get("confirmed_skills") or []
    return {"to_confirm": unknown, "confirmed": [skill for skill in unknown if skill in confirmed]}


@router.post("/results/{result_id}/documents/generate")
@waits
def generate_documents(
    result_id: int,
    body: DocumentsRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, str]:
    """Cover letter (or freelance proposal) and adapted CV for one offer, saved on the offer.

    They only contain the skills of the CV used for the analysis, of the profile, and
    those the candidate confirmed.
    """
    user_id = int(user["id"])
    result, cv_text, profile = _load(user, result_id)
    result = _with_details(user_id, result)
    job = dict(result.get("job") or {})
    match = dict(result.get("match") or {})
    unknown = skills_to_confirm(cv_text, match, profile)
    known_answer = result.get("confirmed_skills")
    answer = known_answer if body.confirmed_skills is None else body.confirmed_skills
    if answer is None and unknown:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=t("api.skills_not_confirmed"))
    confirmed = [skill for skill in unknown if skill in (answer or [])]
    keep = not body.regenerate and known_answer == confirmed
    letter = result.get("cover_letter_text") if keep else None
    adapted = result.get("adapted_cv_text") if keep else None
    if not letter or not adapted:
        require_ai(user_id)
    try:
        if is_freelance_mode(profile) or str(job.get("listing_kind") or "") == "mission":
            letter = letter or generate_freelance_proposal(cv_text, job, profile, confirmed)
        letter, adapted = ensure_application_documents(
            cv_text,
            job,
            match,
            profile,
            llm_call=call_llm,
            cover_letter_text=letter,
            adapted_cv_text=adapted,
            confirmed_skills=confirmed,
        )
    except Exception as exc:  # noqa: BLE001 — LLM quota, missing keys, network
        logger.warning("Document generation failed for result %s: %s", result_id, exc)
        reason = public_llm_error(exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=t("api.documents_failed", reason=reason)) from exc
    save_generated_documents(user_id, int(result_id), cover_letter_text=letter, adapted_cv_text=adapted)
    save_confirmed_skills(user_id, int(result_id), confirmed)
    return {"cover_letter_text": letter, "adapted_cv_text": adapted}


class InterviewRequest(BaseModel):
    regenerate: bool = False


@router.post("/results/{result_id}/interview")
@waits
def prepare_interview(
    result_id: int,
    body: InterviewRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    """Likely interview questions with answers from the CV; the AI writes them once."""
    result, cv_text, profile = _load(user, result_id)
    if result.get("interview_prep") and not body.regenerate:
        return result["interview_prep"]
    require_ai(int(user["id"]))
    try:
        prep = write_interview_prep(
            cv_text,
            dict(result.get("job") or {}),
            dict(result.get("match") or {}),
            profile,
            llm_call=call_llm,
            previous=result.get("interview_prep"),
        )
    except Exception as exc:  # noqa: BLE001 — LLM quota, missing keys, network
        logger.warning("Interview preparation failed for result %s: %s", result_id, exc)
        reason = str(exc) if isinstance(exc, InterviewPrepUnavailable) else public_llm_error(exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=t("api.interview_failed", reason=reason)) from exc
    save_interview_prep(int(user["id"]), int(result_id), prep)
    return prep


def _printed_match(result: dict[str, Any], cv_text: str, profile: dict[str, Any]) -> dict[str, Any]:
    """The PDFs print the advised title: not when it holds a skill the candidate does not have."""
    return honest_match(
        cv_text,
        dict(result.get("job") or {}),
        dict(result.get("match") or {}),
        profile,
        result.get("confirmed_skills") or [],
    )


class DocumentPdfRequest(BaseModel):
    kind: Literal["letter", "cv"]
    # The text on screen, saved or not.
    text: str = Field(min_length=1, max_length=30_000)
    # A picture of the page, to look at before downloading.
    picture: bool = False


@router.post("/results/{result_id}/documents/pdf")
@waits
def download_document(
    result_id: int,
    body: DocumentPdfRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> Response:
    """Same PDF as the one attached to the automatic application."""
    result, cv_text, profile = _load(user, result_id)
    try:
        filename, content, mime = application_document(
            body.kind,
            body.text,
            job=dict(result.get("job") or {}),
            match=_printed_match(result, cv_text, profile),
            user_profile=profile,
            original_cv=cv_text,
        )
    except LatexError as exc:
        logger.warning("Document of result %s not printed: %s", result_id, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=t("api.documents_failed", reason=public_llm_error(exc, "api.technical_problem")),
        ) from exc
    if body.picture:
        return Response(pdf_picture(content), media_type="image/png")
    return Response(
        content, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.post("/results/{result_id}/recipient")
@waits
def read_recipient(result_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    """Who would get the application, to show before anything is sent."""
    user_id = int(user["id"])
    result, _, _ = _load(user, result_id)
    _refuse_second_sending(user_id, result)
    if count_daily_sendings(user_id) >= _daily_limit():
        raise _limit_reached()
    job = dict(result.get("job") or {})
    email, source = find_apply_email(
        job, skip_job_boards=True, page_timeout=5, hunter_max_queries=3, hunter_timeout=8
    )
    email = stored_recruiter_email({"recruiter_email": email or ""}) or ""
    if email and is_refused_address(email):
        email, source = "", "refused"
    save_result_recruiter_email(user_id, int(result_id), email, source)
    same_company = already_applied_to_company(
        user_id, str(job.get("company") or ""), exclude_result_id=int(result_id)
    )
    return {
        "email": email,
        "source": source if email else "",
        "same_company": str((same_company or {}).get("job", {}).get("title") or ""),
    }


@router.post("/results/{result_id}/apply")
@waits
def apply_automatically(
    result_id: int,
    body: ApplyRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    """Send the documents the candidate reread to the address they saw, then record it."""
    user_id = int(user["id"])
    result, cv_text, profile = _load(user, result_id)
    _refuse_second_sending(user_id, result)
    letter, adapted = body.cover_letter_text.strip(), body.adapted_cv_text.strip()
    if not letter or not adapted:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=t("api.documents_missing"))
    if result.get("confirmed_skills") is None:
        # Written before the candidate was asked: they may hold skills nobody confirmed.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=t("api.skills_not_confirmed"))
    job = dict(result.get("job") or {})
    recipient = stored_recruiter_email(job) or ""
    if body.to_email.strip().lower() != recipient:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=t("api.recipient_changed"))
    if not claim_application_sending(user_id, int(result_id)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=t("api.already_applied"))
    sending_id = None
    sent = False
    try:
        sending_id = reserve_daily_sending(user_id, _daily_limit())
        if not sending_id:
            raise _limit_reached()
        outcome = dict(
            submit_application_automatically(
                cv_text,
                job,
                _printed_match(result, cv_text, profile),
                profile,
                llm_call=call_llm,
                cover_letter_text=letter,
                adapted_cv_text=adapted,
                recipient=recipient,
                locale=str(user.get("preferred_language") or "fr"),
            )
        )
        sent = bool(outcome.get("success"))
        if sent:
            _record_sending(user_id, result, outcome, letter, adapted)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — keep the error readable in the interface
        logger.warning("Automatic application failed for result %s: %s", result_id, exc)
        reason = public_llm_error(exc, "api.technical_problem")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=t("api.send_failed", reason=reason)) from exc
    finally:
        if sending_id and not sent:
            cancel_daily_sending(sending_id)
        release_application_sending(user_id, int(result_id))
    return {
        "success": bool(outcome.get("success")),
        "method": outcome.get("method") or "",
        "message": outcome.get("message") or "",
        "apply_email": outcome.get("apply_email") or "",
        "job_url": outcome.get("job_url") or "",
        "email_subject": outcome.get("email_subject") or "",
        "user_notified": bool(outcome.get("user_notified")),
    }


def _record_sending(
    user_id: int, result: dict[str, Any], outcome: dict[str, Any], letter: str, adapted: str
) -> None:
    result_id = int(result["result_id"])
    # Recorded first: whatever fails afterwards, this offer is known as sent.
    if outcome.get("method") == "prepared":
        record_application(user_id, result_id, "auto_prepared", status="saved")
    else:
        line = t(
            "api.application_note",
            date=f"{datetime.now(timezone.utc):%d/%m/%Y}",
            email=str(outcome.get("apply_email") or ""),
        )
        notes = f"{result.get('notes') or ''}\n{line}".strip()
        record_application(user_id, result_id, "auto_email", status="applied", notes=notes)
        watch_application(
            user_id, result_id, str(outcome.get("apply_email") or ""), str(outcome.get("message_id") or "")
        )
    save_generated_documents(user_id, result_id, cover_letter_text=letter, adapted_cv_text=adapted)


class FollowupRequest(BaseModel):
    message: str = Field(default="", max_length=5000)
    # False: the candidate wrote to the recruiter on their own, only record it.
    send: bool = True


def _followup_job(user_id: int, result_id: int) -> tuple[dict[str, Any], str]:
    """Offer to follow up and its notes. Refused before a week, so nobody is written to twice."""
    due = {int(entry["result_id"]) for entry in applications_needing_followup(user_id)}
    result = get_analysis_result(user_id, int(result_id))
    if not result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=t("api.offer_not_found"))
    if int(result_id) not in due:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=t("api.followup_not_due"),
        )
    return dict(result.get("job") or {}), str(result.get("notes") or "")


def _followup_recipient(job: dict[str, Any]) -> str:
    """Address already known for this offer; the request can never choose another one."""
    return stored_recruiter_email(job) or extract_apply_email(job) or ""


@router.get("/results/{result_id}/followup")
def read_followup(result_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    """Follow-up message to reread. Nothing is sent."""
    job, _ = _followup_job(int(user["id"]), result_id)
    locale = str(user.get("preferred_language") or "fr")
    return {
        "to_email": _followup_recipient(job) if email_configured() else "",
        "message": generate_followup_message(job, user, locale=locale),
    }


@router.post("/results/{result_id}/followup")
@waits
def post_followup(
    result_id: int,
    body: FollowupRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    """Send the reread message to the recruiter, or record one sent by the candidate."""
    user_id = int(user["id"])
    job, notes = _followup_job(user_id, result_id)
    if body.send:
        recipient = _followup_recipient(job)
        if not recipient or not body.message.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=t("api.followup_incomplete"),
            )
        locale = str(user.get("preferred_language") or "fr")
        name = str(user.get("full_name") or "").strip()
        sender = str(user.get("email") or "").strip()
        ok, detail = send_application_email(
            to_email=recipient,
            subject=t(
                "job.followup_subject", locale=locale, title=str(job.get("title") or "").strip(), name=name
            ),
            body_text=body.message.strip(),
            from_email=sender,
            from_name=name,
            reply_to=sender or None,
            locale=locale,
        )
        if not ok:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=t("api.send_failed", reason=detail))
    line = t("api.followup_note", date=f"{datetime.now(timezone.utc):%d/%m/%Y}")
    record_followup(user_id, int(result_id), f"{notes}\n{line}".strip())
    return {"ok": True}
