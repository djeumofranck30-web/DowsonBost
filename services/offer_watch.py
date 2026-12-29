"""New-offer alert: search, score only the offers never seen, e-mail the good ones.

Unlike the scheduled analysis, nothing is computed twice: the CV profile comes
from the last analysis and offers already shown to the candidate are skipped.
Offers under the threshold are remembered by ``services.ai_cache``.
"""

from __future__ import annotations

import json
from typing import Any

from config import get_app_base_url
from constants import OFFER_WATCH_MAX_AGE_DAYS, OFFER_WATCH_MAX_NEW_OFFERS
from email_service import build_alert_email, email_configured, send_alert_email
from i18n import set_locale, t
from job_filters import apply_strict_job_filters, normalize_job_max_age_days, profile_ready_for_matching
from observability import get_logger
from persistence import (
    claim_offer_watch,
    SeenOffers,
    delete_analysis,
    get_active_cv_document,
    get_users_due_for_offer_watch,
    log_scheduled_run,
    save_analysis,
)
from services.features import is_open
from services.ai_cache import load_ai_answers
from services.cv_analysis import match_cache_key
from services.job_search import cached_search_jobs
from services.minors import ai_allowed
from services.pipeline import build_matching_results, rank_jobs_for_cv
from services.push import tell_offers

logger = get_logger(__name__)

TRIGGER = "watch"


def _unseen(user_id: int, jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Offers not in any analysis yet, each once even if several boards list it."""
    seen = SeenOffers(user_id)
    fresh: list[dict[str, Any]] = []
    for job in jobs:
        if job in seen:
            continue
        seen.add(job)
        fresh.append(job)
    return fresh


def _good_new_offers(
    user: dict[str, Any], cv: dict[str, Any], provider: str, min_score: int, run_key: str
) -> tuple[list[dict[str, Any]], int]:
    """(results at or above ``min_score``, offers found online)."""
    title = str(user.get("target_job_title") or "").strip()
    cv_text = str(cv.get("extracted_text") or "")
    criteria = dict(cv.get("criteria") or {})
    profile = {
        **user,
        "job_max_age_days": min(
            OFFER_WATCH_MAX_AGE_DAYS, normalize_job_max_age_days(user.get("job_max_age_days"))
        ),
    }
    found = cached_search_jobs(
        provider,
        title,
        str(user.get("country") or "France"),
        json.dumps(profile, ensure_ascii=False, sort_keys=True, default=str),
        title,
        contract_type=str(user.get("contract_type") or "CDI"),
        refresh_key=run_key,
    )["jobs"]
    kept, _stats = apply_strict_job_filters(found, profile, cv_profile=criteria)
    fresh = _unseen(int(user["id"]), kept)

    # Offers scored by an earlier run cost nothing: only the others are limited.
    keys = [match_cache_key(cv_text, job, title, profile) for job in fresh]
    known = load_ai_answers(int(user["id"]), keys)
    scored_before = [job for job, key in zip(fresh, keys, strict=True) if key in known]
    to_score = rank_jobs_for_cv(
        [job for job, key in zip(fresh, keys, strict=True) if key not in known],
        cv_text,
        list(criteria.get("mots_cles") or criteria.get("competences_techniques") or []),
        top_n=OFFER_WATCH_MAX_NEW_OFFERS,
        target_job_title=title,
        cv_profile=criteria,
        user_profile=profile,
    )
    candidates = scored_before + to_score
    if not candidates:
        return [], len(found)
    results, _partial = build_matching_results(
        candidates,
        cv_text,
        [],
        top_n=len(candidates),
        pool_size=len(candidates),
        cv_profile=criteria,
        target_job_title=title,
        user_profile=profile,
    )
    good = [
        entry
        for entry in results
        if not entry["match"].get("_fallback")
        and int(entry["match"].get("score_correspondance") or 0) >= min_score
    ]
    return good, len(found)


def watch_offers_for_user(row: dict[str, Any]) -> str:
    """One run for one candidate. Returns ``sent``, ``nothing`` or ``skipped``."""
    from auth import get_user_by_id
    from services.llm_usage import bind_usage_user_id

    user_id = int(row["user_id"])
    bind_usage_user_id(user_id)
    user = get_user_by_id(user_id)
    cv = get_active_cv_document(user_id)
    if not user or not cv or not ai_allowed(user_id) or not profile_ready_for_matching(user)[0]:
        return "skipped"
    locale = set_locale(str(user.get("preferred_language") or "fr"))
    title = str(user["target_job_title"]).strip()
    provider = str(row.get("auto_search_provider") or "all")

    good, found = _good_new_offers(
        user,
        cv,
        provider,
        int(row["watch_min_score"]),
        run_key=f"watch-{user_id}-{row.get('next_watch_at') or ''}",
    )
    if not good:
        return "nothing"

    analysis_id = save_analysis(
        user_id,
        {
            "cv_text": cv.get("extracted_text") or "",
            "criteria": cv.get("criteria") or {},
            "user_profile": user,
            "target_job_title": title,
            "jobs_found": len(good),
            "jobs_raw": found,
            "job_provider": provider,
            "results": good,
        },
        cv_fingerprint=str(cv.get("fingerprint") or ""),
        analysis_depth="alerte",
    )
    subject = t("email.subject", locale=locale, count=len(good), title=title)
    sent, message = False, ""
    try:
        html_body, text_body = build_alert_email(
            str(user.get("full_name") or ""),
            title,
            [{"score": entry["match"]["score_correspondance"], "job": entry["job"]} for entry in good],
            locale=locale,
            app_url=f"{get_app_base_url()}/analyse/{analysis_id}",
        )
        sent, message = send_alert_email(
            str(user.get("email") or ""),
            subject,
            html_body,
            text_body=text_body,
            locale=locale,
        )
    finally:
        if not sent:
            # Otherwise these offers would count as seen and never be announced.
            delete_analysis(user_id, analysis_id)
    if not sent:
        raise RuntimeError(f"E-mail non envoyé : {message}")
    log_scheduled_run(user_id, "success", analysis_id=analysis_id, trigger_source=TRIGGER)
    tell_offers(
        user,
        subject,
        [(str(entry["job"].get("title") or ""), str(entry["job"].get("company") or "")) for entry in good],
        f"/analyse/{analysis_id}",
    )
    return "sent"


def run_due_offer_watches() -> dict[str, int]:
    """Every candidate whose alert is due. One failure never stops the others."""
    from services.llm_usage import bind_usage_user_id

    counts = {"sent": 0, "nothing": 0, "skipped": 0, "failed": 0}
    if not email_configured():
        logger.warning("New-offer alerts skipped: no e-mail service configured")
        return counts
    if not is_open("analysis"):  # these alerts are scored by the AI too
        return counts
    for row in get_users_due_for_offer_watch():
        user_id = int(row["user_id"])
        # The next date is set first: a failing run must not be paid again every pass.
        if not claim_offer_watch(row):
            continue
        try:
            outcome = watch_offers_for_user(row)
        except Exception as exc:  # noqa: BLE001
            logger.exception("New-offer alert failed for user %s", user_id)
            log_scheduled_run(
                user_id, "failed", error_message=str(exc)[:500], trigger_source=TRIGGER
            )
            outcome = "failed"
        finally:
            bind_usage_user_id(None)
        counts[outcome] += 1
    return counts
