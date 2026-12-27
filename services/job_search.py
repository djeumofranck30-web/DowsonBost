"""Job search across providers (Adzuna, SerpAPI, Jooble, WTTJ, career sites, freelance).

Extracted from ``app.py``; ``app`` re-exports these names for compatibility.
"""

from __future__ import annotations

from services.runtime import cache_data

import json
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, as_completed, wait
from contextvars import ContextVar
from typing import Any, Callable
import requests
from job_filters import (
    search_contracts,
    wanted_contracts,
    SEARCH_PHASE_TITLE,
    SEARCH_PHASE_SIMILAR,
    SEARCH_PHASE_SKILLS,
    SEARCH_PHASE_CAREER,
    SEARCH_PHASE_FREELANCE,
    apply_strict_job_filters,
    build_country_search_locations,
    enrich_search_query,
    job_matches_publication_age,
    normalize_job_max_age_days,
    ordered_search_phases,
    tag_jobs_search_phase,
)
from freelance_platforms import (
    is_freelance_mode,
    platforms_for_countries,
)
from i18n import (
    t,
)
from world_geo import (
    format_countries_summary,
    merge_profile_geo,
    profile_countries,
    profile_primary_country,
)
from config import (
    get_secret,
)
from services import offer_store
from constants import (
    CACHE_TTL_SECONDS,
    SEARCH_ENGINE_PATIENCE_SEC,
    SEARCH_LATE_ENGINES_WAIT_SEC,
    SEARCH_LOCATION_MAX_WORKERS,
    SEARCH_PROVIDER_MAX_WORKERS,
)
import public_job_services
from france_travail import (
    CONTRACT_CODES as FRANCE_TRAVAIL_CONTRACTS,
    MAX_OFFERS as FRANCE_TRAVAIL_MAX_OFFERS,
    departments_for,
    search_key,
    search_offers,
    search_words,
)
from job_providers import (
    JOB_PROVIDER_ALL,
    JOB_PROVIDER_CAREER_SITES,
    JOB_PROVIDER_GLASSDOOR,
    JOB_PROVIDER_HELLOWORK,
    JOB_PROVIDER_INDEED,
    JOB_PROVIDER_JOBTEASER,
    JOB_PROVIDER_JOOBLE,
    JOB_PROVIDER_LINKEDIN,
    JOB_PROVIDER_MONSTER,
    JOB_PROVIDER_OPTIONCARRIERE,
    JOB_PROVIDER_SERPAPI,
    JOB_PROVIDER_TALENT,
    JOB_PROVIDER_FRANCE_TRAVAIL,
    JOB_PROVIDER_FREELANCE,
    JOB_PROVIDER_PUBLIC_SERVICES,
    JOB_PROVIDER_WTTJ,
    configured_providers,
    country_code,
    encode_job_providers,
    engine_covers_country,
    has_official_france_travail,
    provider_uses_serpapi,
    reset_serpapi_quota_state,
    selected_job_providers,
    serpapi_quota_exhausted,
    uses_provider_fusion,
    merge_career_site_results,
    merge_job_lists,
    normalize_careerjet_referer,
    provider_secrets_from_getter,
    resolve_careerjet_user_ip,
    search_jobs_career_sites,
    search_jobs_france_travail,
    search_jobs_freelance_com,
    try_search_freelance_platforms,
    search_jobs_glassdoor_serpapi,
    search_jobs_hellowork,
    search_jobs_indeed_serpapi,
    search_jobs_jobteaser,
    search_jobs_jooble,
    search_jobs_linkedin_serpapi,
    search_jobs_monster,
    search_jobs_optioncarriere,
    search_jobs_serpapi_google_jobs,
    search_jobs_talent,
    search_jobs_wttj,
)


def resolve_careerjet_referer(configured: str) -> str:
    """Referer header required by Careerjet — auto-detect deployed app URL when possible."""
    cleaned = normalize_careerjet_referer(configured)
    if cleaned not in ("https://localhost/", "http://localhost/"):
        return cleaned
    try:
        from config import get_secret

        app_url = get_secret("APP_BASE_URL", "")
        if app_url:
            return normalize_careerjet_referer(app_url.rstrip("/") + "/")
    except Exception:  # noqa: BLE001
        pass
    return cleaned


# Per thread: several analyses run at the same time in the worker.
_active_search_progress: ContextVar[ProgressReporter | None] = ContextVar(
    "active_search_progress", default=None
)
# Whether the candidate has already seen an offer (persistence.offers_set_aside).
_offers_not_counted: ContextVar[Callable[[dict[str, Any]], bool] | None] = ContextVar(
    "offers_not_counted", default=None
)


@cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def cached_search_jobs(
    provider: str,
    query: str,
    country: str,
    profile_json: str,
    metier: str = "",
    contract_type: str = "",
    alternate_queries: tuple[str, ...] = (),
    refresh_key: str = "",
    skill_queries: tuple[str, ...] = (),
    target_count: int = 0,
    local_titles: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    # refresh_key is unused in the body: the cache includes it in the key
    # so each analysis launch can refetch instead of reusing the 24 h snapshot.
    _ = refresh_key
    profile = json.loads(profile_json)
    contracts = search_contracts(profile)
    if len(contracts) > 1 or contracts == [""]:
        contract_type = contracts[0]
    boosted_query = enrich_search_query(query, profile, contract_type)
    boosted_metier = enrich_search_query(metier, profile, contract_type)
    boosted_alts = tuple(
        enrich_search_query(item, profile, contract_type) for item in alternate_queries
    )
    boosted_skills = tuple(
        enrich_search_query(item, profile, contract_type) for item in skill_queries
    )
    return search_jobs_for_profile(
        provider,
        boosted_query,
        country,
        profile,
        boosted_metier,
        contract_type,
        list(boosted_alts),
        skill_queries=list(boosted_skills),
        target_count=target_count,
        progress=_active_search_progress.get(),
        local_titles=dict(local_titles),
        other_searches=[(enrich_search_query(query, profile, name), name) for name in contracts[1:]],
    )


# ---------------------------------------------------------------------------
# Job search — Adzuna, Welcome to the Jungle & SerpApi
# ---------------------------------------------------------------------------


def test_adzuna_connection() -> tuple[bool, str]:
    """Verify Adzuna credentials with a minimal search request."""
    app_id = get_secret("ADZUNA_APP_ID")
    app_key = get_secret("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        return False, "ADZUNA_APP_ID ou ADZUNA_APP_KEY manquant."

    url = "https://api.adzuna.com/v1/api/jobs/fr/search/1"
    params = {
        "app_id": app_id,
        "app_key": app_key,
        "what": "developer",
        "results_per_page": 1,
    }

    try:
        response = requests.get(
            url,
            params=params,
            headers={"Accept": "application/json"},
            timeout=30,
        )
        if response.ok:
            count = response.json().get("count", 0)
            return True, f"OK — {count} offre(s) trouvée(s) en France (app_id `{app_id[:4]}…`)."

        detail = response.text.strip()
        if response.status_code == 401 and "AUTH_FAIL" in detail:
            return (
                False,
                f"AUTH_FAIL — app_id `{app_id[:4]}…`, clé ({len(app_key)} car.) refusée par Adzuna.",
            )
        return False, f"HTTP {response.status_code} — {detail[:200]}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def search_jobs_with_fallback(
    provider: str,
    query: str,
    location: str,
    country: str,
    metier: str = "",
    contract_type: str = "",
    alternate_queries: list[str] | None = None,
    max_age_days: int = 0,
) -> dict[str, Any]:
    """Search jobs by métier — location-first when a zone is provided."""
    if uses_provider_fusion(provider):
        return _search_all_providers_with_fallback(
            query,
            location,
            country,
            metier,
            contract_type,
            alternate_queries,
            max_age_days=max_age_days,
            providers=selected_job_providers(provider),
        )

    attempts: list[tuple[str, str, str]] = []
    q = query.strip()
    loc = location.strip()
    m = metier.strip()

    if loc:
        if q:
            attempts.append((q, loc, f"Poste visé · {loc}"))
        if m and m.lower() != q.lower():
            attempts.append((m, loc, f"Métier · {loc}"))
        for alt in alternate_queries or []:
            alt_text = alt.strip()
            if not alt_text:
                continue
            if alt_text.lower() in {q.lower(), m.lower()}:
                continue
            attempts.append((alt_text, loc, f"Poste similaire · {loc}"))
        short = " ".join((q or m).split()[:2])
        if short and short.lower() != (q or m).lower():
            attempts.append((short, loc, f"Requête élargie · {loc}"))

    if q:
        attempts.append((q, "", "Recherche nationale (secours)"))
    if m and m.lower() != q.lower():
        attempts.append((m, "", "Métier seul (secours)"))
    short = " ".join((q or m).split()[:2])
    if short and short.lower() != (q or m).lower():
        attempts.append((short, "", "Requête élargie (secours)"))

    seen: set[tuple[str, str]] = set()
    for q_try, loc_try, label in attempts:
        key = (q_try.lower(), loc_try.lower())
        if not q_try or key in seen:
            continue
        seen.add(key)
        try:
            jobs = search_jobs(
                provider, q_try, loc_try, country, contract_type, max_age_days=max_age_days
            )
        except (RuntimeError, requests.RequestException):
            continue
        if jobs:
            return {
                "jobs": jobs,
                "strategy": label,
                "query_used": q_try,
                "location_used": loc_try or f"(tout {country or 'France'})",
                "providers_used": [provider],
            }

    return {
        "jobs": [],
        "strategy": "aucune",
        "query_used": q or m or "(vide)",
        "location_used": loc or f"(tout {country or 'France'})",
        "attempts": len(seen),
        "providers_used": [provider],
    }


class LateEngines:
    """Engines a query stopped waiting for. The search collects their offers when they come.

    Without it, every query lasts as long as the slowest engine.
    """

    def __init__(self) -> None:
        self.phase = ""
        self._lock = threading.Lock()
        self._running: dict[Future[Any], tuple[str, str]] = {}

    def add(self, futures: dict[Future[Any], str]) -> None:
        with self._lock:
            for future, engine in futures.items():
                self._running[future] = (engine, self.phase)

    def busy(self) -> set[str]:
        """Engines with so many late requests that one more would only wait behind them."""
        with self._lock:
            names = [engine for future, (engine, _p) in self._running.items() if not future.done()]
        return {name for name in names if names.count(name) >= SEARCH_LOCATION_MAX_WORKERS}

    def collect(self, timeout: float) -> list[tuple[str, str, list[dict[str, Any]]]] | None:
        """(engine, phase, offers) that arrived, or None once nothing more can be expected."""
        with self._lock:
            futures = list(self._running)
        done = wait(futures, timeout=max(0.0, timeout), return_when=FIRST_COMPLETED).done
        if not done:
            return None
        batches = []
        for future in done:
            with self._lock:
                engine, phase = self._running.pop(future)
            try:
                _engine, jobs = future.result()
            except Exception:  # noqa: BLE001 — one engine must not fail the search
                continue
            if jobs:
                batches.append((engine, phase, jobs))
        return batches


def _search_jobs_at_profile_location(
    provider: str,
    query: str,
    loc: str,
    country: str,
    metier: str,
    contract_type: str,
    alternate_queries: list[str] | None,
    max_age_days: int,
    late: LateEngines | None = None,
) -> dict[str, Any]:
    """Run one provider search for a single profile zone."""
    if uses_provider_fusion(provider):
        return _search_all_providers_with_fallback(
            query,
            loc,
            country,
            metier,
            contract_type,
            alternate_queries,
            max_age_days=max_age_days,
            providers=selected_job_providers(provider),
            late=late,
        )
    return search_jobs_with_fallback(
        provider,
        query,
        loc,
        country,
        metier,
        contract_type,
        alternate_queries,
        max_age_days=max_age_days,
    )


def _search_jobs_at_country_locations(
    provider: str,
    query: str,
    country: str,
    profile_locations: list[str],
    metier: str,
    contract_type: str,
    alternate_queries: list[str] | None,
    max_age_days: int,
    late: LateEngines | None = None,
) -> dict[str, Any]:
    """Run provider search for one country across its profile location hints."""
    merged: list[dict[str, Any]] = []
    providers_used: list[str] = []
    strategies: list[str] = []
    query_used = query
    location_iter = profile_locations or [""]
    if provider == JOB_PROVIDER_CAREER_SITES:
        # One Google search covers many companies; do not multiply SerpApi calls per city.
        location_iter = [location_iter[0]]

    worker_count = min(SEARCH_LOCATION_MAX_WORKERS, len(location_iter))
    if worker_count > 1:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [
                executor.submit(
                    _search_jobs_at_profile_location,
                    provider,
                    query,
                    loc,
                    country,
                    metier,
                    contract_type,
                    alternate_queries,
                    max_age_days,
                    late,
                )
                for loc in location_iter
            ]
            for future in as_completed(futures):
                try:
                    result = future.result()
                except (RuntimeError, requests.RequestException):
                    continue
                if result.get("jobs"):
                    merged = merge_job_lists([merged, result["jobs"]])
                    query_used = result.get("query_used") or query_used
                    providers_used.extend(result.get("providers_used") or [])
                    if result.get("strategy"):
                        strategies.append(str(result["strategy"]))
    else:
        for loc in location_iter:
            result = _search_jobs_at_profile_location(
                provider,
                query,
                loc,
                country,
                metier,
                contract_type,
                alternate_queries,
                max_age_days,
                late,
            )
            if result.get("jobs"):
                merged = merge_job_lists([merged, result["jobs"]])
                query_used = result.get("query_used") or query_used
                providers_used.extend(result.get("providers_used") or [])
                if result.get("strategy"):
                    strategies.append(str(result["strategy"]))

    return {
        "jobs": merged,
        "strategy": strategies[0] if len(strategies) == 1 else "",
        "query_used": query_used,
        "providers_used": providers_used,
    }


def _keep_jobs_within_profile_age(
    jobs: list[dict[str, Any]],
    max_age_days: int,
) -> list[dict[str, Any]]:
    """Drop listings older than the profile publication window (unknown dates stay)."""
    if not jobs:
        return []
    window = normalize_job_max_age_days(max_age_days)
    if window <= 0:
        return list(jobs)
    return [job for job in jobs if job_matches_publication_age(job, window)]


def _profile_match_count(jobs: list[dict[str, Any]], profile: dict[str, Any]) -> int:
    """How many offers still match zone / contract / date / level after filters.

    Offers that the candidate has already seen do not count: the search goes on until
    it has enough new ones.
    """
    kept, _stats = apply_strict_job_filters(list(jobs or []), profile, min_keep=0)
    set_aside = _offers_not_counted.get()
    return sum(1 for job in kept if not set_aside(job)) if set_aside else len(kept)


def _with_company_career_sites(
    result: dict[str, Any],
    *,
    query: str,
    metier: str,
    locations: list[str],
    countries: list[str],
    country: str,
    provider: str,
    limit: int = 80,
    profile: dict[str, Any] | None = None,
    set_aside: Callable[[dict[str, Any]], bool] | None = None,
) -> dict[str, Any]:
    """Always mix company career-site openings into an analysis search."""
    secrets = provider_secrets_from_getter(get_secret)
    loc = ", ".join(item for item in (locations or [])[:2] if item)
    wanted = [item for item in (countries or []) if str(item).strip()] or [
        country or "France"
    ]
    return merge_career_site_results(
        result,
        query=query,
        metier=metier,
        location=loc,
        country=wanted[0],
        countries=wanted,
        provider=provider,
        api_key=secrets.get("serpapi_api_key") or "",
        limit=max(80, int(limit or 80)),
        accept=(lambda job: _profile_match_count([job], profile) > 0) if profile else None,
        set_aside=set_aside,
    )


def _with_freelance_platforms(
    result: dict[str, Any],
    *,
    query: str,
    locations: list[str],
    countries: list[str],
    country: str,
    limit: int = 80,
) -> dict[str, Any]:
    """Search country freelance marketplaces and merge them first."""
    secrets = provider_secrets_from_getter(get_secret)
    loc = ", ".join(item for item in (locations or [])[:2] if item)
    wanted = [item for item in (countries or []) if str(item).strip()] or [
        country or "France"
    ]
    extra = try_search_freelance_platforms(
        query,
        loc,
        wanted[0],
        secrets.get("serpapi_api_key") or "",
        countries=wanted,
        limit=max(80, int(limit or 80)),
    )
    extra = tag_jobs_search_phase(extra, SEARCH_PHASE_FREELANCE)
    merged = dict(result)
    if extra:
        merged["jobs"] = merge_job_lists([extra, list(result.get("jobs") or [])])
        used = list(result.get("providers_used") or [])
        used.append("freelance_platforms")
        merged["providers_used"] = list(dict.fromkeys(used))
        names = ", ".join(name for name, _host in platforms_for_countries(wanted)[:4])
        merged["strategy"] = (
            f"Plateformes freelance ({names}) — missions du pays sélectionné"
        )
    return merged


def search_jobs_for_profile(
    provider: str,
    query: str,
    country: str,
    profile: dict[str, Any],
    metier: str = "",
    contract_type: str = "",
    alternate_queries: list[str] | None = None,
    skill_queries: list[str] | None = None,
    target_count: int = 0,
    progress: ProgressReporter | None = None,
    local_titles: dict[str, str] | None = None,
    other_searches: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Search title first, then similar titles, then CV skills/missions, and merge.

    ``other_searches``: (title, contract) for each other contract accepted, always asked for:
    the offers of the first contract alone could already be enough.

    ``local_titles``: country -> title in its language, asked there before the title of the profile.
    """
    reset_serpapi_quota_state()
    max_age_days = normalize_job_max_age_days(profile.get("job_max_age_days"))
    countries = profile_countries(profile) or [country or "France"]
    geo_map = merge_profile_geo(profile)
    per_country_max = max(3, 24 // max(1, len(countries)))
    target = int(target_count) if target_count else 80
    phases = ordered_search_phases(
        query,
        similar=list(alternate_queries or []),
        skill_queries=list(skill_queries or []),
        metier=metier,
    )

    merged: list[dict[str, Any]] = []
    providers_used: list[str] = []
    strategies: list[str] = []
    query_used = query
    all_locations: list[str] = []
    country_locations_map: dict[str, list[str]] = {}
    for search_country in countries:
        locs = build_country_search_locations(
            search_country,
            geo_map.get(search_country, {}),
            max_locations=per_country_max,
        )
        country_locations_map[search_country] = locs
        all_locations.extend(locs)

    include_career = not is_freelance_mode(profile)
    if is_freelance_mode(profile):
        _report_progress(progress, 24, t("analysis.progress.freelance_platforms"))
    else:
        _report_progress(progress, 24, t("analysis.progress.career_sites"))
    board_keys = selected_job_providers(
        provider,
        available=configured_providers(secrets=provider_secrets_from_getter(get_secret)),
        include_career=False,
    )
    board_provider = encode_job_providers(board_keys) if board_keys else ""

    title_for_sites = (query or metier).strip()
    career_limit = max(80, int(target))

    def _site_seed() -> dict[str, Any]:
        return {
            "jobs": [],
            "providers_used": [],
            "query_used": title_for_sites,
        }

    enough = max(1, int(target))
    site_executor = ThreadPoolExecutor(max_workers=2)
    freelance_future = None
    career_future = None
    try:
        if "Freelance" in wanted_contracts(profile):
            freelance_future = site_executor.submit(
                _with_freelance_platforms,
                _site_seed(),
                query=title_for_sites,
                locations=all_locations,
                countries=countries,
                country=country,
                limit=career_limit,
            )
        if include_career:
            career_future = site_executor.submit(
                _with_company_career_sites,
                _site_seed(),
                query=title_for_sites,
                metier=metier or title_for_sites,
                locations=all_locations,
                countries=countries,
                country=country,
                provider="",
                limit=career_limit,
                profile=profile,
                set_aside=_offers_not_counted.get(),
            )

        matching = 0
        late = LateEngines()

        def _add_late_offers(max_wait: float) -> None:
            """Offers of the engines that answered since; waits only while some are missing."""
            nonlocal merged, matching
            deadline = time.monotonic() + max_wait
            while True:
                remaining = deadline - time.monotonic() if matching < enough else 0.0
                batches = late.collect(remaining)
                if batches is None:
                    return
                for engine, phase, jobs in batches:
                    kept = _keep_jobs_within_profile_age(jobs, max_age_days)
                    merged = merge_job_lists([merged, tag_jobs_search_phase(kept, phase)])
                    providers_used.append(engine)
                matching = _profile_match_count(merged, profile)

        if board_provider:
            for phase_name, queries in phases:
                if matching >= enough:
                    break
                phase_pct = {
                    SEARCH_PHASE_TITLE: 28,
                    SEARCH_PHASE_SIMILAR: 36,
                    SEARCH_PHASE_SKILLS: 42,
                }.get(phase_name, 32)
                late.phase = phase_name
                _report_progress(
                    progress,
                    phase_pct,
                    t(
                        "analysis.progress.search_phase",
                        phase=phase_name,
                        query=queries[0] if queries else query,
                    ),
                )
                searches = [(q_try, name, contract_type) for q_try in queries for name in countries]
                if phase_name == SEARCH_PHASE_TITLE:
                    local = [
                        (local_titles[name], name, contract_type) for name in countries if name in (local_titles or {})
                    ]
                    others = [(title, name, contract) for title, contract in other_searches or [] for name in countries]
                    searches = [*local, *(search for search in searches if search not in local), *others]
                for q_try, search_country, contract in searches:
                    if matching >= enough and contract == contract_type:
                        continue
                    country_locations = country_locations_map.get(search_country) or [""]
                    result = _search_jobs_at_country_locations(
                        board_provider,
                        q_try,
                        search_country,
                        country_locations,
                        q_try,
                        contract,
                        None,
                        max_age_days,
                        late=late,
                    )
                    batch = tag_jobs_search_phase(
                        _keep_jobs_within_profile_age(
                            result.get("jobs") or [],
                            max_age_days,
                        ),
                        phase_name,
                    )
                    if batch:
                        merged = merge_job_lists([merged, batch])
                        matching = _profile_match_count(merged, profile)
                        query_used = result.get("query_used") or q_try or query_used
                        providers_used.extend(result.get("providers_used") or [])
                        strategies.append(f"{phase_name}:{q_try}")
                    _add_late_offers(0)
            _add_late_offers(SEARCH_LATE_ENGINES_WAIT_SEC)
    finally:
        site_executor.shutdown(wait=True)

    if freelance_future is not None:
        try:
            freelance_seed = freelance_future.result()
        except Exception:  # noqa: BLE001 — career/freelance must not fail boards
            freelance_seed = {}
        freelance_jobs = tag_jobs_search_phase(
            _keep_jobs_within_profile_age(
                list(freelance_seed.get("jobs") or []),
                max_age_days,
            ),
            SEARCH_PHASE_FREELANCE,
        )
        if freelance_jobs:
            merged = merge_job_lists([freelance_jobs, merged])
            providers_used = list(freelance_seed.get("providers_used") or []) + providers_used
            query_used = str(freelance_seed.get("query_used") or query_used)
            strategies.append("freelance:platforms")

    if career_future is not None:
        try:
            career_seed = career_future.result()
        except Exception:  # noqa: BLE001
            career_seed = {}
        career_jobs = tag_jobs_search_phase(
            _keep_jobs_within_profile_age(
                list(career_seed.get("jobs") or []),
                max_age_days,
            ),
            SEARCH_PHASE_CAREER,
        )
        if career_jobs:
            merged = merge_job_lists([career_jobs, merged])
            providers_used = list(career_seed.get("providers_used") or []) + providers_used
            query_used = str(career_seed.get("query_used") or query_used)
            strategies.append("career:sites")

    if merged:
        location_label = ", ".join(all_locations[:4])
        if len(all_locations) > 4:
            location_label += "…"
        countries_label = format_countries_summary(profile)
        if is_freelance_mode(profile):
            names = ", ".join(
                name for name, _host in platforms_for_countries(countries)[:4]
            )
            strategy = (
                f"Plateformes freelance ({names}) et job boards en parallèle "
                "avec les mots-clés mission / contract / consultant"
            )
        else:
            strategy = (
                "Sites carrière des entreprises et job boards en parallèle "
                "(titre, similaires, compétences/missions)"
            )
        if len(countries) > 1:
            strategy = f"{countries_label} — {strategy}"
        payload = {
            "jobs": merged,
            "strategy": strategy,
            "query_used": query_used,
            "location_used": location_label,
            "providers_used": list(dict.fromkeys(providers_used)),
            "profile_locations": all_locations,
            "search_phases": [name for name, _ in phases],
        }
        return payload

    fallback_country = profile_primary_country(profile) or country or "France"
    fallback = search_jobs_with_fallback(
        board_provider or provider,
        query,
        "",
        fallback_country,
        metier,
        contract_type,
        alternate_queries,
        max_age_days=max_age_days,
    )
    fallback["jobs"] = tag_jobs_search_phase(fallback.get("jobs") or [], "title")
    fallback["profile_locations"] = all_locations
    return fallback


def _search_all_providers_with_fallback(
    query: str,
    location: str,
    country: str,
    metier: str = "",
    contract_type: str = "",
    alternate_queries: list[str] | None = None,
    max_age_days: int = 0,
    providers: list[str] | None = None,
    late: LateEngines | None = None,
) -> dict[str, Any]:
    """Query the selected providers and merge unique results.

    With ``late``, engines still running shortly after the first offers are handed
    over to it instead of being waited for.
    """
    secrets = provider_secrets_from_getter(get_secret)
    available = configured_providers(secrets=secrets)
    allowed = set(available) | {JOB_PROVIDER_CAREER_SITES, JOB_PROVIDER_WTTJ}
    query_list = [key for key in (providers or []) if key in allowed]
    if not query_list:
        query_list = selected_job_providers(JOB_PROVIDER_ALL, available=available)
    if not query_list:
        return {
            "jobs": [],
            "strategy": "aucune",
            "query_used": query or metier or "(vide)",
            "location_used": f"(tout {country or 'France'})",
            "providers_used": [],
        }

    q = query.strip() or metier.strip()
    queries: list[str] = []
    for candidate in [q, metier.strip(), *(alternate_queries or [])]:
        text = candidate.strip()
        if text and text.lower() not in {x.lower() for x in queries}:
            queries.append(text)
    if not queries:
        queries = [""]

    for q_try in queries:
        merged: list[dict[str, Any]] = []
        used: list[str] = []
        loc = location.strip()

        def _query_engine(engine: str) -> tuple[str, list[dict[str, Any]]]:
            batch = search_jobs(
                engine,
                q_try,
                loc,
                country,
                contract_type,
                max_age_days=max_age_days,
            )
            return engine, batch or []

        def _collect(engines: list[str]) -> None:
            nonlocal merged
            if not engines:
                return
            worker_count = min(SEARCH_PROVIDER_MAX_WORKERS, max(1, len(engines)))
            if worker_count > 1 and len(engines) > 1:
                executor = ThreadPoolExecutor(max_workers=worker_count)
                try:
                    running = {
                        executor.submit(_query_engine, engine): engine for engine in engines
                    }
                    deadline = time.monotonic() + SEARCH_ENGINE_PATIENCE_SEC
                    while running:
                        timeout = (
                            max(0.0, deadline - time.monotonic())
                            if late is not None and merged
                            else None
                        )
                        done = wait(running, timeout=timeout, return_when=FIRST_COMPLETED).done
                        if not done:
                            late.add(running)
                            break
                        for future in done:
                            del running[future]
                            try:
                                engine, batch = future.result()
                            except (RuntimeError, requests.RequestException):
                                continue
                            if batch:
                                used.append(engine)
                                merged = merge_job_lists([merged, batch])
                finally:
                    executor.shutdown(wait=late is None)
            else:
                for engine in engines:
                    try:
                        engine, batch = _query_engine(engine)
                    except (RuntimeError, requests.RequestException):
                        continue
                    if batch:
                        used.append(engine)
                        merged = merge_job_lists([merged, batch])

        engines = list(query_list)
        if serpapi_quota_exhausted():
            free = {JOB_PROVIDER_FRANCE_TRAVAIL} if has_official_france_travail(secrets) else set()
            engines = [key for key in engines if key in free or not provider_uses_serpapi(key)]
        if late is not None:
            busy = late.busy()
            engines = [key for key in engines if key not in busy]
        _collect(engines)
        if merged:
            return {
                "jobs": merged,
                "strategy": "Fusion multi-moteurs",
                "query_used": q_try,
                "location_used": loc or f"(tout {country or 'France'})",
                "providers_used": used,
            }

    return {
        "jobs": [],
        "strategy": "aucune",
        "query_used": q or metier or "(vide)",
        "location_used": f"(tout {country or 'France'})",
        "providers_used": query_list,
    }


def search_jobs_adzuna(
    query: str,
    location: str,
    country_code: str,
    results_per_page: int = 50,
    max_pages: int = 3,
    max_days_old: int = 0,
) -> list[dict[str, Any]]:
    """Search jobs via Adzuna REST API (multi-page when searching country-wide)."""
    app_id = get_secret("ADZUNA_APP_ID")
    app_key = get_secret("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        raise RuntimeError(
            "Clés Adzuna manquantes. Configurez ADZUNA_APP_ID et ADZUNA_APP_KEY."
        )

    pages = max_pages if not location.strip() else 1
    jobs: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for page in range(1, pages + 1):
        url = f"https://api.adzuna.com/v1/api/jobs/{country_code}/search/{page}"
        params: dict[str, Any] = {
            "app_id": app_id,
            "app_key": app_key,
            "results_per_page": results_per_page,
            "what": query,
        }
        if location.strip():
            params["where"] = location.strip()
        if max_days_old and max_days_old > 0:
            params["max_days_old"] = max_days_old

        response = requests.get(
            url,
            params=params,
            headers={"Accept": "application/json"},
            timeout=30,
        )

        if not response.ok:
            detail = response.text.strip() or "(réponse vide — relancez les conteneurs après changement de `.env`)"
            raise requests.HTTPError(
                f"Adzuna {response.status_code}: {detail}",
                response=response,
            )

        data = response.json()
        results = data.get("results", [])
        if not results:
            break

        for item in results:
            job_url = item.get("redirect_url", "")
            if job_url and job_url in seen_urls:
                continue
            if job_url:
                seen_urls.add(job_url)
            jobs.append(
                {
                    "title": item.get("title", "N/A"),
                    "company": item.get("company", {}).get("display_name", "N/A"),
                    "location": item.get("location", {}).get("display_name", "N/A"),
                    "description": item.get("description", ""),
                    "url": job_url,
                    "contract_type": item.get("contract_type", ""),
                    "source": "Adzuna",
                    "published_at": item.get("created", ""),
                }
            )

        if len(results) < results_per_page:
            break

    return jobs


def search_jobs_serpapi(query: str, location: str, country: str = "France") -> list[dict[str, Any]]:
    """Search jobs via SerpApi Google Jobs engine."""
    api_key = get_secret("SERPAPI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "Clé SerpApi manquante. Configurez SERPAPI_API_KEY."
        )
    serp_location = f"{location}, {country}" if location else country
    return search_jobs_serpapi_google_jobs(query, serp_location, country, api_key)


def search_jobs(
    provider: str,
    query: str,
    location: str,
    country: str,
    contract_type: str = "",
    max_age_days: int = 0,
) -> list[dict[str, Any]]:
    """Dispatch job search to the selected provider."""
    if not engine_covers_country(provider, country):
        return []
    secrets = provider_secrets_from_getter(get_secret)

    def _finish(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return _keep_jobs_within_profile_age(found, max_age_days)

    if provider == JOB_PROVIDER_WTTJ:
        return _finish(
            search_jobs_wttj(
                query,
                contract_type=contract_type,
                location=location,
                country=country,
            )
        )

    if provider == JOB_PROVIDER_JOOBLE:
        if not secrets["jooble_api_key"]:
            raise RuntimeError(
                "Clé Jooble manquante. Configurez JOOBLE_API_KEY (fr.jooble.org/api/about)."
            )
        return _finish(
            search_jobs_jooble(
            query, location, country, secrets["jooble_api_key"]
        )
        )

    if provider == JOB_PROVIDER_OPTIONCARRIERE:
        if not secrets["careerjet_api_key"]:
            raise RuntimeError(
                "Clé Careerjet manquante. Configurez CAREERJET_API_KEY "
                "(optioncarriere.com/partners/api)."
            )
        return _finish(
            search_jobs_optioncarriere(
            query,
            location,
            country,
            secrets["careerjet_api_key"],
            user_ip=resolve_careerjet_user_ip(secrets["careerjet_user_ip"]),
            referer=resolve_careerjet_referer(secrets["careerjet_referer"]),
            contract_type=contract_type,
        )
        )

    if provider == JOB_PROVIDER_JOBTEASER:
        if not secrets["apify_api_token"]:
            raise RuntimeError(
                "Token Apify manquant. Configurez APIFY_API_TOKEN pour JobTeaser."
            )
        return _finish(
            search_jobs_jobteaser(
            query, location, contract_type, secrets["apify_api_token"]
        )
        )

    serp_key = secrets["serpapi_api_key"]
    apify_token = secrets["apify_api_token"]

    if provider == JOB_PROVIDER_HELLOWORK:
        if not apify_token and not serp_key:
            raise RuntimeError(
                "HelloWork requiert APIFY_API_TOKEN et/ou SERPAPI_API_KEY."
            )
        return _finish(
            search_jobs_hellowork(
            query,
            location,
            contract_type,
            apify_token,
            serpapi_key=serp_key,
        )
        )

    if provider == JOB_PROVIDER_MONSTER:
        if not apify_token and not serp_key:
            raise RuntimeError(
                "Monster requiert APIFY_API_TOKEN et/ou SERPAPI_API_KEY."
            )
        return _finish(
            search_jobs_monster(
            query,
            location,
            country,
            apify_token,
            serpapi_key=serp_key,
            contract_type=contract_type,
        )
        )

    if provider == JOB_PROVIDER_TALENT:
        if not apify_token and not serp_key:
            raise RuntimeError(
                "Talent.com requiert APIFY_API_TOKEN et/ou SERPAPI_API_KEY."
            )
        return _finish(
            search_jobs_talent(
            query,
            location,
            country,
            apify_token,
            serpapi_key=serp_key,
        )
        )

    if provider == JOB_PROVIDER_INDEED:
        if not serp_key:
            raise RuntimeError("SERPAPI_API_KEY requise pour Indeed.")
        return _finish(
            search_jobs_indeed_serpapi(query, location, country, serp_key)
        )

    if provider == JOB_PROVIDER_LINKEDIN:
        if not serp_key:
            raise RuntimeError("SERPAPI_API_KEY requise pour LinkedIn Jobs.")
        return _finish(
            search_jobs_linkedin_serpapi(query, location, country, serp_key)
        )

    if provider == JOB_PROVIDER_GLASSDOOR:
        if not serp_key:
            raise RuntimeError("SERPAPI_API_KEY requise pour Glassdoor.")
        return _finish(
            search_jobs_glassdoor_serpapi(query, location, country, serp_key)
        )

    if provider == JOB_PROVIDER_CAREER_SITES:
        return _finish(
            search_jobs_career_sites(query, location, country, serp_key)
        )

    if provider == JOB_PROVIDER_FRANCE_TRAVAIL and has_official_france_travail(secrets):
        words = search_words(query, contract_type)
        if words:
            source = search_key(words)
            offer_store.register_search(source, " ".join(words))
            stored = offer_store.stored_search(
                source,
                departments_for(location),
                contract_type if contract_type in FRANCE_TRAVAIL_CONTRACTS else "",
                FRANCE_TRAVAIL_MAX_OFFERS,
            )
            if stored is not None:
                return _finish([{k: v for k, v in job.items() if k[0] != "_"} for job in stored])
        return _finish(
            search_offers(
                query,
                location,
                secrets["france_travail_client_id"],
                secrets["france_travail_client_secret"],
                contract_type=contract_type,
                max_age_days=max_age_days,
            )
        )

    if provider == JOB_PROVIDER_FRANCE_TRAVAIL:
        if not serp_key:
            raise RuntimeError(
                "France Travail requiert FRANCE_TRAVAIL_CLIENT_ID et "
                "FRANCE_TRAVAIL_CLIENT_SECRET, ou SERPAPI_API_KEY."
            )
        return _finish(
            search_jobs_france_travail(query, location, country, serp_key)
        )

    if provider == JOB_PROVIDER_PUBLIC_SERVICES:
        return _finish(
            public_job_services.search_offers(
                query, location, country_code(country), max_age_days=max_age_days
            )
        )

    if provider == JOB_PROVIDER_FREELANCE:
        if not serp_key:
            raise RuntimeError("SERPAPI_API_KEY requise pour Freelance.com.")
        return _finish(
            search_jobs_freelance_com(query, location, country, serp_key)
        )

    if provider == JOB_PROVIDER_SERPAPI:
        if not serp_key:
            raise RuntimeError("Clé SerpApi manquante. Configurez SERPAPI_API_KEY.")
        serp_location = f"{location}, {country}" if location else country
        return _finish(
            search_jobs_serpapi_google_jobs(
            query, serp_location, country, serp_key
        )
        )

    if not secrets["adzuna_app_id"]:
        return []
    return _finish(
        search_jobs_adzuna(query, location, country_code(country), max_days_old=max_age_days)
    )


ProgressReporter = Callable[[int, str], None]


def _report_progress(progress: ProgressReporter | None, percent: int, label: str) -> None:
    if progress:
        progress(max(0, min(100, percent)), label)

