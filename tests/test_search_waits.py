"""A slow engine, board or address lookup must not hold the whole analysis back."""

from __future__ import annotations

import threading
import time

import pytest

import job_providers
from services import application, job_search, pipeline


def _offer(name: str) -> dict:
    return {
        "title": f"Développeur Python {name}",
        "company": name,
        "location": "Paris, France",
        "description": "CDI Développeur Python",
        "contract_type": "CDI",
        "url": f"https://{name.lower()}.example/offre",
    }


@pytest.fixture()
def slow_engine(monkeypatch):
    """Engine « jooble » blocked until released; « wttj » answers at once."""
    release = threading.Event()

    def fake_search(engine, query, location, country, *_args, **_kwargs):
        if engine == "jooble":
            release.wait(10)
        return [_offer(f"{engine}-{query}")]

    monkeypatch.setattr(job_search, "search_jobs", fake_search)
    monkeypatch.setattr(job_search, "configured_providers", lambda **_k: ["wttj", "jooble"])
    monkeypatch.setattr(job_search, "_with_company_career_sites", lambda result, **_k: result)
    monkeypatch.setattr(job_search, "SEARCH_ENGINE_PATIENCE_SEC", 0.05)
    yield release
    release.set()


def _search(target: int) -> list[str]:
    found = job_search.search_jobs_for_profile(
        "wttj,jooble",
        "python",
        "France",
        {"country": "France", "contract_type": "CDI", "job_max_age_days": 7},
        target_count=target,
    )
    return sorted(job["company"] for job in found["jobs"])


def test_slow_engine_is_not_waited_for_when_offers_are_enough(slow_engine) -> None:
    started = time.monotonic()
    assert _search(target=1) == ["wttj-python"]
    assert time.monotonic() - started < 5


def test_slow_engine_is_waited_for_when_offers_are_missing(slow_engine) -> None:
    threading.Timer(0.4, slow_engine.set).start()
    assert _search(target=50) == ["jooble-python", "wttj-python"]


def test_final_wait_for_slow_engines_is_bounded(slow_engine, monkeypatch) -> None:
    monkeypatch.setattr(job_search, "SEARCH_LATE_ENGINES_WAIT_SEC", 0.1)
    started = time.monotonic()
    assert _search(target=50) == ["wttj-python"]
    assert time.monotonic() - started < 5


def test_only_engine_is_waited_for(slow_engine, monkeypatch) -> None:
    """No offer yet: the query keeps waiting, however slow the engine."""
    monkeypatch.setattr(job_search, "configured_providers", lambda **_k: ["jooble", "adzuna"])
    original = job_search.search_jobs
    monkeypatch.setattr(
        job_search,
        "search_jobs",
        lambda engine, *a, **k: [] if engine == "adzuna" else original(engine, *a, **k),
    )
    threading.Timer(0.4, slow_engine.set).start()
    found = job_search.search_jobs_for_profile(
        "jooble,adzuna",
        "python",
        "France",
        {"country": "France", "contract_type": "CDI", "job_max_age_days": 7},
        target_count=1,
    )
    assert [job["company"] for job in found["jobs"]] == ["jooble-python"]


@pytest.fixture()
def two_boards(monkeypatch):
    calls: list[str] = []
    release = threading.Event()

    def fake_board(slug, company):
        calls.append(slug)
        if slug == "slow":
            release.wait(10)
        return [_offer(company)]

    monkeypatch.setattr(job_providers, "GREENHOUSE_BOARD_TOKENS", ())
    monkeypatch.setattr(job_providers, "SMARTRECRUITERS_COMPANIES", ())
    monkeypatch.setattr(job_providers, "LEVER_COMPANY_SLUGS", (("fast", "Fast"), ("slow", "Slow")))
    monkeypatch.setattr(job_providers, "_fetch_lever_board", fake_board)
    monkeypatch.setattr(job_providers, "DIRECT_ATS_WAIT_SEC", 0.2)
    yield calls, release
    release.set()


def test_slow_board_is_left_out_then_ready_for_the_next_search(two_boards) -> None:
    calls, release = two_boards

    def companies() -> list[str]:
        return sorted(j["company"] for j in job_providers.search_jobs_direct_ats_boards("Développeur"))

    assert companies() == ["Fast"]
    release.set()
    deadline = time.monotonic() + 5
    while ("lever", "slow") not in job_providers._board_cache and time.monotonic() < deadline:
        time.sleep(0.01)
    assert companies() == ["Fast", "Slow"]
    assert sorted(calls) == ["fast", "slow"]  # the second search asked nobody


def test_cached_board_offers_are_not_changed_by_a_search(two_boards) -> None:
    two_boards[1].set()
    first = job_providers.search_jobs_direct_ats_boards("Développeur")
    first[0]["description"] = "modifié"
    again = job_providers.search_jobs_direct_ats_boards("Développeur")
    assert "modifié" not in {job["description"] for job in again}


def test_addresses_found_before_the_stop_are_kept(monkeypatch) -> None:
    stop, blocked = threading.Event(), threading.Event()

    def lookup(job, **_kwargs):
        if job["company"] == "Slow":
            blocked.wait(10)
        return f"rh@{job['company'].lower()}.fr"

    monkeypatch.setattr(application, "extract_apply_email_from_pages", lambda *_a, **_k: None)
    monkeypatch.setattr("services.hunter.find_recruiter_email", lookup)
    threading.Timer(0.5, stop.set).start()
    try:
        fast, slow = application.prefetch_recruiter_emails([_offer("Fast"), _offer("Slow")], stop=stop)
    finally:
        blocked.set()
    assert fast["recruiter_email"] == "rh@fast.fr"
    assert "recruiter_email" not in slow and "recruiter_email_resolved" not in slow


@pytest.mark.parametrize(("displayed", "early"), [(2, True), (1, False)])
def test_addresses_are_looked_up_early_only_for_displayed_offers(monkeypatch, displayed, early) -> None:
    asked: list[str] = []

    def fake_prefetch(entries, **_kwargs):
        asked.extend(entry["job"]["company"] for entry in entries)
        return [{"job": {**entry["job"], "recruiter_email": "rh@x.fr"}} for entry in entries]

    monkeypatch.setattr(pipeline, "prefetch_recruiter_emails_for_results", fake_prefetch)
    offers = [_offer("A"), _offer("B")]
    lookup = pipeline.RecruiterEmailLookup(displayed=displayed)
    try:
        lookup.start(offers)
        assert (lookup._future is not None) is early
        kept = [{"job": offers[1], "match": {"score_correspondance": 80}}]
        results = lookup.finish(kept)
    finally:
        lookup.close()
    assert asked == (["A", "B"] if early else ["B"])
    assert results[0]["job"]["company"] == "B"
    assert results[0]["job"]["recruiter_email"] == "rh@x.fr"
    assert results[0]["match"] == {"score_correspondance": 80}
