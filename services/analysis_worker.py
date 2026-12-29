"""Process queued CV analyses.

The API only enqueues analyses. The dedicated ``worker`` container
(``python scripts/run_analysis_worker.py``) consumes the queue; start more of
them if needed, because claiming is atomic so several workers can share the table.
One worker runs ``ANALYSIS_WORKER_CONCURRENCY`` analyses at the same time (1 by default),
spread over one process per processor. They mostly wait for the AI and the job sites, so
there can be many more of them than processors; services/ai_turns.py shares the AI calls.

Between tickets the worker checks the queue every ``ANALYSIS_WORKER_IDLE_SECONDS``
(2 s by default). With a database that bills active time and sleeps when idle
(Neon), set a long interval and ``ANALYSIS_WORKER_WAKE_URL`` on the API: the API
then calls the worker right after enqueuing, so the database is only queried
when there is work.
"""

from __future__ import annotations

import itertools
import json
import multiprocessing
import os
import threading
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from constants import ANALYSIS_JOB_ALIVE_SECONDS
from database import configure_database
from observability import get_logger
from services.ai_turns import patient_calls
from services.live_results import LiveResults
from services.minors import AiClosed, require_ai
from services.quick_ranking import preview_next_analysis
from services.analysis_queue import (
    claim_next_analysis_job,
    complete_analysis_job,
    fail_analysis_job,
    keep_analysis_jobs_alive,
    update_analysis_job_progress,
)

_logger = get_logger(__name__)

# In memory, an analysis costs a few MB.
MAX_CONCURRENCY = 200
MAX_ANALYSIS_PROCESSES = 4
MAX_PREVIEW_PROCESSES = 8


def _job_user_profile(job: dict[str, Any]) -> dict[str, Any]:
    raw = job.get("user_profile_json") or "{}"
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw))
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _persist_success(job: dict[str, Any], analysis: dict[str, Any], notices: list[dict[str, str]]) -> int:
    from services.pipeline import cap_results_to_requested_best
    from auth import get_user_by_id
    from email_service import email_configured, maybe_send_analysis_alert
    from persistence import (
        get_notification_settings,
        log_scheduled_run,
        mark_alert_sent,
        mark_auto_search_completed,
        upsert_active_cv_document,
    )
    from services.cv_files import store_cv_file

    user_id = int(job["user_id"])
    analysis["analysis_depth"] = str(job.get("analysis_depth") or "standard")
    if job.get("matching_top"):
        analysis["matching_top"] = int(job["matching_top"])
    analysis["results"] = cap_results_to_requested_best(
        list(analysis.get("results") or []),
        analysis,
    )
    analysis_id = LiveResults(job).finish(analysis)
    upsert_active_cv_document(
        user_id,
        str(job.get("cv_fingerprint") or ""),
        analysis.get("cv_text", ""),
        analysis.get("criteria"),
    )
    if job.get("pdf_blob"):
        # The file itself goes to the companies the candidate applies to.
        try:
            store_cv_file(user_id, bytes(job["pdf_blob"]))
        except Exception:  # noqa: BLE001 - the analysis is done and saved
            _logger.exception("CV file of job %s not kept", job.get("id"))
    settings = get_notification_settings(user_id)
    if settings.get("email_alerts_enabled") and not email_configured():
        notices.append(
            {
                "level": "info",
                "text": "Alertes e-mail activées — configurez RESEND_API_KEY ou SMTP dans secrets.",
            }
        )
    elif settings.get("email_alerts_enabled") and settings.get("alert_frequency") == "after_search":
        # The daily and weekly summaries are sent by services/analysis_digest.py.
        offers = [
            {
                "score": int(entry["match"].get("score_correspondance", 0)),
                "job": entry["job"],
            }
            for entry in analysis.get("results", [])
            if isinstance(entry, dict) and isinstance(entry.get("match"), dict)
        ]
        user = get_user_by_id(user_id) or {}
        sent, msg = maybe_send_analysis_alert(
            user.get("email", ""),
            user.get("full_name", ""),
            analysis.get("target_job_title", ""),
            offers,
            settings,
        )
        if sent:
            mark_alert_sent(user_id)
            notices.append({"level": "success", "text": f"Alerte e-mail envoyée — {msg}"})
    if str(job.get("trigger_source") or "") == "auto":
        mark_auto_search_completed(
            user_id,
            settings.get("auto_search_weekday", "daily"),
            int(settings.get("auto_search_hour", 8)),
        )
        log_scheduled_run(
            user_id,
            "success",
            analysis_id=analysis_id,
            trigger_source="app",
        )
    return int(analysis_id)


