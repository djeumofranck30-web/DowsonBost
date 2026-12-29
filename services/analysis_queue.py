"""Durable CV-analysis queue (SQLite / Postgres). No Redis required."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from constants import (
    ANALYSIS_DEPTH_POOL,
    ANALYSIS_DEPTH_TOP,
    ANALYSIS_JOB_MAX_PDF_BYTES,
    ANALYSIS_JOB_STALE_SECONDS,
)
from database import adapt_sql, connect, database_backend
from persistence import _db_text, _json_dumps, init_persistence_tables, utc_now_iso
from services.minors import AiClosed, require_ai

ACTIVE_JOB_STATUSES = ("queued", "running")
JOB_STATUSES = ("queued", "running", "completed", "failed")


# Status columns only: the uploaded CV (pdf_blob, several MB) stays in the database.
# The interface polls these rows every 2 seconds during an analysis.
_JOB_STATUS_COLUMNS = """
    id, user_id, status, created_at, started_at, finished_at, job_provider,
    analysis_depth, matching_pool, matching_top, cv_fingerprint, cv_text,
    extraction_method, user_profile_json, trigger_source, progress_percent,
    progress_label, error_message, analysis_id, notices_json
"""


def _as_json_field(value: Any) -> Any:
    if isinstance(value, (dict, list)) or value is None:
        return value
    if isinstance(value, (bytes, bytearray)):
        value = bytes(value).decode("utf-8", errors="replace")
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return value
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return value
    return value


def _row_to_job(row: Any) -> dict[str, Any]:
    mapping = dict(row)
    blob = mapping.get("pdf_blob")
    if blob is not None and not isinstance(blob, (bytes, bytearray)):
        mapping["pdf_blob"] = bytes(blob)
    elif isinstance(blob, bytearray):
        mapping["pdf_blob"] = bytes(blob)
    for field in ("user_profile_json", "notices_json"):
        if field in mapping:
            mapping[field] = _as_json_field(mapping[field])
    return mapping


def get_analysis_job(job_id: int, user_id: int | None = None) -> dict[str, Any] | None:
    init_persistence_tables()
    clauses = ["id = ?"]
    params: list[Any] = [int(job_id)]
    if user_id is not None:
        clauses.append("user_id = ?")
        params.append(int(user_id))
    sql = f"SELECT {_JOB_STATUS_COLUMNS} FROM analysis_jobs WHERE {' AND '.join(clauses)} LIMIT 1"
    with connect() as conn:
        row = conn.execute(adapt_sql(sql), tuple(params)).fetchone()
    return _row_to_job(row) if row else None


def get_active_analysis_job(user_id: int) -> dict[str, Any] | None:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT {_JOB_STATUS_COLUMNS} FROM analysis_jobs
                WHERE user_id = ? AND status IN ('queued', 'running')
                ORDER BY id DESC
                LIMIT 1
                """
            ),
            (int(user_id),),
        ).fetchone()
    return _row_to_job(row) if row else None


