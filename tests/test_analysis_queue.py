"""CV analysis queue: click stores a ticket, a worker runs the same pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from auth import authenticate_user, register_user
from persistence import get_analysis, init_persistence_tables
from database import connect
from services.analysis_queue import (
    claim_next_analysis_job,
    enqueue_analysis_job,
    get_active_analysis_job,
    get_analysis_job,
    get_latest_analysis_job,
)
from services.analysis_worker import process_next_analysis_job

ROOT = Path(__file__).resolve().parents[1]


def _register():
    ok, msg = register_user(
        "Jane Doe",
        "jane@example.com",
        "Secret123!",
        target_job_title="Developer",
        contract_type="CDI",
        experience_level="confirme",
        selected_countries=["France"],
        admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, msg
    ok_login, _, user = authenticate_user("jane@example.com", "Secret123!")
    assert ok_login and user is not None
    return int(user["id"])


def _profile():
    return {
        "id": 1,
        "full_name": "Jane Doe",
        "email": "jane@example.com",
        "target_job_title": "Developer",
        "contract_type": "CDI",
        "country": "France",
    }


def test_enqueue_then_claim_oldest_ticket(sqlite_db):
    init_persistence_tables()
    _register()
    job_id, err = enqueue_analysis_job(
        1,
        _profile(),
        job_provider="adzuna",
        analysis_depth="standard",
        cv_fingerprint="fp1",
        cv_text="CV texte de Jane " * 10,
        pdf_bytes=b"%PDF-fake",
        trigger_source="ui",
    )
    assert err == ""
    assert job_id
    stored = get_analysis_job(job_id, 1)
    assert stored["status"] == "queued"
    assert "pdf_blob" not in stored  # polled every 2 s: the file stays in the database
    claimed = claim_next_analysis_job()
    assert claimed is not None
    assert claimed["pdf_blob"] == b"%PDF-fake"
    assert int(claimed["id"]) == job_id
    assert claimed["status"] == "running"
    assert claim_next_analysis_job() is None


def test_second_enqueue_is_rejected_while_active(sqlite_db):
    init_persistence_tables()
    _register()
    first, err = enqueue_analysis_job(
        1,
        _profile(),
        job_provider="adzuna",
        analysis_depth="rapide",
        cv_fingerprint="fp1",
        cv_text="CV texte",
    )
    assert err == ""
    second, err = enqueue_analysis_job(
        1,
        _profile(),
        job_provider="adzuna",
        analysis_depth="rapide",
        cv_fingerprint="fp2",
        cv_text="Autre CV",
    )
    assert err == "already"
    assert second == first
    assert get_active_analysis_job(1)["id"] == first


def test_enqueue_requires_cv(sqlite_db):
    init_persistence_tables()
    _register()
    job_id, err = enqueue_analysis_job(
        1,
        _profile(),
        job_provider="adzuna",
        analysis_depth="standard",
        cv_fingerprint="",
    )
    assert job_id is None
    assert err == "missing_cv"


def test_worker_saves_completed_analysis(sqlite_db):
    init_persistence_tables()
    _register()
    fake = {
        "cv_text": "CV texte de Jane",
        "extraction_method": "native",
        "criteria": {"metier": "Developer"},
        "user_profile": _profile(),
        "target_job_title": "Developer",
        "search_plan": {},
        "filter_stats": {},
        "jobs_found": 1,
        "jobs_raw": 1,
        "job_provider": "adzuna",
        "results": [
            {
                "job": {
                    "title": "Backend Dev",
                    "company": "Acme",
                    "location": "Paris",
                    "url": "https://example.com/1",
                    "description": "",
                },
                "match": {"score_correspondance": 88},
            }
        ],
    }
    enqueue_analysis_job(
        1,
        _profile(),
        job_provider="adzuna",
        analysis_depth="standard",
        cv_fingerprint="fp-ok",
        cv_text="CV texte de Jane",
        pdf_bytes=b"%PDF-fake",
    )
    with patch(
        "services.pipeline.run_cv_analysis_pipeline",
        return_value=(fake, [{"level": "info", "text": "ok"}]),
    ):
        assert process_next_analysis_job() is True
    job = get_latest_analysis_job(1)
    assert job["status"] == "completed"
    assert job["analysis_id"]
    with connect() as conn:
        row = conn.execute("SELECT pdf_blob FROM analysis_jobs WHERE id = ?", (job["id"],)).fetchone()
    assert row["pdf_blob"] is None
    stored = get_analysis(1, int(job["analysis_id"]))
    assert stored is not None
    assert stored["results"][0]["match"]["score_correspondance"] == 88
    assert get_active_analysis_job(1) is None


def test_worker_survives_progress_database_blip(sqlite_db):
    init_persistence_tables()
    _register()
    fake = {
        "cv_text": "CV texte de Jane",
        "extraction_method": "native",
        "criteria": {"metier": "Developer"},
        "user_profile": _profile(),
        "target_job_title": "Developer",
        "search_plan": {},
        "filter_stats": {},
        "jobs_found": 1,
        "jobs_raw": 1,
        "job_provider": "adzuna",
        "results": [
            {
                "job": {
                    "title": "Backend Dev",
                    "company": "Acme",
                    "location": "Paris",
                    "url": "https://example.com/1",
                    "description": "",
                },
                "match": {"score_correspondance": 88},
            }
        ],
    }
    enqueue_analysis_job(
        1,
        _profile(),
        job_provider="adzuna",
        analysis_depth="standard",
        cv_fingerprint="fp-blip",
        cv_text="CV texte de Jane",
    )

    def _pipeline(_pdf, _provider, _profile, **kwargs):
        progress = kwargs.get("progress")
        if progress:
            progress(10, "Recherche…")
        return fake, [{"level": "info", "text": "ok"}]

    with (
        patch(
            "services.pipeline.run_cv_analysis_pipeline",
            side_effect=_pipeline,
        ),
        patch(
            "services.analysis_worker.update_analysis_job_progress",
            side_effect=RuntimeError(
                "Connexion PostgreSQL impossible (hôte=pooler port=6543 user=postgres db=postgres)"
            ),
        ),
    ):
        assert process_next_analysis_job() is True
    job = get_latest_analysis_job(1)
    assert job["status"] == "completed"
    assert job["analysis_id"]


def test_worker_marks_empty_pipeline_as_failed(sqlite_db):
    init_persistence_tables()
    _register()
    enqueue_analysis_job(
        1,
        _profile(),
        job_provider="adzuna",
        analysis_depth="standard",
        cv_fingerprint="fp-empty",
        cv_text="CV texte",
    )
    with patch(
        "services.pipeline.run_cv_analysis_pipeline",
        return_value=(None, [{"level": "warning", "text": "Aucune offre"}]),
    ):
        assert process_next_analysis_job() is True
    job = get_latest_analysis_job(1)
    assert job["status"] == "failed"
    assert "offre" in (job.get("error_message") or "").lower() or job.get("error_message")


def test_queue_locale_keys_exist():
    for locale in ("fr", "en"):
        data = json.loads((ROOT / f"locales/{locale}.json").read_text(encoding="utf-8"))
        for key in (
            "analysis.queue.queued",
            "analysis.queue.running",
            "analysis.queue.already",
            "analysis.queue.failed",
            "analysis.progress.working",
        ):
            assert data[key]
        assert "ticket" not in data["analysis.queue.queued"].lower()
        assert "ticket" not in data["analysis.progress.working"].lower()


def test_api_wakes_the_idle_worker(monkeypatch):
    """With a long poll interval (Neon), the worker still starts right after an enqueue."""
    import socket
    import threading
    import time

    import services.analysis_worker as worker

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = worker.start_wake_server(port)
    calls: list[float] = []
    finished = threading.Event()

    def fake_process() -> bool:
        if finished.is_set():
            raise SystemExit  # the only way out of the endless loop
        calls.append(time.monotonic())
        return False

    def fake_preview() -> bool:
        if finished.is_set():
            raise SystemExit
        return False

    monkeypatch.setattr(worker, "process_next_analysis_job", fake_process)
    monkeypatch.setattr(worker, "preview_next_analysis", fake_preview)
    before = set(threading.enumerate())
    loop = threading.Thread(target=worker.run_analysis_worker_forever, kwargs={"idle_sleep": 60}, daemon=True)
    loop.start()
    try:
        deadline = time.monotonic() + 5
        while not calls and time.monotonic() < deadline:
            time.sleep(0.02)
        monkeypatch.setenv("ANALYSIS_WORKER_WAKE_URL", f"http://127.0.0.1:{port}/wake")
        worker.wake_analysis_worker()
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(calls) >= 2
    finally:
        # A loop left running would work on the databases of the next tests.
        finished.set()
        worker._wake_loops()
        for thread in {loop, *(set(threading.enumerate()) - before)}:
            thread.join(timeout=5)
        server.shutdown()
    assert not {thread for thread in set(threading.enumerate()) - before if thread.name == "first-rankings"}
    assert not loop.is_alive()


def test_wake_without_url_or_worker_is_harmless(monkeypatch):
    import services.analysis_worker as worker

    monkeypatch.delenv("ANALYSIS_WORKER_WAKE_URL", raising=False)
    worker.wake_analysis_worker()
    monkeypatch.setenv("ANALYSIS_WORKER_WAKE_URL", "http://127.0.0.1:9/wake")
    worker.wake_analysis_worker()
    monkeypatch.setenv("ANALYSIS_WORKER_IDLE_SECONDS", "900")
    assert worker.idle_seconds_from_env() == 900


def test_two_analyses_run_at_the_same_time(monkeypatch):
    import threading

    import services.analysis_worker as worker

    together = threading.Barrier(2)
    met = threading.Event()
    stop = threading.Event()

    def fake_process() -> bool:
        if stop.is_set():
            raise SystemExit
        together.wait(timeout=5)  # only passes when both loops are inside an analysis
        met.set()
        stop.wait(5)
        return True

    def fake_preview() -> bool:
        if stop.is_set():
            raise SystemExit
        return False

    monkeypatch.setattr(worker, "process_next_analysis_job", fake_process)
    monkeypatch.setattr(worker, "preview_next_analysis", fake_preview)
    before = set(threading.enumerate())
    threading.Thread(
        target=worker.run_analysis_worker_forever, kwargs={"idle_sleep": 60, "concurrency": 2}, daemon=True
    ).start()
    try:
        assert met.wait(5)
    finally:
        stop.set()
        worker._wake_loops()
        for loop in set(threading.enumerate()) - before:
            loop.join(timeout=5)
    assert not set(threading.enumerate()) - before


def test_a_claimed_ticket_wakes_the_idle_loops(monkeypatch):
    import services.analysis_worker as worker

    monkeypatch.setattr(worker, "claim_next_analysis_job", lambda **_k: {"id": 1, "user_id": 1})
    monkeypatch.setattr(worker, "_run_claimed_job", lambda _job: None)
    worker._wake_event.clear()
    assert worker.process_next_analysis_job()
    assert worker._wake_event.is_set()
    monkeypatch.setattr(worker, "claim_next_analysis_job", lambda **_k: None)
    worker._wake_event.clear()
    assert not worker.process_next_analysis_job()
    assert not worker._wake_event.is_set()


@pytest.mark.parametrize(("value", "expected"), [("", 1), ("2", 2), ("0", 1), ("500", 200), ("deux", 1)])
def test_number_of_simultaneous_analyses(monkeypatch, value, expected):
    import services.analysis_worker as worker

    monkeypatch.setenv("ANALYSIS_WORKER_CONCURRENCY", value)
    assert worker.concurrency_from_env() == expected


def _ticket(user_id: int, source: str) -> int:
    job_id, error = enqueue_analysis_job(
        user_id,
        _profile(),
        job_provider="all",
        analysis_depth="standard",
        cv_fingerprint="f",
        cv_text="CV",
        trigger_source=source,
    )
    assert not error
    return job_id


def test_planned_searches_come_after_the_candidates_who_wait(sqlite_db):
    init_persistence_tables()
    first = _register()
    assert register_user("John", "john@example.com", "Secret123!", target_job_title="Developer")[0]
    planned, asked = _ticket(first, "auto"), _ticket(first + 1, "ui")
    assert [claim_next_analysis_job()["id"] for _ in range(2)] == [asked, planned]


def test_an_analysis_replaces_the_planned_search_that_still_waits(sqlite_db):
    init_persistence_tables()
    user_id = _register()
    _ticket(user_id, "auto")
    _ticket(user_id, "ui")
    assert claim_next_analysis_job()["trigger_source"] == "ui"
    assert claim_next_analysis_job() is None


def test_only_a_silent_analysis_starts_again(sqlite_db):
    """A long analysis says that it is running; the one of a stopped worker is taken up quickly."""
    from datetime import datetime, timedelta, timezone

    from database import connect
    from services.analysis_queue import keep_analysis_jobs_alive

    init_persistence_tables()
    job_id = _ticket(_register(), "ui")
    assert claim_next_analysis_job()["id"] == job_id
    long_ago = (datetime.now(timezone.utc) - timedelta(hours=1)).replace(microsecond=0).isoformat()

    def _set_past():
        with connect() as conn:
            conn.execute("UPDATE analysis_jobs SET started_at = ?, alive_at = ?", (long_ago, long_ago))

    _set_past()
    keep_analysis_jobs_alive([job_id])
    assert claim_next_analysis_job() is None
    _set_past()
    assert claim_next_analysis_job()["id"] == job_id


def test_planned_searches_leave_room(sqlite_db, monkeypatch):
    import services.analysis_worker as worker

    init_persistence_tables()
    planned = _ticket(_register(), "auto")
    crew = worker._Crew(1, 4)
    monkeypatch.setattr(worker, "_running_jobs", {101, 102})
    assert not crew.has_room_for_planned()
    assert claim_next_analysis_job(planned=False) is None
    monkeypatch.setattr(worker, "_running_jobs", {101})
    assert crew.has_room_for_planned()
    assert claim_next_analysis_job()["id"] == planned


def test_threads_start_only_when_analyses_arrive(monkeypatch):
    import threading
    import time

    import services.analysis_worker as worker

    tickets = [{"id": number, "user_id": number} for number in range(1, 9)]
    lock = threading.Lock()
    together: set[int] = set()
    peak = threading.Event()
    stop = threading.Event()

    def claim(**_kwargs):
        if stop.is_set():
            raise SystemExit
        with lock:
            return tickets.pop() if tickets else None

    def run(job):
        with lock:
            together.add(job["id"])
            if len(together) == 5:
                peak.set()
        peak.wait(5)
        time.sleep(0.05)
        with lock:
            assert len(together) <= 5
            together.discard(job["id"])

    monkeypatch.setattr(worker, "claim_next_analysis_job", claim)
    monkeypatch.setattr(worker, "_run_claimed_job", run)
    monkeypatch.setattr(worker, "preview_next_analysis", claim)
    monkeypatch.setattr(worker, "_start_previews", lambda *_a: None)
    monkeypatch.setattr(worker, "ANALYSIS_JOB_ALIVE_SECONDS", 0.05)
    monkeypatch.setattr(worker, "keep_analysis_jobs_alive", lambda _jobs: None)
    before = set(threading.enumerate())
    loop = threading.Thread(
        target=worker.run_analysis_worker_forever, kwargs={"idle_sleep": 0.05, "concurrency": 5}, daemon=True
    )
    loop.start()
    try:
        assert peak.wait(5)
        deadline = time.monotonic() + 5
        while (tickets or together or len(set(threading.enumerate()) - before) > 2) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not tickets and not together
        assert len(set(threading.enumerate()) - before) <= 2  # the others left
    finally:
        stop.set()
        worker._wake_loops()
        for thread in set(threading.enumerate()) - before:
            thread.join(timeout=5)
    assert not loop.is_alive() and worker._crew is None
