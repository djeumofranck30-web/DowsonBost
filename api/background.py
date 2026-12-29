"""Read a CV, or the data given back by LinkedIn, to fill in the detailed profile. Nothing is saved: the candidate checks it first."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from api.deps import current_candidate
from api.slow_routes import waits
from api.throttle import check_cv_reading_limit
from constants import ANALYSIS_JOB_MAX_PDF_BYTES, CV_PREFILL_MAX_PAGES, MIN_CV_TEXT_LENGTH
from i18n import t
from observability import get_logger
from persistence import get_active_cv_document
from services.companies import CompanyError
from services.cv_background import read_background
from services.cv_extraction import extract_text_native
from services.cv_import import detect_document_kind, extract_document_text
from services.linkedin_import import MAX_ARCHIVE, read_linkedin
from services.llm_usage import bind_usage_user_id
from services.minors import require_ai

router = APIRouter(tags=["candidate"])
logger = get_logger(__name__)


def _refused(key: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=code, detail=t(key))


def _text_of(upload: UploadFile) -> str:
    data = upload.file.read(ANALYSIS_JOB_MAX_PDF_BYTES + 1)
    if len(data) > ANALYSIS_JOB_MAX_PDF_BYTES:
        raise _refused("cv_file.error.too_large")
    kind = detect_document_kind(data)
    if kind not in {"pdf", "docx"}:
        raise _refused("cv_file.error.format")
    try:
        # No OCR here: it costs one AI call per page.
        return (
            extract_text_native(data, max_pages=CV_PREFILL_MAX_PAGES)
            if kind == "pdf"
            else extract_document_text(data)[0]
        )
    except Exception as exc:  # noqa: BLE001 - damaged file or scanned pages
        logger.warning("CV not read for the profile: %s", type(exc).__name__)
        return ""


@router.post("/me/background/from-linkedin")
@waits
def background_from_linkedin(
    files: list[UploadFile] = File(max_length=12), _: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    """What the data given back by LinkedIn says: its archive, or some of its CSV files. No AI reads it."""
    read = []
    for file in files:
        data = file.file.read(MAX_ARCHIVE + 1)
        if len(data) > MAX_ARCHIVE:
            raise CompanyError("linkedin.error.too_large", status=413)
        read.append((file.filename or "", data))
    return read_linkedin(read)


@router.post("/me/background/from-cv")
@waits
def background_from_cv(
    file: UploadFile | None = File(None), user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    """What the given CV says, or the CV of the last analysis when no file is given."""
    user_id = int(user["id"])
    if file is not None:
        text = _text_of(file)
    else:
        text = str((get_active_cv_document(user_id) or {}).get("extracted_text") or "")
    if len(text) < MIN_CV_TEXT_LENGTH:
        raise _refused("api.background.unreadable")
    require_ai(user_id)
    check_cv_reading_limit(user_id)
    bind_usage_user_id(user_id)
    try:
        return read_background(text)
    except Exception as exc:  # noqa: BLE001 - the candidate can still fill in the form
        logger.warning("CV not read for the profile: %s", type(exc).__name__)
        raise _refused("api.background.failed", status.HTTP_502_BAD_GATEWAY) from exc
