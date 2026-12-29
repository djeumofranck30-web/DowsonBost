"""Detailed ATS report of one offer, written when the candidate asks for it.

The analysis only scores the offers (short AI answer). The long report (skills,
experience gaps, CV changes) is requested the first time an offer is opened or
a document is generated, then saved with the offer.
"""

from __future__ import annotations

from typing import Any

from i18n import t
from observability import get_logger
from persistence import get_active_cv_document, get_analysis_apply_context, save_result_match
from services.ai_cache import save_ai_answers
from services.cv_analysis import match_cv_to_job
from services.llm_errors import public_llm_error
from services.minors import require_ai

logger = get_logger(__name__)

# Shown with the offer list: the report must not contradict them.
_SCORE_FIELDS = (
    "score_correspondance",
    "score_competences",
    "score_experiences",
    "score_titre",
    "score_localisation",
    "synthese_ats",
    "titre_cv_recommande",
)


class MatchDetailsUnavailable(RuntimeError):
    """The AI could not write the report; the scores are still valid."""


def details_pending(match: dict[str, Any] | None) -> bool:
    return bool((match or {}).get("details_pending"))


def ensure_match_details(user_id: int, result: dict[str, Any]) -> dict[str, Any]:
    """Return the offer with its full report, asking the AI only the first time."""
    from services.llm_usage import bind_usage_user_id, current_usage_user_id

    match = dict(result.get("match") or {})
    if not details_pending(match):
        return result
    require_ai(user_id)

    context = get_analysis_apply_context(user_id, int(result["analysis_id"])) or {}
    cv_text = str(context.get("cv_text") or "").strip()
    if not cv_text:
        cv_text = str((get_active_cv_document(user_id) or {}).get("extracted_text") or "").strip()
    if not cv_text:
        raise MatchDetailsUnavailable(t("api.cv_not_found"))

    profile = dict(context.get("user_profile") or {})
    before = current_usage_user_id()
    bind_usage_user_id(user_id)
    try:
        report = match_cv_to_job(
            cv_text,
            dict(result.get("job") or {}),
            cv_profile=context.get("criteria") or None,
            target_job_title=str(profile.get("target_job_title") or ""),
            user_profile=profile or None,
        )
    except Exception as exc:  # noqa: BLE001 — quota, missing keys, network
        logger.warning("Match details failed for result %s: %s", result.get("result_id"), exc)
        raise MatchDetailsUnavailable(public_llm_error(exc)) from exc
    finally:
        # The caller may ask the AI again for the same candidate: a minor must stay on their own service.
        bind_usage_user_id(before)
    if report.get("_fallback"):
        raise MatchDetailsUnavailable(t("api.report_unreadable"))

    # Opened before the AI had rated the offer: this report gives the score.
    unrated = bool(match.get("score_pending"))
    shown = {} if unrated else {key: match[key] for key in _SCORE_FIELDS if match.get(key) not in (None, "")}
    full = {**report, **shown}
    cache_key = str(match.get("cache_key") or "")
    if cache_key:
        full["cache_key"] = cache_key
        save_ai_answers(user_id, {cache_key: full})
    if unrated:
        score = int(full.get("score_correspondance") or 0)
        save_result_match(user_id, int(result["result_id"]), full, score=score)
        return {**result, "match": full, "score": score}
    save_result_match(user_id, int(result["result_id"]), full)
    return {**result, "match": full}