def _bind_job_locale(job: dict[str, Any], profile: dict[str, Any]) -> None:
    """Progress labels and notices in the language of the interface that started the analysis."""
    from i18n import set_locale

    lang = str(profile.get("interface_language") or profile.get("preferred_language") or "")
    if not lang:
        try:
            from auth import get_user_by_id

            lang = str((get_user_by_id(int(job["user_id"])) or {}).get("preferred_language") or "")
        except Exception:  # noqa: BLE001 - the language is cosmetic
            lang = ""
    set_locale(lang or "fr")


def _run_claimed_job(job: dict[str, Any]) -> None:
    from services.llm_usage import bind_usage_user_id
    from services.pipeline import run_cv_analysis_pipeline

    job_id = int(job["id"])
    profile = _job_user_profile(job)
    pdf_bytes = job.get("pdf_blob") or None
    cv_text = str(job.get("cv_text") or "").strip() or None
    bind_usage_user_id(int(job["user_id"]))
    _bind_job_locale(job, profile)
    try:
        require_ai(int(job["user_id"]))  # the parent may have taken their agreement back since the request
    except AiClosed as closed:
        fail_analysis_job(job_id, str(closed), [{"level": "warning", "text": str(closed)}])
        bind_usage_user_id(None)
        return
    live = LiveResults(job)

    def _progress(percent: int, label: str) -> None:
        try:
            update_analysis_job_progress(job_id, percent, label)
        except Exception:  # noqa: BLE001 — a stale pooler socket must not abort matching
            _logger.warning("Could not persist analysis progress for job %s", job_id, exc_info=True)

    try:
        analysis, notices = run_cv_analysis_pipeline(
            pdf_bytes,
            str(job.get("job_provider") or "all"),
            profile,
            matching_pool=int(job.get("matching_pool") or 0) or None,
            matching_top=int(job.get("matching_top") or 0) or None,
            cv_text_override=cv_text,
            extraction_method_override=str(job.get("extraction_method") or "native"),
            search_refresh_key=str(job_id),
            progress=_progress,
            live=live,
        )
        if not analysis:
            live.discard()
            message = next(
                (item.get("text") for item in notices if item.get("level") in {"error", "warning"}),
                "Analyse vide",
            )
            fail_analysis_job(job_id, str(message), notices)
            if str(job.get("trigger_source") or "") == "auto":
                from persistence import log_scheduled_run

                log_scheduled_run(
                    int(job["user_id"]),
                    "failed",
                    error_message=str(message)[:500],
                    trigger_source="app",
                )
            return
        analysis_id = _persist_success(job, analysis, notices)
        complete_analysis_job(job_id, analysis_id=analysis_id, notices=notices)
    finally:
        bind_usage_user_id(None)


# An event of several processes when they share the analyses.
_wake_event: Any = threading.Event()
_preview_event = threading.Event()
# First rankings in their own processes: they compute without waiting for anything, and threads
# would share a single processor.
_processes = multiprocessing.get_context("spawn")
_preview_processes_event: Any = None

_running_lock = threading.Lock()
_running_jobs: set[int] = set()
_alive_thread: threading.Thread | None = None


def _say_alive() -> None:
    """One thread for all the analyses of the process; it stops with the last one."""
    global _alive_thread
    while True:
        time.sleep(ANALYSIS_JOB_ALIVE_SECONDS)
        with _running_lock:
            jobs = sorted(_running_jobs)
            if not jobs:
                _alive_thread = None
                return
        try:
            keep_analysis_jobs_alive(jobs)
        except Exception:  # noqa: BLE001 - said again in a moment
            _logger.warning("Could not say that %s analyses are running", len(jobs), exc_info=True)


@contextmanager
def _known_as_running(job_id: int) -> Iterator[None]:
    global _alive_thread
    with _running_lock:
        _running_jobs.add(job_id)
        if _alive_thread is None:
            _alive_thread = threading.Thread(target=_say_alive, name="analysis-alive", daemon=True)
            _alive_thread.start()
    crew = _crew
    if crew:
        crew.hire()
    try:
        yield
    finally:
        with _running_lock:
            _running_jobs.discard(job_id)


