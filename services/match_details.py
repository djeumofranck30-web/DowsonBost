"""Detailed ATS report of one offer, written when the candidate asks for it.

The analysis only scores the offers (short AI answer). The long report (skills,
experience gaps, CV changes) is requested the first time an offer is opened or
a document is generated, then saved with the offer.
"""

from __future__ import annotations

from typing import Any

from observability import get_logger
from persistence import get_active_cv_document, get_analysis_apply_context, save_result_match
from services.ai_cache import save_ai_answers
from services.cv_analysis import match_cv_to_job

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
    from services.llm_usage import bind_usage_user_id

    match = dict(result.get("match") or {})
    if not details_pending(match):
        return result

    context = get_analysis_apply_context(user_id, int(result["analysis_id"])) or {}
    cv_text = str(context.get("cv_text") or "").strip()
    if not cv_text:
        cv_text = str((get_active_cv_document(user_id) or {}).get("extracted_text") or "").strip()
    if not cv_text:
        raise MatchDetailsUnavailable("CV introuvable : relancez une analyse avec votre CV.")

    profile = dict(context.get("user_profile") or {})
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
        raise MatchDetailsUnavailable(str(exc)) from exc
    finally:
        bind_usage_user_id(None)
    if report.get("_fallback"):
        raise MatchDetailsUnavailable("L'IA n'a pas renvoyé de rapport exploitable. Réessayez.")

    full = {**report, **{key: match[key] for key in _SCORE_FIELDS if match.get(key) not in (None, "")}}
    cache_key = str(match.get("cache_key") or "")
    if cache_key:
        full["cache_key"] = cache_key
        save_ai_answers(user_id, {cache_key: full})
    save_result_match(user_id, int(result["result_id"]), full)
    return {**result, "match": full}
