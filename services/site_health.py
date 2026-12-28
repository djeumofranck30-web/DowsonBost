"""Is every part of the site running? Read from outside, so it says nothing about the people or the data."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone

from database import adapt_sql, connect
from observability import get_logger
from services.incident_alerts import backup_problem

logger = get_logger(__name__)

_KEY = "tasks_done"
# The scheduler passes every 15 to 60 minutes, and a collection of offers may take long.
TASKS_MAX_AGE_HOURS = 4
# An analysis starts within seconds when the worker runs.
QUEUE_MAX_AGE_MINUTES = 30
# Anyone can open the page: the database is not asked more often.
_CACHE_SECONDS = 30
_lock = threading.Lock()
_last: tuple[float, list[str]] | None = None


def record_tasks_done() -> None:
    """The planned tasks went to their end. Called by scripts/run_alerts.py."""
    done = {"at": datetime.now(timezone.utc).isoformat(), "backup": bool(backup_problem())}
    with connect() as conn:
        conn.execute(
            adapt_sql("INSERT INTO admin_settings (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value"),
            (_KEY, json.dumps(done)),
        )


def _find_problems() -> list[str]:
    now = datetime.now(timezone.utc)
    oldest = (now - timedelta(minutes=QUEUE_MAX_AGE_MINUTES)).replace(microsecond=0).isoformat()
    try:
        with connect() as conn:
            # Many analyses at once may wait longer: the queue is stuck when nothing moves either.
            stuck = conn.execute(
                adapt_sql(
                    "SELECT 1 FROM analysis_jobs WHERE status = 'queued' AND created_at < ? AND NOT EXISTS"
                    " (SELECT 1 FROM analysis_jobs WHERE started_at > ? OR alive_at > ? OR finished_at > ?) LIMIT 1"
                ),
                (oldest,) * 4,
            ).fetchone()
            row = conn.execute(adapt_sql("SELECT value FROM admin_settings WHERE name = ?"), (_KEY,)).fetchone()
    except Exception:  # noqa: BLE001
        logger.exception("Health check: the database does not answer")
        return ["database"]
    problems = ["analyses"] if stuck else []
    if row:  # a new site has none yet
        done = json.loads(row["value"])
        if now - datetime.fromisoformat(done["at"]) > timedelta(hours=TASKS_MAX_AGE_HOURS):
            problems.append("planned_tasks")
        elif done["backup"]:
            problems.append("backups")
    return problems


def site_problems() -> list[str]:
    global _last
    with _lock:
        if _last is None or time.monotonic() - _last[0] > _CACHE_SECONDS:
            _last = (time.monotonic(), _find_problems())
        return _last[1]