def _wake_loops() -> None:
    _wake_event.set()
    _preview_event.set()
    if _preview_processes_event is not None:
        _preview_processes_event.set()


def process_next_analysis_job() -> bool:
    """Claim and run at most one job. Returns True if a ticket was processed."""
    crew = _crew
    job = claim_next_analysis_job(planned=crew is None or crew.has_room_for_planned())
    if not job:
        return False
    # Another ticket may wait behind this one: an idle loop looks right away.
    _wake_event.set()
    try:
        with _known_as_running(int(job["id"])), patient_calls(
            planned=str(job.get("trigger_source") or "") == "auto"
        ):
            _run_claimed_job(job)
    except Exception as exc:  # noqa: BLE001
        _logger.exception("Analysis job %s failed", job.get("id"))
        try:
            LiveResults(job).discard()
        except Exception:  # noqa: BLE001
            _logger.warning("First ranking of job %s not removed", job.get("id"), exc_info=True)
        fail_analysis_job(int(job["id"]), str(exc)[:800])
        if str(job.get("trigger_source") or "") == "auto":
            try:
                from persistence import log_scheduled_run

                log_scheduled_run(
                    int(job["user_id"]),
                    "failed",
                    error_message=str(exc)[:500],
                    trigger_source="app",
                )
            except Exception:  # noqa: BLE001
                pass
    return True


def wake_analysis_worker() -> None:
    """Tell the worker a ticket is waiting (best effort; it also polls)."""
    # Same process (single-service hosting such as Render): wake the loops directly.
    _wake_loops()
    url = os.getenv("ANALYSIS_WORKER_WAKE_URL", "").strip()
    if not url:
        return
    try:
        request = urllib.request.Request(url, data=b"", method="POST")
        with urllib.request.urlopen(request, timeout=2):  # noqa: S310 - internal URL from config
            pass
    except Exception as exc:  # noqa: BLE001 - the worker still finds the ticket when it polls
        _logger.warning("Could not wake the analysis worker at %s: %s", url, exc)


class _WakeHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802 - http.server API
        _wake_loops()
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_args: Any) -> None:
        return


def start_wake_server(port: int) -> ThreadingHTTPServer:
    """Listen for wake-ups from the API on the internal network."""
    server = ThreadingHTTPServer(("0.0.0.0", port), _WakeHandler)
    threading.Thread(target=server.serve_forever, name="analysis-wake", daemon=True).start()
    return server


def idle_seconds_from_env(default: float = 2.0) -> float:
    try:
        return max(0.05, float(os.getenv("ANALYSIS_WORKER_IDLE_SECONDS", "") or default))
    except ValueError:
        return default


def concurrency_from_env(default: int = 1) -> int:
    """Analyses run at the same time by this process."""
    try:
        return min(MAX_CONCURRENCY, max(1, int(os.getenv("ANALYSIS_WORKER_CONCURRENCY", "") or default)))
    except ValueError:
        return default


def preview_processes_from_env() -> int:
    """First rankings computed at the same time, one per processor unless told otherwise."""
    asked = os.getenv("FIRST_RANKING_PROCESSES", "").strip()
    wanted = int(asked) if asked.isdigit() and int(asked) > 0 else len(os.sched_getaffinity(0))
    return min(MAX_PREVIEW_PROCESSES, wanted)


