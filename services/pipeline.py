"""Full CV analysis pipeline: extraction, criteria, search, matching and ranking.

Extracted from ``app.py``; ``app`` re-exports these names for compatibility.
"""

from __future__ import annotations

import contextvars
import json
import re
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
from typing import Any, Callable
from job_filters import (
    SEARCH_PHASE_BONUS,
    apply_strict_job_filters,
    build_profile_search_locations,
    build_skill_mission_search_queries,
    format_filter_rejection_hint,
    in_preferred_sector,
    job_max_age_label,
    normalize_text,
    resolve_experience_level,
    wanted_contracts,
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
    CV_READINGS_AT_ONCE,
    MATCHING_CANDIDATE_POOL,
    OFFER_SEARCHES_AT_ONCE,
    OFFER_SEARCH_TARGET,
    OFFERS_PER_COMPANY_FIRST,
    PARALLEL_MATCH_KEYS_PER_PROVIDER,
    PARALLEL_MATCH_MAX_WORKERS,
    PREFERRED_SECTOR_BONUS,
    RECRUITER_EMAILS_EXTRA_WAIT_SEC,
    TOP_MATCHING_JOBS,
)
from persistence import HANDLED_STATUSES, SeenOffers, offers_set_aside
from services.ai_cache import ai_cache_key, load_ai_answers, save_ai_answers
from services.hunter import hunter_configured
from services.job_titles import compare_jobs, offer_languages
from services.live_results import LiveResults
from services.application import (
    prefetch_recruiter_emails_for_results,
    stored_recruiter_email,
)
from job_providers import (
    _title_matches_ats_query,
    serpapi_quota_exhausted,
    title_word_groups,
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
    group_jobs_for_scoring,
    match_cache_key,
    score_cv_against_jobs,
)
from services.llm import (  # noqa: F401
    calls_per_key,
    collect_parallel_llm_slots,
    parallel_match_summary,
)
from services.cv_extraction import (  # noqa: F401
    extract_cv_text,
)


# The analyses of one process share its processor, its memory and the job sites: a hundred
# started together read their CVs and search for offers a few at a time.
_cv_readings = threading.BoundedSemaphore(CV_READINGS_AT_ONCE)
_searches = threading.BoundedSemaphore(OFFER_SEARCHES_AT_ONCE)


def job_closeness(job_title: str, target_job_title: str) -> int:
    """3: the title names the job wanted, 2: same job, 1: maybe, 0: another job.

    « Business Analyst » shares a word with « Data analyst », nothing more.
    """
    wanted = title_word_groups(target_job_title)
    if not wanted:
        return 1
    words = normalize_text(job_title)
    relation = compare_jobs(target_job_title, job_title)
    named = [any(name in words for name in names) for names in wanted]
    if all(named):
        return 3
    # « Business Developer » for « Développeur ». No word in common can be the same job in another language.
    if any(named) and not _title_matches_ats_query(job_title, target_job_title):
        return 0
    return {"same": 2, "different": 0}.get(relation, 1)


