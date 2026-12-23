"""Application documents and automatic e-mail applications for the web interface.

Same behaviour as the former job cards: generate a cover letter and an
adapted CV with the LLM, then send the application to the recruiter mailbox
found on the listing or through Hunter, and record it.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from api.deps import current_candidate
from api.serializers import public_user
from freelance_platforms import is_freelance_mode
from cv_layout import application_document
from document_generation import generate_followup_message, generate_freelance_proposal
from email_service import email_configured, send_application_email
from i18n import t
from observability import get_logger
from persistence import (
    applications_needing_followup,
    get_active_cv_document,
    get_analysis_apply_context,
    get_analysis_result,
    record_application,
    record_followup,
    save_generated_documents,
    save_interview_prep,
    save_result_recruiter_email,
)
from services.application import (
    auto_apply_readiness,
    ensure_application_documents,
    extract_apply_email,
    stored_recruiter_email,
    submit_application_automatically,
)
from services.interview_prep import write_interview_prep
from services.llm import call_llm
from services.llm_usage import bind_usage_user_id
from services.match_details import MatchDetailsUnavailable, ensure_match_details

router = APIRouter(tags=["applying"])
logger = get_logger(__name__)


class DocumentsRequest(BaseModel):
    cover_letter_text: str | None = None
    adapted_cv_text: str | None = None
    regenerate: bool = False


def _with_details(user_id: int, result: dict[str, Any]) -> dict[str, Any]:
    """Letter and CV follow the full ATS report; write it now if nobody opened the offer."""
    try:
        return ensure_match_details(user_id, result)
    except MatchDetailsUnavailable:
        return result  # the documents can still be written from the scores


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
    profile = {**dict(ctx.get("user_profile") or {}), **public_user(user)}
    return result, cv_text, profile


@router.get("/apply/readiness")
def read_apply_readiness(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    """Which server keys automatic applications need (Hunter, e-mail, LLM)."""
    del user
    return auto_apply_readiness()


@router.post("/results/{result_id}/documents/generate")
def generate_documents(
    result_id: int,
    body: DocumentsRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, str]:
    """Cover letter (or freelance proposal) and adapted CV for one offer, saved on the offer."""
    result, cv_text, profile = _load(user, result_id)
    letter = None if body.regenerate else (body.cover_letter_text or result.get("cover_letter_text"))
    adapted = None if body.regenerate else (body.adapted_cv_text or result.get("adapted_cv_text"))
    if not letter or not adapted:
        result = _with_details(int(user["id"]), result)
    job = dict(result.get("job") or {})
    match = dict(result.get("match") or {})
    try:
        if is_freelance_mode(profile) or str(job.get("listing_kind") or "") == "mission":
            letter = letter or generate_freelance_proposal(cv_text, job, profile)
        letter, adapted = ensure_application_documents(
            cv_text,
            job,
            match,
            profile,
            llm_call=call_llm,
            cover_letter_text=letter,
            adapted_cv_text=adapted,
        )
    except Exception as exc:  # noqa: BLE001 — LLM quota, missing keys, network
        logger.warning("Document generation failed for result %s: %s", result_id, exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=t("api.documents_failed", reason=exc)) from exc
    save_generated_documents(int(user["id"]), int(result_id), cover_letter_text=letter, adapted_cv_text=adapted)
    return {"cover_letter_text": letter, "adapted_cv_text": adapted}


class InterviewRequest(BaseModel):
    regenerate: bool = False


@router.post("/results/{result_id}/interview")
def prepare_interview(
    result_id: int,
    body: InterviewRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    """Likely interview questions with answers from the CV; the AI writes them once."""
    result, cv_text, profile = _load(user, result_id)
    if result.get("interview_prep") and not body.regenerate:
        return result["interview_prep"]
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
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=t("api.interview_failed", reason=exc)) from exc
    save_interview_prep(int(user["id"]), int(result_id), prep)
    return prep


class DocumentPdfRequest(BaseModel):
    kind: Literal["letter", "cv"]
    # The text on screen, saved or not.
    text: str = Field(min_length=1, max_length=30_000)


@router.post("/results/{result_id}/documents/pdf")
def download_document(
    result_id: int,
    body: DocumentPdfRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> Response:
    """Same PDF as the one attached to the automatic application."""
    result, cv_text, profile = _load(user, result_id)
    filename, content, mime = application_document(
        body.kind,
        body.text,
        job=dict(result.get("job") or {}),
        match=dict(result.get("match") or {}),
        user_profile=profile,
        original_cv=cv_text,
    )
    return Response(
        content, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.post("/results/{result_id}/apply")
def apply_automatically(
    result_id: int,
    body: DocumentsRequest,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    """Send the application by e-mail to the recruiter, then record it."""
    user_id = int(user["id"])
    result, cv_text, profile = _load(user, result_id)
    letter = body.cover_letter_text or result.get("cover_letter_text")
    adapted = body.adapted_cv_text or result.get("adapted_cv_text")
    if not letter or not adapted:
        result = _with_details(user_id, result)
    job = dict(result.get("job") or {})
    match = dict(result.get("match") or {})
    try:
        if not letter and (is_freelance_mode(profile) or str(job.get("listing_kind") or "") == "mission"):
            letter = generate_freelance_proposal(cv_text, job, profile)
        outcome = dict(
            submit_application_automatically(
                cv_text,
                job,
                match,
                profile,
                llm_call=call_llm,
                cover_letter_text=letter,
                adapted_cv_text=adapted,
                locale=str(user.get("preferred_language") or "fr"),
            )
        )
    except Exception as exc:  # noqa: BLE001 — keep the error readable in the interface
        logger.warning("Automatic application failed for result %s: %s", result_id, exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=t("api.send_failed", reason=exc)) from exc

    found_email = stored_recruiter_email({"recruiter_email": outcome.get("apply_email") or ""}) or ""
    if found_email:
        save_result_recruiter_email(
            user_id, int(result_id), found_email, str(job.get("recruiter_email_source") or "hunter")
        )
    if outcome.get("success"):
        method = str(outcome.get("method") or "email")
        save_generated_documents(
            user_id,
            int(result_id),
            cover_letter_text=str(outcome.get("cover_letter") or ""),
            adapted_cv_text=str(outcome.get("adapted_cv") or ""),
        )
        record_application(
            user_id,
            int(result_id),
            "auto_prepared" if method == "prepared" else "auto_email",
            status="saved" if method == "prepared" else "applied",
            notes=str(outcome.get("message") or ""),
        )
    return {
        "success": bool(outcome.get("success")),
        "method": outcome.get("method") or "",
        "message": outcome.get("message") or "",
        "apply_email": outcome.get("apply_email") or "",
        "job_url": outcome.get("job_url") or "",
        "email_subject": outcome.get("email_subject") or "",
        "user_notified": bool(outcome.get("user_notified")),
    }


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
