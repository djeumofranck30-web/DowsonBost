"""Full CV analysis pipeline: extraction, criteria, search, matching and ranking.

Extracted from ``app.py``; ``app`` re-exports these names for compatibility.
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from job_filters import (
    SEARCH_PHASE_BONUS,
    apply_strict_job_filters,
    build_profile_search_locations,
    build_skill_mission_search_queries,
    format_filter_rejection_hint,
    job_max_age_label,
    resolve_experience_level,
)
from priority_employers import (
    PRIORITY_EMPLOYER_RANK_BONUS,
    is_priority_employer,
    matching_priority_key,
)
from i18n import (
    experience_label,
    job_provider_label,
    t,
)
from world_geo import (
    format_countries_summary,
    profile_countries,
)
from constants import (
    ANALYSIS_DEPTH_TOP,
    GROQ_INTER_CALL_DELAY_SEC,
    MATCHING_CANDIDATE_POOL,
    PARALLEL_MATCH_KEYS_PER_PROVIDER,
    PARALLEL_MATCH_MAX_WORKERS,
    TOP_MATCHING_JOBS,
)
from services.hunter import hunter_configured
from services.application import (
    prefetch_recruiter_emails_for_results,
    stored_recruiter_email,
)
from services.matching import (
    fallback_match_result,
)
from job_providers import (
    serpapi_quota_exhausted,
)

from services import job_search as _job_search
from services.job_search import (  # noqa: F401
    ProgressReporter,
    _report_progress,
    cached_search_jobs,
)
from services.cv_analysis import (  # noqa: F401
    cached_build_job_search_plan,
    cached_extract_criteria,
    cached_match_cv_to_job,
    match_cv_to_job,
)
from services.llm import (  # noqa: F401
    collect_parallel_llm_slots,
    parallel_match_summary,
)
from services.cv_extraction import (  # noqa: F401
    extract_cv_text,
)



def rank_jobs_for_cv(
    jobs: list[dict[str, Any]],
    cv_text: str,
    keywords: list[str],
    top_n: int = TOP_MATCHING_JOBS,
    *,
    target_job_title: str = "",
    cv_profile: dict[str, Any] | None = None,
    user_profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Pre-rank jobs by keyword and title overlap before deep AI matching."""
    cv_lower = cv_text.lower()
    keyword_set = {kw.lower() for kw in keywords if kw and len(kw) > 1}
    if cv_profile:
        for kw in (cv_profile.get("competences_techniques") or [])[:15]:
            if kw:
                keyword_set.add(str(kw).lower())
        for kw in (cv_profile.get("mots_cles") or [])[:10]:
            if kw:
                keyword_set.add(str(kw).lower())

    stopwords = {
        "de", "du", "des", "le", "la", "les", "en", "et", "ou", "un", "une",
        "pour", "par", "sur", "avec", "the", "and", "or",
    }
    target_tokens = {
        t for t in re.findall(r"\w+", target_job_title.lower()) if t not in stopwords and len(t) > 2
    }
    metier = str((cv_profile or {}).get("metier", "")).strip()
    metier_tokens = {
        t for t in re.findall(r"\w+", metier.lower()) if t not in stopwords and len(t) > 2
    }
    employer_countries = profile_countries(user_profile) if user_profile else None

    def quick_score(job: dict[str, Any]) -> int:
        title = str(job.get("title", "")).lower()
        blob = f"{title} {job.get('description', '')}".lower()
        hits = sum(1 for kw in keyword_set if kw in blob)
        cv_hits = sum(1 for kw in keyword_set if kw in blob and kw in cv_lower)
        title_overlap = sum(1 for token in target_tokens if token in title)
        metier_overlap = sum(1 for token in metier_tokens if token in title)
        phase_bonus = SEARCH_PHASE_BONUS.get(str(job.get("_search_phase") or ""), 0)
        employer_bonus = (
            PRIORITY_EMPLOYER_RANK_BONUS
            if is_priority_employer(job, countries=employer_countries)
            else 0
        )
        return (
            hits * 8
            + cv_hits * 5
            + title_overlap * 18
            + metier_overlap * 12
            + phase_bonus
            + employer_bonus
        )

    return sorted(jobs, key=quick_score, reverse=True)[:top_n]


