"""Read a CV during sign-up, to fill in the search form. Nothing is stored."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status

from api.throttle import check_cv_reading_limit
from constants import ANALYSIS_JOB_MAX_PDF_BYTES, CV_PREFILL_MAX_PAGES, CV_PREFILL_MAX_SKILLS, MIN_CV_TEXT_LENGTH
from observability import get_logger
from services.cv_analysis import extract_cv_profile
from services.cv_extraction import extract_text_native
from services.cv_import import detect_document_kind, extract_document_text

router = APIRouter(tags=["auth"])
logger = get_logger(__name__)


def _profile_from_cv(data: bytes, kind: str) -> dict[str, Any]:
    # No OCR here: visitors have no account yet, and it costs one AI call per page.
    text = (
        extract_text_native(data, max_pages=CV_PREFILL_MAX_PAGES)
        if kind == "pdf"
        else extract_document_text(data)[0]
    )
    if len(text) < MIN_CV_TEXT_LENGTH:
        return {}
    profile = extract_cv_profile(text)
    # Without AI the profile is only guessed: better to leave the form empty.
    return {} if profile.get("_heuristic") else profile


@router.post("/auth/read-cv")
def read_cv(request: Request, pdf: UploadFile = File()) -> dict[str, Any]:
    """Job title, level and skills found in the CV. Empty values when it cannot be read."""
    data = pdf.file.read(ANALYSIS_JOB_MAX_PDF_BYTES + 1)
    if len(data) > ANALYSIS_JOB_MAX_PDF_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="pdf_too_large")
    kind = detect_document_kind(data)
    if kind not in {"pdf", "docx"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="unsupported_cv")
    check_cv_reading_limit(request)
    try:
        profile = _profile_from_cv(data, kind)
    except Exception as exc:  # noqa: BLE001 - the visitor can still fill in the form
        logger.warning("CV not read during sign-up: %s", type(exc).__name__)
        profile = {}
    level = str(profile.get("niveau_experience") or "")
    skills = [*(profile.get("competences_techniques") or []), *(profile.get("outils") or [])]
    return {
        "target_job_title": str(profile.get("metier") or "")[:120],
        "experience_level": level if level in {"junior", "confirme", "senior"} else "",
        "skills_text": ", ".join(list(dict.fromkeys(skills))[:CV_PREFILL_MAX_SKILLS]),
    }
