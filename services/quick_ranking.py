"""First ranking of a waiting analysis, in a second or two: no AI, no job site.

Every analysis needs several AI calls, whose number per minute is limited, so with
many candidates at once most of them wait for their turn. Meanwhile this ranking
uses the offers collected in advance (services/offer_store.py). The analysis then
adds the offers of the other engines and the scores of the AI.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

from constants import MATCHING_CANDIDATE_POOL, MIN_CV_TEXT_LENGTH
from database import adapt_sql, connect, database_backend
from observability import get_logger
from persistence import init_persistence_tables, utc_now_iso

logger = get_logger(__name__)


def _claim_ticket() -> dict[str, Any] | None:
    """Oldest analysis asked by a candidate that has nothing to show yet."""
    lock = "FOR UPDATE SKIP LOCKED" if database_backend() == "postgres" else ""
    waiting = """
        status IN ('queued', 'running') AND trigger_source = 'ui'
        AND analysis_id IS NULL AND previewed_at IS NULL
    """
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            f"SELECT id FROM analysis_jobs WHERE {waiting} ORDER BY id LIMIT 1 {lock}"
        ).fetchone()
        if not row:
            return None
        claimed = conn.execute(
            adapt_sql("UPDATE analysis_jobs SET previewed_at = ? WHERE id = ? AND previewed_at IS NULL"),
            (utc_now_iso(), row["id"]),
        ).rowcount
        if not claimed:
            return None
        ticket = conn.execute(
            adapt_sql("SELECT * FROM analysis_jobs WHERE id = ?"), (row["id"],)
        ).fetchone()
    return dict(ticket)


def _cv_text(ticket: dict[str, Any]) -> str:
    """Text of the CV. A scanned one needs the AI: it is left to the analysis."""
    from services.cv_extraction import extract_text_native
    from services.cv_import import detect_document_kind, extract_document_text

    text = str(ticket.get("cv_text") or "").strip()
    if text or not ticket.get("pdf_blob"):
        return text
    content = bytes(ticket["pdf_blob"])
    if detect_document_kind(content, "") in {"docx", "txt"}:
        return extract_document_text(content, "")[0]
    text = extract_text_native(content)
    return text if len(text) >= MIN_CV_TEXT_LENGTH else ""


def _areas(profile: dict[str, Any]) -> list[str]:
    """French departments searched, or none when the search is wider."""
    from france_geo import resolve_multi_geo_from_profile
    from world_geo import merge_profile_geo, profile_countries, sync_france_legacy_fields

    if profile_countries(profile) != ["France"]:
        return []
    france = merge_profile_geo(profile)["France"]
    _regions, departments = resolve_multi_geo_from_profile(sync_france_legacy_fields(profile, france))
    return sorted({item["code"] for item in departments})


def quick_analysis(
    cv_text: str, profile: dict[str, Any], pool_size: int
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(analysis without results, offers from the most to the least promising)."""
    from job_filters import apply_strict_job_filters
    from job_providers import (
        DIRECT_ATS_PER_BOARD,
        board_offer_in_countries,
        known_country_codes,
        title_word_groups,
    )
    from persistence import HANDLED_STATUSES, SeenOffers, offers_set_aside
    from services.offer_store import find_offers
    from services.pipeline import add_profile_skills, rank_jobs_for_cv, stored_criteria
    from world_geo import profile_countries

    title = str(profile.get("target_job_title") or "").strip()
    user_id = profile.get("id")
    codes = known_country_codes(profile_countries(profile))
    found = find_offers(title_word_groups(title), codes, _areas(profile))
    if codes:
        # « Remote » or « Mountain View » alone: nothing says that it is in these countries.
        wanted = frozenset(code.upper() for code in codes)
        found = [job for job in found if board_offer_in_countries(job, wanted)]
    criteria = dict(stored_criteria(user_id, cv_text))
    add_profile_skills(criteria, profile)
    jobs, filter_stats = apply_strict_job_filters(found, profile, cv_profile=criteria, min_keep=0)
    if user_id and jobs:
        handled = SeenOffers(int(user_id), HANDLED_STATUSES)
        jobs = [job for job in jobs if job not in handled]
    ranked = rank_jobs_for_cv(
        jobs,
        cv_text,
        list(criteria.get("mots_cles") or criteria.get("competences_techniques") or []),
        top_n=len(jobs),
        target_job_title=title,
        cv_profile=criteria,
        user_profile=profile,
        set_aside=offers_set_aside(int(user_id)) if user_id else None,
    )
    # As in the analysis itself, no company fills the list.
    per_company: Counter[str] = Counter()
    varied = []
    for job in ranked:
        company = str(job.get("company") or "N/A")
        per_company[company] += 1
        if company == "N/A" or per_company[company] <= DIRECT_ATS_PER_BOARD:
            varied.append(job)
    analysis = {
        "cv_text": cv_text,
        "criteria": criteria,
        "user_profile": profile,
        "target_job_title": title,
        "filter_stats": filter_stats,
        "jobs_found": len(jobs),
        "jobs_raw": len(found),
    }
    offers = [
        {**{name: value for name, value in job.items() if name[0] != "_"},
         "description": job.get("description") or job.get("title") or ""}
        for job in varied[:pool_size]
    ]
    return analysis, offers


def preview_next_analysis() -> bool:
    """Show a first ranking for one waiting ticket. Returns True if there was one."""
    from services.live_results import LiveResults

    ticket = _claim_ticket()
    if not ticket:
        return False
    try:
        profile = json.loads(ticket.get("user_profile_json") or "{}")
        cv_text = _cv_text(ticket)
        if cv_text and str(profile.get("target_job_title") or "").strip():
            analysis, offers = quick_analysis(
                cv_text, profile, int(ticket.get("matching_pool") or MATCHING_CANDIDATE_POOL)
            )
            if offers:
                analysis["job_provider"] = str(ticket.get("job_provider") or "all")
                LiveResults(ticket).open(analysis, offers)
    except Exception:  # noqa: BLE001 — the analysis itself does not depend on it
        logger.warning("No first ranking for job %s", ticket.get("id"), exc_info=True)
    return True