def rank_jobs_for_cv(
    jobs: list[dict[str, Any]],
    cv_text: str,
    keywords: list[str],
    top_n: int = TOP_MATCHING_JOBS,
    *,
    target_job_title: str = "",
    cv_profile: dict[str, Any] | None = None,
    user_profile: dict[str, Any] | None = None,
    set_aside: Callable[[dict[str, Any]], bool] | None = None,
) -> list[dict[str, Any]]:
    """Pre-rank jobs by keyword and title overlap before deep AI matching.

    ``set_aside`` tells the offers that the candidate has already seen: they only take
    the places left by the new ones. A new offer for another job does not go before them.
    """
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
        sector_bonus = PREFERRED_SECTOR_BONUS if in_preferred_sector(job, user_profile) else 0
        return (
            hits * 8
            + cv_hits * 5
            + title_overlap * 18
            + metier_overlap * 12
            + phase_bonus
            + employer_bonus
            + sector_bonus
        )

    def rank(job: dict[str, Any]) -> tuple[bool, int, int]:
        # The job first: a well-known employer or the right sector never makes up for another job.
        closeness = job_closeness(str(job.get("title", "")), target_job_title)
        new = set_aside is not None and closeness > 0 and not set_aside(job)
        return new, closeness, quick_score(job)

    # With few places, one large company must not take most of them.
    per_company: Counter[str] = Counter()
    ordered = []
    for (new, closeness, _score), job in sorted(
        ((rank(job), job) for job in jobs), key=lambda item: item[0], reverse=True
    ):
        company = normalize_text(str(job.get("company") or ""))
        per_company[company] += 1
        among_first = company in {"", "n/a"} or per_company[company] <= OFFERS_PER_COMPANY_FIRST
        ordered.append(((new, closeness, among_first), job))
    ordered.sort(key=lambda item: item[0], reverse=True)
    return [job for _rank, job in ordered[:top_n]]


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
    on_candidates: Callable[[list[dict[str, Any]]], None] | None = None,
    on_scores: Callable[[list[dict[str, Any]]], None] | None = None,
    set_aside: Callable[[dict[str, Any]], bool] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """AI-match candidates from a wide online search and keep only the requested best offers.

    ``on_candidates`` receives the offers about to be scored, ``on_scores`` the
    results as they arrive.
    """
    try:
        from services.llm_usage import bind_usage_user_id

        profile_id = (user_profile or {}).get("id")
        if profile_id is not None:
            bind_usage_user_id(int(profile_id))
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
        set_aside=set_aside,
    )

    if on_candidates:
        on_candidates(candidates)

    user_id = (user_profile or {}).get("id")
    keys = [match_cache_key(cv_text, job, target_job_title, user_profile) for job in candidates]
    known = load_ai_answers(user_id, keys)
    matches: list[dict[str, Any] | None] = [
        {**known[key], "cache_key": key} if key in known else None for key in keys
    ]
    to_score = [index for index, match in enumerate(matches) if match is None]

    def _announce(indexes: list[int]) -> None:
        if on_scores and indexes:
            on_scores([{"job": candidates[index], "match": matches[index]} for index in indexes])

    _announce([index for index, match in enumerate(matches) if match])

    key_slots = collect_parallel_llm_slots(PARALLEL_MATCH_KEYS_PER_PROVIDER)
    if to_score and not key_slots:
        raise RuntimeError(
            "Aucune clé IA utilisable. Ajoutez-en une dans l’espace administrateur, onglet « Service d’IA »."
        )

    _report_progress(
        progress,
        60,
        t(
            "analysis.progress.match_keys",
            offers=len(candidates),
        ),
    )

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

    if to_score:
        groups = [
            [to_score[position] for position in group]
            for group in group_jobs_for_scoring([candidates[index] for index in to_score])
        ]

        def _score_group(number: int, group: list[int]) -> list[dict[str, Any]]:
            first = number % len(key_slots)
            return score_cv_against_jobs(
                cv_text,
                [candidates[index] for index in group],
                slots=key_slots[first:] + key_slots[:first],
                cv_profile=cv_profile,
                target_job_title=target_job_title,
                user_profile=user_profile,
            )

        done = total_candidates - len(to_score)
        workers = min(PARALLEL_MATCH_MAX_WORKERS, len(key_slots) * calls_per_key(), len(groups))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            # copy_context: token usage stays attached to the candidate.
            futures = {
                executor.submit(
                    contextvars.copy_context().run, _score_group, number, group
                ): group
                for number, group in enumerate(groups)
            }
            for future in as_completed(futures):
                group = futures[future]
                for index, match in zip(group, future.result(), strict=True):
                    matches[index] = {**match, "cache_key": keys[index]}
                # Already paid: kept even if the worker stops before the end.
                save_ai_answers(
                    user_id,
                    {keys[index]: matches[index] for index in group if not matches[index].get("_fallback")},
                )
                _announce(group)
                done += len(group)
                _report_match_progress(done)

    results: list[dict[str, Any]] = [
        {"job": job, "match": match} for job, match in zip(candidates, matches, strict=True) if match
    ]
    partial_matches = sum(1 for entry in results if entry["match"].get("_fallback"))

    employer_countries = profile_countries(user_profile) if user_profile else None
    _report_progress(progress, match_end, "Classement des meilleures offres…")
    results.sort(
        key=lambda entry: (
            int(entry["match"].get("score_correspondance", 0)),
            matching_priority_key(entry.get("job") or {}, countries=employer_countries),
            in_preferred_sector(entry.get("job") or {}, user_profile),
        ),
        reverse=True,
    )
    # Search may find hundreds of offers; display only the N best requested by depth.
    return results[: max(0, int(top_n))], partial_matches


def matching_display_limit(analysis: dict[str, Any] | None) -> int:
    """How many ranked offers this analysis was asked to show, whatever the numbers have become since."""
    if not analysis:
        return int(TOP_MATCHING_JOBS)
    try:
        top = int(analysis.get("matching_top") or 0)
    except (TypeError, ValueError):
        top = 0
    if top > 0:
        return top
    return int(TOP_MATCHING_JOBS)


