"""Process queued CV analyses.

The API only enqueues analyses. The dedicated ``worker`` container
(``python scripts/run_analysis_worker.py``) consumes the queue; start more of
them if needed, because claiming is atomic so several workers can share the table.
One worker runs ``ANALYSIS_WORKER_CONCURRENCY`` analyses at the same time (1 by default).

Between tickets the worker checks the queue every ``ANALYSIS_WORKER_IDLE_SECONDS``
(2 s by default). With a database that bills active time and sleeps when idle
(Neon), set a long interval and ``ANALYSIS_WORKER_WAKE_URL`` on the API: the API
then calls the worker right after enqueuing, so the database is only queried
when there is work.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from observability import get_logger
from services.live_results import LiveResults
from services.quick_ranking import preview_next_analysis
from services.analysis_queue import (
    claim_next_analysis_job,
    complete_analysis_job,
    fail_analysis_job,
    update_analysis_job_progress,
)

_logger = get_logger(__name__)

# Each analysis opens its own searches and database connection.
MAX_CONCURRENCY = 8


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


_wake_event = threading.Event()
_preview_event = threading.Event()


def _wake_loops() -> None:
    _wake_event.set()
    _preview_event.set()


def process_next_analysis_job() -> bool:
    """Claim and run at most one job. Returns True if a ticket was processed."""
    job = claim_next_analysis_job()
    if not job:
        return False
    # Another ticket may wait behind this one: an idle loop looks right away.
    _wake_event.set()
    try:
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


def run_analysis_worker_forever(*, idle_sleep: float | None = None, concurrency: int | None = None) -> None:
    """Blocking loops of the worker process, one per analysis run at the same time."""
    wait = idle_seconds_from_env() if idle_sleep is None else max(0.05, float(idle_sleep))
    loops = concurrency_from_env() if concurrency is None else concurrency
    _logger.info("Up to %s analyses at the same time", loops)
    for number in range(2, loops + 1):
        threading.Thread(target=_work_forever, args=(wait,), name=f"analysis-{number}", daemon=True).start()
    threading.Thread(
        target=_work_forever,
        args=(wait, preview_next_analysis, _preview_event),
        name="first-rankings",
        daemon=True,
    ).start()
    _work_forever(wait)


def _work_forever(
    wait: float,
    process_next: Callable[[], bool] | None = None,
    wake_event: threading.Event = _wake_event,
) -> None:
    while True:
        wake_event.clear()
        try:
            processed = (process_next or process_next_analysis_job)()
        except Exception:  # noqa: BLE001
            _logger.exception("Analysis worker loop error")
            processed = False
        if not processed:
            wake_event.wait(wait)
