"""REST routes of the interview simulation."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.applying import _load
from api.deps import current_candidate
from api.serializers import public_user
from api.slow_routes import waits
from api.throttle import check_practice_limit
from i18n import t
from observability import get_logger
from persistence import get_active_cv_document, save_interview_prep
from services import interview_practice
from services.ats_match import build_candidate
from services.companies import CompanyError
from services.company_offers import open_offers
from services.interview_prep import InterviewPrepUnavailable, write_interview_prep
from services.llm import call_llm
from services.llm_errors import public_llm_error
from services.llm_usage import bind_usage_user_id
from services.minors import require_ai

router = APIRouter(tags=["practice"])
logger = get_logger(__name__)


class PracticeStart(BaseModel):
    """One of them: an offer of « Candidatures », an offer of DowsonBost, a job, or a simulation to do again."""

    result_id: int | None = None
    offer_id: int | None = None
    title: str = Field(default="", max_length=160)
    again: int | None = None


class PracticeAnswers(BaseModel):
    answers: list[str] = Field(max_length=interview_practice.QUESTIONS)


def _failed(key: str, exc: Exception) -> HTTPException:
    reason = str(exc) if isinstance(exc, InterviewPrepUnavailable) else public_llm_error(exc)
    return HTTPException(status.HTTP_502_BAD_GATEWAY, detail=t(key, reason=reason))


def _context(user: dict[str, Any], source: str) -> tuple[dict[str, Any], str, dict[str, Any], dict[str, Any] | None]:
    """Offer, CV, profile and preparation already written. The text of an offer that closed is empty."""
    kind, _, number = source.partition(":")
    if kind == "result":
        result, cv_text, profile = _load(user, int(number))
        return dict(result.get("job") or {}), cv_text, profile, result
    bind_usage_user_id(int(user["id"]))
    cv = get_active_cv_document(int(user["id"])) or {}
    cv_text = str(cv.get("extracted_text") or "").strip() or str(build_candidate(user, cv)["text"])
    offer = next(iter(open_offers(int(number))), None) if kind == "offer" else None
    job = {"title": offer["title"], "company": offer["company"]["name"], "description": offer["description"]} if offer else {}
    return job, cv_text, public_user(user), None


@router.post("/me/interview-practices")
@waits
def start_practice(body: PracticeStart, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    user_id = int(user["id"])
    check_practice_limit(user_id)
    if body.again is not None:
        return interview_practice.again(user_id, body.again)
    source = f"result:{body.result_id}" if body.result_id else f"offer:{body.offer_id}" if body.offer_id else "job"
    job, cv_text, profile, result = _context(user, source)
    if body.offer_id and not job:
        raise CompanyError("api.offer_not_found", status=404)
    if source == "job":
        job = {"title": body.title.strip()}
        if len(job["title"]) < 2:
            raise CompanyError("practice.error.title")
    prep = (result or {}).get("interview_prep")
    if not prep:
        require_ai(user_id)
        try:
            prep = write_interview_prep(cv_text, job, dict((result or {}).get("match") or {}), profile, llm_call=call_llm)
        except Exception as exc:  # noqa: BLE001 — LLM quota, missing keys, network
            logger.warning("Interview questions failed for %s: %s", source, exc)
            raise _failed("api.interview_failed", exc) from exc
        if result:
            save_interview_prep(user_id, int(body.result_id or 0), prep)
    return interview_practice.start(user_id, source, job, profile, prep["questions"])


@router.get("/me/interview-practices")
def read_practices(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"practices": interview_practice.history(int(user["id"]))}


@router.get("/me/interview-practices/{practice_id}")
def read_practice(practice_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return interview_practice.read(int(user["id"]), practice_id)


@router.post("/me/interview-practices/{practice_id}/review")
@waits
def review_practice(
    practice_id: int, body: PracticeAnswers, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    """Every answer is read at once. The answers stay on the screen when the AI does not reply."""
    user_id = int(user["id"])
    practice = interview_practice.read(user_id, practice_id)
    require_ai(user_id)
    try:
        job, cv_text, _, _ = _context(user, practice["source"])
    except HTTPException:  # the offer was removed meanwhile: its title is enough
        job, cv_text, _, _ = _context(user, "job")
    try:
        return interview_practice.review(user_id, practice_id, body.answers, str(job.get("description") or ""), cv_text, call_llm)
    except CompanyError:
        raise
    except Exception as exc:  # noqa: BLE001 — LLM quota, missing keys, network
        logger.warning("Interview review failed for %s: %s", practice_id, exc)
        if isinstance(exc, interview_practice.ReviewUnavailable):
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=t("practice.error.review")) from exc
        raise _failed("practice.error.failed", exc) from exc


@router.delete("/me/interview-practices/{practice_id}")
def forget_practice(practice_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    interview_practice.forget(int(user["id"]), practice_id)
    return {"ok": True}