def get_latest_analysis_job(user_id: int) -> dict[str, Any] | None:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT {_JOB_STATUS_COLUMNS} FROM analysis_jobs
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT 1
                """
            ),
            (int(user_id),),
        ).fetchone()
    return _row_to_job(row) if row else None


def _drop_waiting_auto_search(user_id: int) -> bool:
    """The candidate asks for an analysis while their planned one still waits: it takes its place."""
    with connect() as conn:
        return bool(
            conn.execute(
                adapt_sql(
                    "DELETE FROM analysis_jobs WHERE user_id = ? AND status = 'queued' AND trigger_source = 'auto'"
                ),
                (int(user_id),),
            ).rowcount
        )


def enqueue_analysis_job(
    user_id: int,
    user_profile: dict[str, Any],
    *,
    job_provider: str,
    analysis_depth: str,
    cv_fingerprint: str,
    pdf_bytes: bytes | None = None,
    cv_text: str | None = None,
    extraction_method: str = "native",
    trigger_source: str = "ui",
) -> tuple[int | None, str]:
    """Store a ticket. Returns (job_id, error). error 'already' if one is active."""
    init_persistence_tables()
    try:
        require_ai(user_id)
    except AiClosed as closed:
        return None, str(closed)
    active = get_active_analysis_job(user_id)
    if active and not (trigger_source == "ui" and _drop_waiting_auto_search(user_id)):
        _notify_analysis_blocked(user_id, "Une analyse est déjà en cours.", user_profile)
        return int(active["id"]), "already"

    depth = analysis_depth if analysis_depth in ANALYSIS_DEPTH_POOL else "standard"
    pdf = bytes(pdf_bytes) if pdf_bytes else None
    text = _db_text(cv_text).strip()
    if pdf and len(pdf) > ANALYSIS_JOB_MAX_PDF_BYTES:
        _notify_analysis_blocked(user_id, "CV trop volumineux pour lancer l'analyse.", user_profile)
        return None, "pdf_too_large"
    if not pdf and not text:
        _notify_analysis_blocked(user_id, "CV manquant : l'analyse n'a pas pu démarrer.", user_profile)
        return None, "missing_cv"

    now = utc_now_iso()
    values = (
        int(user_id),
        now,
        str(job_provider or "all"),
        depth,
        int(ANALYSIS_DEPTH_POOL[depth]),
        int(ANALYSIS_DEPTH_TOP[depth]),
        _db_text(cv_fingerprint),
        text or None,
        _db_text(extraction_method or "native", "native"),
        pdf,
        _json_dumps(user_profile),
        trigger_source if trigger_source in {"ui", "auto"} else "ui",
        "En file d'attente",
    )
    insert_sql = """
        INSERT INTO analysis_jobs (
            user_id, status, created_at, job_provider, analysis_depth,
            matching_pool, matching_top, cv_fingerprint, cv_text,
            extraction_method, pdf_blob, user_profile_json, trigger_source,
            progress_percent, progress_label
        ) VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
    """
    with connect() as conn:
        if database_backend() == "postgres":
            row = conn.execute(
                insert_sql.replace("?", "%s") + " RETURNING id",
                values,
            ).fetchone()
            job_id = int(row["id"]) if row else 0
        else:
            cursor = conn.execute(insert_sql, values)
            job_id = int(cursor.lastrowid or 0)
    if job_id <= 0:
        _notify_analysis_blocked(user_id, "Impossible de mettre l'analyse en file.", user_profile)
        return None, "enqueue_failed"
    from services.analysis_worker import wake_analysis_worker

    wake_analysis_worker()
    try:
        from services.admin_events import record_analysis_started

        record_analysis_started(
            user_id=int(user_id),
            job_id=job_id,
            depth=depth,
            provider=str(job_provider or "all"),
            actor=user_profile if isinstance(user_profile, dict) else None,
        )
    except Exception:  # noqa: BLE001
        pass
    return job_id, ""


def _notify_analysis_blocked(user_id: int, reason: str, actor: dict[str, Any] | None) -> None:
    try:
        from services.admin_events import record_analysis_blocked

        record_analysis_blocked(
            user_id=int(user_id),
            reason=reason,
            actor=actor if isinstance(actor, dict) else None,
        )
    except Exception:  # noqa: BLE001
        pass


def update_analysis_job_progress(job_id: int, percent: int, label: str) -> None:
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE analysis_jobs
                SET progress_percent = ?, progress_label = ?
                WHERE id = ? AND status = 'running'
                """
            ),
            (max(0, min(99, int(percent))), _db_text(label)[:240], int(job_id)),
        )