def build_matching_results(
    jobs: list[dict[str, Any]],
    cv_text: str,
    keywords: list[str],
    top_n: int = TOP_MATCHING_JOBS,
    *,
    pool_size: int | None = None,
    cv_profile: dict[str, Any] | None = None,
    target_job_title: str = "",
    user_profile: dict[str, Any] | None = None,
    progress: ProgressReporter | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """AI-match candidates from a wide online search and keep only the requested best offers."""
    try:
        from services.llm_usage import bind_current_user_from_streamlit, bind_usage_user_id

        profile_id = (user_profile or {}).get("id")
        if profile_id is not None:
            bind_usage_user_id(int(profile_id))
        bind_current_user_from_streamlit()
    except Exception:  # noqa: BLE001
        pass
    candidate_limit = min(len(jobs), pool_size or MATCHING_CANDIDATE_POOL)
    candidates = rank_jobs_for_cv(
        jobs,
        cv_text,
        keywords,
        top_n=candidate_limit,
        target_job_title=target_job_title,
        cv_profile=cv_profile,
        user_profile=user_profile,
    )

    key_slots = collect_parallel_llm_slots(PARALLEL_MATCH_KEYS_PER_PROVIDER)
    worker_count = min(PARALLEL_MATCH_MAX_WORKERS, max(1, len(key_slots)))
    use_parallel = worker_count > 1 and len(candidates) > 1

    _report_progress(
        progress,
        60,
        t(
            "analysis.progress.match_keys",
            offers=len(candidates),
            keys=parallel_match_summary(),
        ),
    )

    results: list[dict[str, Any]] = []
    partial_matches = 0
    match_start = 60
    match_end = 95
    total_candidates = len(candidates)

    def _report_match_progress(done: int) -> None:
        if total_candidates <= 0:
            return
        span = match_end - match_start
        pct = match_start + int(span * done / total_candidates)
        _report_progress(
            progress,
            pct,
            f"Matching IA — {done}/{total_candidates} offre(s) analysée(s)",
        )

    def _match_one(index: int, job: dict[str, Any]) -> tuple[int, dict[str, Any], dict[str, Any]]:
        provider, api_key = key_slots[index % len(key_slots)]
        try:
            match = match_cv_to_job(
                cv_text,
                job,
                cv_profile=cv_profile,
                target_job_title=target_job_title,
                user_profile=user_profile,
                llm_provider=provider,
                llm_api_key=api_key,
            )
        except Exception:  # noqa: BLE001 — fallback per offer
            match = fallback_match_result(job)
        return index, job, match

    if use_parallel:
        ordered: list[tuple[int, dict[str, Any], dict[str, Any]] | None] = [None] * len(candidates)
        completed = 0
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [
                executor.submit(_match_one, index, job)
                for index, job in enumerate(candidates)
            ]
            for future in as_completed(futures):
                index, job, match = future.result()
                ordered[index] = (index, job, match)
                completed += 1
                _report_match_progress(completed)
        for item in ordered:
            if item is None:
                continue
            _, job, match = item
            if match.get("_fallback"):
                partial_matches += 1
            results.append({"job": job, "match": match})
    else:
        profile_json = json.dumps(cv_profile or {}, sort_keys=True, ensure_ascii=False)
        provider, api_key = key_slots[0] if key_slots else (None, None)
        for index, job in enumerate(candidates):
            if index > 0:
                time.sleep(GROQ_INTER_CALL_DELAY_SEC)
            if provider and api_key:
                match = match_cv_to_job(
                    cv_text,
                    job,
                    cv_profile=cv_profile,
                    target_job_title=target_job_title,
                    user_profile=user_profile,
                    llm_provider=provider,
                    llm_api_key=api_key,
                )
            else:
                job_json = json.dumps(job, sort_keys=True, ensure_ascii=False)
                match = cached_match_cv_to_job(
                    cv_text,
                    job_json,
                    profile_json,
                    target_job_title,
                )
            if match.get("_fallback"):
                partial_matches += 1
            results.append({"job": job, "match": match})
            _report_match_progress(index + 1)

    employer_countries = profile_countries(user_profile) if user_profile else None
    _report_progress(progress, match_end, "Classement des meilleures offres…")
    results.sort(
        key=lambda entry: (
            int(entry["match"].get("score_correspondance", 0)),
            matching_priority_key(entry.get("job") or {}, countries=employer_countries),
        ),
        reverse=True,
    )
    # Search may find hundreds of offers; display only the N best requested by depth.
    return results[: max(0, int(top_n))], partial_matches


def matching_display_limit(analysis: dict[str, Any] | None) -> int:
    """How many ranked offers the selected depth asked to show."""
    if not analysis:
        return int(TOP_MATCHING_JOBS)
    depth = str(analysis.get("analysis_depth") or "")
    if depth in ANALYSIS_DEPTH_TOP:
        return int(ANALYSIS_DEPTH_TOP[depth])
    try:
        top = int(analysis.get("matching_top") or 0)
    except (TypeError, ValueError):
        top = 0
    if top > 0:
        return top
    return int(TOP_MATCHING_JOBS)


def cap_results_to_requested_best(
    results: list[dict[str, Any]],
    analysis: dict[str, Any] | None = None,
    *,
    top_n: int | None = None,
) -> list[dict[str, Any]]:
    """Keep the N best ATS matches, even if many more were found online."""
    ranked = sorted(
        list(results or []),
        key=lambda item: (
            int((item.get("match") or {}).get("score_correspondance", 0)),
            matching_priority_key(item.get("job") or {}),
        ),
        reverse=True,
    )
    limit = int(top_n) if top_n is not None else matching_display_limit(analysis)
    return ranked[: max(0, limit)]


def run_cv_analysis_pipeline(
    pdf_bytes: bytes | None,
    job_provider: str,
    user_profile: dict[str, Any],
    *,
    matching_pool: int | None = None,
    matching_top: int | None = None,
    cv_text_override: str | None = None,
    extraction_method_override: str = "native",
    search_refresh_key: str = "",
    progress: ProgressReporter | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Run the CV analysis pipeline without mutating the Streamlit DOM."""
    notices: list[dict[str, str]] = []
    pool_size = matching_pool or MATCHING_CANDIDATE_POOL
    top_n = matching_top or TOP_MATCHING_JOBS

    _report_progress(progress, 2, t("analysis.progress.init"))

    target_title = str(user_profile.get("target_job_title", "")).strip()
    if not target_title:
        notices.append(
            {
                "level": "warning",
                "text": "Poste visé manquant — renseignez-le dans **Mon profil** avant l'analyse.",
            }
        )
        return None, notices

    if not cv_text_override and not pdf_bytes:
        notices.append(
            {
                "level": "warning",
                "text": "CV manquant — déposez un PDF ou un DOCX, ou enregistrez un CV actif pour la recherche automatique.",
            }
        )
        return None, notices

    _report_progress(progress, 8, t("analysis.progress.extract"))

    with ThreadPoolExecutor(max_workers=2) as executor:
        plan_future = executor.submit(cached_build_job_search_plan, target_title)
        if cv_text_override:
            search_plan = plan_future.result()
            cv_text, method = cv_text_override, extraction_method_override
        else:
            cv_future = executor.submit(extract_cv_text, pdf_bytes or b"")
            search_plan = plan_future.result()
            cv_text, method = cv_future.result()

    _report_progress(progress, 18, t("analysis.progress.extract"))
    criteria = cached_extract_criteria(cv_text)
    extra_skills = [
        item.strip()
        for item in re.split(r"[,;\n]", str(user_profile.get("skills_text") or ""))
        if item.strip()
    ]
    if extra_skills:
        current = [str(item) for item in (criteria.get("competences_techniques") or [])]
        criteria["competences_techniques"] = list(dict.fromkeys(current + extra_skills))
    skill_queries = tuple(build_skill_mission_search_queries(criteria))

    _report_progress(progress, 22, t("analysis.progress.search"))

    query = target_title
    metier = search_plan.get("metier") or target_title
    alternate_queries = tuple(search_plan.get("variantes") or ())
    country = user_profile.get("country", "France")
    contract_type = user_profile.get("contract_type", "CDI")
    profile_json = json.dumps(user_profile, ensure_ascii=False, sort_keys=True)

    notices.append(
        {
            "level": "info",
            "text": t(
                "pipeline.search_phases",
                title=target_title,
            ),
        }
    )
    notices.append(
        {
            "level": "info",
            "text": (
                f"Filtre publication : **{job_max_age_label(user_profile.get('job_max_age_days', 7))}**."
            ),
        }
    )

    # cached_search_jobs reads the reporter from the job_search module.
    _job_search._active_search_progress = progress
    try:
        search_result = cached_search_jobs(
            job_provider,
            query,
            country,
            profile_json,
            metier,
            contract_type=contract_type,
            alternate_queries=alternate_queries,
            refresh_key=search_refresh_key,
            skill_queries=skill_queries,
            target_count=pool_size,
        )
    finally:
        _job_search._active_search_progress = None

    _report_progress(progress, 48, t("analysis.progress.filter"))

    raw_jobs = search_result["jobs"]
    if serpapi_quota_exhausted():
        notices.append(
            {"level": "warning", "text": t("pipeline.serpapi_exhausted")}
        )
    if method == "ocr":
        notices.append({"level": "warning", "text": t("pipeline.ocr_detected")})

    if criteria.get("_heuristic"):
        notices.append({"level": "warning", "text": t("pipeline.heuristic")})

    keywords = criteria.get("mots_cles") or criteria.get("competences_techniques") or []
    jobs, filter_stats = apply_strict_job_filters(
        raw_jobs,
        user_profile,
        cv_profile=criteria,
        min_keep=0,
    )
    _report_progress(
        progress,
        58,
        t("pipeline.filter_done", kept=len(jobs), total=len(raw_jobs)),
    )

    providers_used = search_result.get("providers_used") or [job_provider]
    if len(providers_used) > 1:
        sources = ", ".join(job_provider_label(p) for p in providers_used)
        source_text = t("pipeline.engines_multi", names=sources)
    else:
        source_text = t(
            "pipeline.engine_single",
            name=job_provider_label(providers_used[0]),
        )

    profile_locations = search_result.get("profile_locations") or build_profile_search_locations(
        user_profile
    )
    zone_preview = ", ".join(profile_locations[:3])
    if len(profile_locations) > 3:
        zone_preview += "…"

    notices.append(
        {
            "level": "info",
            "text": t(
                "pipeline.search_targeted",
                country=country,
                zones=zone_preview,
                source=source_text,
            ),
        }
    )
    notices.append(
        {
            "level": "info",
            "text": t(
                "pipeline.priority_employers",
                countries=", ".join(profile_countries(user_profile) or [country]),
            ),
        }
    )

    if not raw_jobs:
        notices.append({"level": "warning", "text": t("pipeline.no_raw_jobs")})
        notices.append(
            {
                "level": "info",
                "text": t(
                    "pipeline.query_tested",
                    query=search_result.get("query_used", query),
                    location=search_result.get("location_used", f"tout {country}"),
                ),
            }
        )
        return None, notices

    if not jobs:
        level_label = experience_label(
            resolve_experience_level(user_profile, criteria)
        )
        hint = format_filter_rejection_hint(filter_stats, user_profile)
        notices.append(
            {
                "level": "warning",
                "text": t(
                    "pipeline.no_filtered",
                    contract=user_profile.get("contract_type"),
                    level=level_label,
                    countries=format_countries_summary(user_profile),
                ),
            }
        )
        notices.append({"level": "info", "text": t("pipeline.main_block", hint=hint)})
        notices.append(
            {
                "level": "info",
                "text": t(
                    "pipeline.rejection_stats",
                    total=filter_stats.get("total", 0),
                    contract=filter_stats.get("rejected_contract", 0),
                    geo=filter_stats.get("rejected_geo", 0),
                    experience=filter_stats.get("rejected_experience", 0),
                    sector=filter_stats.get("rejected_sector", 0),
                    age=filter_stats.get("rejected_publication_age", 0),
                ),
            }
        )
        return None, notices

    if search_result.get("strategy") not in (None, "Recherche précise"):
        notices.append(
            {
                "level": "info",
                "text": t(
                    "pipeline.expanded_search",
                    strategy=search_result["strategy"],
                    query=search_result.get("query_used"),
                    raw=len(raw_jobs),
                    filtered=len(jobs),
                ),
            }
        )

    backfilled = int(filter_stats.get("backfilled_older") or 0)
    kept_strict = int(filter_stats.get("kept_strict") or 0)
    if backfilled:
        notices.append(
            {
                "level": "info",
                "text": t(
                    "pipeline.filter_backfill",
                    age=job_max_age_label(user_profile.get("job_max_age_days", 7)),
                    strict=kept_strict,
                    added=backfilled,
                    target=top_n,
                ),
            }
        )
    elif len(jobs) < top_n:
        notices.append(
            {
                "level": "info",
                "text": t(
                    "pipeline.filter_shortfall",
                    kept=len(jobs),
                    total=len(raw_jobs),
                    target=top_n,
                ),
            }
        )

    results, partial_matches = build_matching_results(
        jobs,
        cv_text,
        keywords,
        top_n=top_n,
        pool_size=pool_size,
        cv_profile=criteria,
        target_job_title=target_title,
        user_profile=user_profile,
        progress=progress,
    )
    results = cap_results_to_requested_best(results, top_n=top_n)

    _report_progress(progress, 96, t("analysis.progress.recruiter_emails"))
    results = prefetch_recruiter_emails_for_results(results)
    prepared_emails = sum(
        1 for entry in results if stored_recruiter_email(entry.get("job") or {})
    )
    notices.append(
        {
            "level": "info",
            "text": t(
                "pipeline.recruiter_emails",
                found=prepared_emails,
                total=len(results),
            ),
        }
    )
    if not hunter_configured():
        notices.append(
            {
                "level": "warning",
                "text": t("pipeline.hunter_missing"),
            }
        )

    _report_progress(progress, 98, t("analysis.progress.match"))

    if partial_matches:
        notices.append(
            {
                "level": "warning",
                "text": t("pipeline.degraded", count=partial_matches),
            }
        )

    notices.append(
        {
            "level": "info",
            "text": t(
                "pipeline.parallel_match",
                keys=parallel_match_summary(),
                pool=min(len(jobs), pool_size),
                results=len(results),
            ),
        }
    )

    analysis = {
        "cv_text": cv_text,
        "extraction_method": method,
        "criteria": criteria,
        "user_profile": user_profile,
        "target_job_title": target_title,
        "search_plan": search_plan,
        "filter_stats": filter_stats,
        "jobs_found": len(jobs),
        "jobs_raw": len(raw_jobs),
        "search_strategy": search_result.get("strategy"),
        "search_query_used": search_result.get("query_used"),
        "results": results,
        "job_provider": job_provider,
        "matching_top": top_n,
        "matching_pool": pool_size,
    }
    _report_progress(progress, 100, t("analysis.progress.done"))
    return analysis, notices