class RecruiterEmailLookup:
    """Recruiter addresses, looked up while the AI scores the same offers."""

    def __init__(self, displayed: int) -> None:
        self._displayed = displayed
        self._stop = threading.Event()
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._offers: list[dict[str, Any]] = []
        self._future: Any = None

    def start(self, candidates: list[dict[str, Any]]) -> None:
        # Each lookup costs Hunter credits: start early only when every offer
        # being scored will be displayed.
        if len(candidates) <= self._displayed:
            self._offers = list(candidates)
            self._submit([{"job": job} for job in candidates])

    def _submit(self, entries: list[dict[str, Any]]) -> None:
        self._future = self._executor.submit(
            contextvars.copy_context().run,
            lambda: prefetch_recruiter_emails_for_results(entries, stop=self._stop),
        )

    def finish(self, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The results with the addresses found; the rest are looked up when applying."""
        if self._future is None:
            self._offers = [entry["job"] for entry in results]
            self._submit(results)
        wait([self._future], timeout=RECRUITER_EMAILS_EXTRA_WAIT_SEC)
        self._stop.set()
        found = {
            id(offer): entry["job"]
            for offer, entry in zip(self._offers, self._future.result(), strict=True)
        }
        return [{**entry, "job": found.get(id(entry["job"]), entry["job"])} for entry in results]

    def close(self) -> None:
        self._stop.set()
        self._executor.shutdown(wait=False, cancel_futures=True)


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


def _search_plan_for(
    user_id: int | None, target_title: str, countries: list[str] | tuple[str, ...] = ()
) -> dict[str, Any]:
    """Search plan of this title, reused from an earlier analysis when possible."""
    languages = offer_languages(countries)
    if languages:
        key = ai_cache_key("plan_v2", target_title, json.dumps(languages, ensure_ascii=False))
    else:
        key = ai_cache_key("plan_v1", target_title)
    stored = load_ai_answers(user_id, [key]).get(key)
    if stored:
        return stored
    plan = (
        cached_build_job_search_plan(target_title, languages)
        if languages
        else cached_build_job_search_plan(target_title)
    )
    if plan.get("variantes"):  # without variants the AI did not answer
        save_ai_answers(user_id, {key: plan})
    return plan


def stored_criteria(user_id: int | None, cv_text: str) -> dict[str, Any]:
    """Candidate profile the AI already read from this CV text, or nothing."""
    key = ai_cache_key("criteria_v1", cv_text)
    return load_ai_answers(user_id, [key]).get(key) or {}


def _criteria_for(user_id: int | None, cv_text: str) -> dict[str, Any]:
    """Candidate profile read from the CV, reused while the CV text is unchanged."""
    stored = stored_criteria(user_id, cv_text)
    if stored:
        return stored
    criteria = cached_extract_criteria(cv_text)
    if not criteria.get("_heuristic"):
        save_ai_answers(user_id, {ai_cache_key("criteria_v1", cv_text): criteria})
    return criteria


def add_profile_skills(criteria: dict[str, Any], user_profile: dict[str, Any]) -> None:
    """Skills typed in the profile count like those of the CV."""
    extra = [
        item.strip()
        for item in re.split(r"[,;\n]", str(user_profile.get("skills_text") or ""))
        if item.strip()
    ]
    if extra:
        current = [str(item) for item in (criteria.get("competences_techniques") or [])]
        criteria["competences_techniques"] = list(dict.fromkeys(current + extra))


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
    live: LiveResults | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Run the CV analysis pipeline and report progress through callbacks.

    ``live`` shows the offers to the candidate before the AI has rated them all.
    """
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
    user_id = user_profile.get("id")

    with ThreadPoolExecutor(max_workers=1) as executor:
        # The plan only needs the target title: write it while the CV is read.
        plan_future = executor.submit(
            contextvars.copy_context().run,
            _search_plan_for,
            user_id,
            target_title,
            profile_countries(user_profile),
        )
        if cv_text_override:
            cv_text, method = cv_text_override, extraction_method_override
        else:
            with _cv_readings:
                cv_text, method = extract_cv_text(pdf_bytes or b"")
        _report_progress(progress, 14, t("analysis.progress.extract"))
        criteria = _criteria_for(user_id, cv_text)
        search_plan = plan_future.result()

    _report_progress(progress, 18, t("analysis.progress.extract"))
    add_profile_skills(criteria, user_profile)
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
    set_aside = live.set_aside() if live else offers_set_aside(int(user_id)) if user_id else None
    reporter = _job_search._active_search_progress.set(progress)
    skipped = _job_search._offers_not_counted.set(set_aside)
    try:
        with _searches:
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
                target_count=max(pool_size, OFFER_SEARCH_TARGET),
                local_titles=tuple(sorted((search_plan.get("locaux") or {}).items())),
            )
    finally:
        _job_search._active_search_progress.reset(reporter)
        _job_search._offers_not_counted.reset(skipped)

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
    if user_id and jobs:
        handled = SeenOffers(int(user_id), HANDLED_STATUSES)
        jobs = [job for job in jobs if job not in handled]
        if not jobs:
            # First, because the interface shows the first warning of a run without result.
            notices.insert(0, {"level": "warning", "text": t("pipeline.all_handled")})
            return None, notices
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
                    contract=" / ".join(wanted_contracts(user_profile)),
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
        "job_provider": job_provider,
        "matching_top": top_n,
        "matching_pool": pool_size,
    }

    def _on_candidates(candidates: list[dict[str, Any]]) -> None:
        emails.start(candidates)
        if live:
            live.show(analysis, candidates)

    emails = RecruiterEmailLookup(displayed=top_n)
    try:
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
            on_candidates=_on_candidates,
            on_scores=live.rate if live else None,
            set_aside=set_aside,
        )
        results = cap_results_to_requested_best(results, top_n=top_n)

        _report_progress(progress, 96, t("analysis.progress.recruiter_emails"))
        results = emails.finish(results)
    finally:
        emails.close()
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

    analysis["results"] = results
    _report_progress(progress, 100, t("analysis.progress.done"))
    return analysis, notices