def complete_analysis_job(
    job_id: int,
    *,
    analysis_id: int,
    notices: list[dict[str, str]],
) -> None:
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE analysis_jobs
                SET status = 'completed',
                    finished_at = ?,
                    progress_percent = 100,
                    progress_label = ?,
                    analysis_id = ?,
                    notices_json = ?,
                    pdf_blob = NULL,
                    error_message = NULL
                WHERE id = ?
                """
            ),
            (
                utc_now_iso(),
                "Analyse terminée",
                int(analysis_id),
                _json_dumps(notices),
                int(job_id),
            ),
        )
    try:
        from services.admin_events import record_analysis_finished

        record_analysis_finished(
            job_id=int(job_id),
            analysis_id=int(analysis_id),
            success=True,
            notices=notices,
        )
    except Exception:  # noqa: BLE001
        pass


def fail_analysis_job(job_id: int, error: str, notices: list[dict[str, str]] | None = None) -> None:
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE analysis_jobs
                SET status = 'failed',
                    finished_at = ?,
                    progress_percent = 100,
                    progress_label = ?,
                    error_message = ?,
                    notices_json = ?,
                    pdf_blob = NULL
                WHERE id = ?
                """
            ),
            (
                utc_now_iso(),
                "Analyse en échec",
                _db_text(error or "Analyse impossible")[:800],
                _json_dumps(notices or []),
                int(job_id),
            ),
        )
    try:
        from services.admin_events import record_analysis_finished

        record_analysis_finished(
            job_id=int(job_id),
            success=False,
            error=error or "Analyse impossible",
            notices=notices,
        )
    except Exception:  # noqa: BLE001
        pass


def keep_analysis_jobs_alive(job_ids: list[int]) -> None:
    """These analyses are still running: no other worker must start them again."""
    with connect() as conn:
        conn.cursor().executemany(
            adapt_sql("UPDATE analysis_jobs SET alive_at = ? WHERE id = ? AND status = 'running'"),
            [(utc_now_iso(), int(job_id)) for job_id in job_ids],
        )


def _requeue_stale_jobs(conn: Any) -> None:
    cutoff = (
        datetime.now(timezone.utc) - timedelta(seconds=ANALYSIS_JOB_STALE_SECONDS)
    ).replace(microsecond=0).isoformat()
    conn.execute(
        adapt_sql(
            """
            UPDATE analysis_jobs
            SET status = 'queued',
                started_at = NULL,
                progress_percent = 0,
                previewed_at = NULL,
                progress_label = 'Relancé après interruption'
            WHERE status = 'running'
              AND started_at IS NOT NULL
              AND COALESCE(alive_at, started_at) < ?
            """
        ),
        (cutoff,),
    )


def claim_next_analysis_job(*, planned: bool = True) -> dict[str, Any] | None:
    """Atomically take the oldest queued ticket. Safe for several workers.

    The searches planned by the candidates come after the analyses that someone is waiting for;
    ``planned`` False leaves them in the queue.
    """
    wanted = "" if planned else "AND trigger_source <> 'auto'"
    init_persistence_tables()
    now = utc_now_iso()
    if database_backend() == "postgres":
        with connect() as conn:
            _requeue_stale_jobs(conn)
            row = conn.execute(
                f"""
                UPDATE analysis_jobs
                SET status = 'running',
                    started_at = %s,
                    alive_at = %s,
                    progress_percent = 1,
                    progress_label = 'Démarrage…'
                WHERE id = (
                    SELECT id FROM analysis_jobs
                    WHERE status = 'queued' {wanted}
                    ORDER BY (trigger_source = 'auto'), id
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                RETURNING *
                """,
                (now, now),
            ).fetchone()
        return _row_to_job(row) if row else None

    with connect() as conn:
        _requeue_stale_jobs(conn)
        pending = conn.execute(
            f"""
            SELECT id FROM analysis_jobs WHERE status = 'queued' {wanted}
            ORDER BY (trigger_source = 'auto'), id LIMIT 1
            """
        ).fetchone()
        if not pending:
            return None
        job_id = int(pending["id"])
        updated = conn.execute(
            """
            UPDATE analysis_jobs
            SET status = 'running',
                started_at = ?,
                alive_at = ?,
                progress_percent = 1,
                progress_label = 'Démarrage…'
            WHERE id = ? AND status = 'queued'
            """,
            (now, now, job_id),
        )
        if int(getattr(updated, "rowcount", 0) or 0) == 0:
            return None
        row = conn.execute(
            "SELECT * FROM analysis_jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
    return _row_to_job(row) if row else None