def analysis_processes_from_env(concurrency: int) -> int:
    """One per processor, 4 at most. A single analysis at a time needs no other process."""
    return max(1, min(MAX_ANALYSIS_PROCESSES, len(os.sched_getaffinity(0)), concurrency // 2))


def _start_process(parent: int, niceness: int) -> None:
    from auth import init_db

    os.nice(niceness)
    configure_database(os.environ.get("DATABASE_URL", ""), password=os.environ.get("DATABASE_PASSWORD", ""))
    init_db()

    def _stop_with_the_worker() -> None:
        while os.getppid() == parent:
            time.sleep(2)
        os._exit(0)

    threading.Thread(target=_stop_with_the_worker, name="parent-watch", daemon=True).start()


def _preview_process(wait: float, wake_event: Any, parent: int) -> None:
    # The pages of the site come first when the processors are busy.
    _start_process(parent, 5)
    _work_forever(wait, preview_next_analysis, wake_event)


def _analysis_process(wait: float, wake_event: Any, parent: int, concurrency: int) -> None:
    global _wake_event
    from observability import setup_logging

    setup_logging()
    # After the pages, and after the first rankings that everyone sees at once.
    _start_process(parent, 10)
    _wake_event = wake_event
    _run_analyses(wait, concurrency)


def _keep_process(name: str, target: Callable[..., None], *args: Any) -> None:
    """Start it again if it stops, for instance when the memory ran out."""
    while True:
        process = _processes.Process(target=target, args=args, name=name, daemon=True)
        process.start()
        process.join()
        _logger.warning("Process %s stopped (code %s): starting it again", name, process.exitcode)
        time.sleep(5)


def _start_previews(wait: float, processes: int) -> None:
    global _preview_processes_event
    if processes <= 1:
        threading.Thread(
            target=_work_forever,
            args=(wait, preview_next_analysis, _preview_event),
            name="first-rankings",
            daemon=True,
        ).start()
        return
    _preview_processes_event = _processes.Event()
    for number in range(1, processes + 1):
        name = f"first-rankings-{number}"
        threading.Thread(
            target=_keep_process,
            args=(name, _preview_process, wait, _preview_processes_event, os.getpid()),
            name=name,
            daemon=True,
        ).start()


class _Crew:
    """Threads that run the analyses: two look for a ticket, the others start when they are needed."""

    LOOKING = 2

    def __init__(self, wait: float, size: int) -> None:
        self._wait = wait
        self._size = size
        self._lock = threading.Lock()
        self._threads = 1  # the one that calls ``work``
        self._numbers = itertools.count(2)

    def hire(self) -> None:
        with self._lock:
            with _running_lock:
                busy = len(_running_jobs)
            while self._threads < min(self._size, busy + self.LOOKING):
                self._threads += 1
                threading.Thread(
                    target=self._work_while_needed, name=f"analysis-{next(self._numbers)}", daemon=True
                ).start()

    def has_room_for_planned(self) -> bool:
        """The searches planned by the candidates leave half of the places to those who come."""
        with _running_lock:
            return len(_running_jobs) < max(1, self._size // 2)

    def _needed(self) -> bool:
        with self._lock:
            with _running_lock:
                busy = len(_running_jobs)
            if self._threads <= busy + self.LOOKING:
                return True
            self._threads -= 1
            return False

    def _work_while_needed(self) -> None:
        _work_forever(self._wait, needed=self._needed)

    def work(self) -> None:
        _work_forever(self._wait)


_crew: _Crew | None = None


def _run_analyses(wait: float, concurrency: int) -> None:
    global _crew
    _crew = _Crew(wait, concurrency)
    try:
        _crew.hire()
        _crew.work()
    finally:
        _crew = None


def run_analysis_worker_forever(
    *,
    idle_sleep: float | None = None,
    concurrency: int | None = None,
    preview_processes: int = 1,
    analysis_processes: int = 1,
) -> None:
    """Blocking loops of the worker process, one per analysis run at the same time."""
    global _wake_event
    wait = idle_seconds_from_env() if idle_sleep is None else max(0.05, float(idle_sleep))
    loops = concurrency_from_env() if concurrency is None else concurrency
    _logger.info("Up to %s analyses at the same time, in %s process(es)", loops, analysis_processes)
    if analysis_processes > 1:
        _wake_event = _processes.Event()
        for number in range(1, analysis_processes + 1):
            share = loops // analysis_processes + (number <= loops % analysis_processes)
            name = f"analyses-{number}"
            threading.Thread(
                target=_keep_process,
                args=(name, _analysis_process, wait, _wake_event, os.getpid(), share),
                name=name,
                daemon=True,
            ).start()
    _start_previews(wait, preview_processes)
    if analysis_processes > 1:
        threading.Event().wait()
    _run_analyses(wait, loops)


def _work_forever(
    wait: float,
    process_next: Callable[[], bool] | None = None,
    wake_event: Any = None,
    needed: Callable[[], bool] = lambda: True,
) -> None:
    while needed():
        event = wake_event or _wake_event
        event.clear()
        try:
            processed = (process_next or process_next_analysis_job)()
        except Exception:  # noqa: BLE001
            _logger.exception("Analysis worker loop error")
            processed = False
        if not processed:
            event.wait(wait)
