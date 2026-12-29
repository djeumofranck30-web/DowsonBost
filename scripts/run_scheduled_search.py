#!/usr/bin/env python3
"""Queue the job searches planned by the candidates (called by scripts/run_scheduler.py).

The analysis worker runs them, several at once, after the analyses that someone is waiting for.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load_env() -> None:
    from config import load_env_file

    load_env_file(ROOT / ".env")


def main() -> int:
    _load_env()
    from api.serializers import public_user
    from auth import get_user_by_id, init_db
    from database import configure_database
    from observability import setup_logging
    from persistence import (
        get_active_cv_document,
        get_users_due_for_auto_search,
        log_scheduled_run,
        postpone_auto_search,
    )
    from services.features import is_open
    from services.minors import ai_allowed
    from services.analysis_queue import enqueue_analysis_job, get_active_analysis_job

    setup_logging()
    configure_database(
        os.environ.get("DATABASE_URL", ""),
        password=os.environ.get("DATABASE_PASSWORD", ""),
    )
    init_db()

    if not is_open("analysis"):
        print("Analyses closed by the administrators: nothing queued.")
        return 0
    due_users = get_users_due_for_auto_search()
    if not due_users:
        print("No users due for auto search.")
        return 0

    for row in due_users:
        user_id = int(row["user_id"])
        postpone_auto_search(
            user_id, row.get("auto_search_weekday", "daily"), int(row.get("auto_search_hour", 8))
        )
        user = get_user_by_id(user_id)
        if not user:
            continue
        if not ai_allowed(user_id):
            print(f"User {user_id}: skipped (age or agreement of a parent missing)")
            continue
        cv_doc = get_active_cv_document(user_id)
        if not cv_doc:
            log_scheduled_run(user_id, "skipped", error_message="No active CV", trigger_source="cron")
            print(f"User {user_id}: skipped (no CV)")
            continue
        if get_active_analysis_job(user_id):
            print(f"User {user_id}: skipped (an analysis is already running)")
            continue
        job_id, error = enqueue_analysis_job(
            user_id,
            {**public_user(user), "interface_language": str(user.get("preferred_language") or "fr")},
            job_provider=row.get("auto_search_provider") or "all",
            analysis_depth=row.get("auto_search_depth") or "standard",
            cv_fingerprint=cv_doc["fingerprint"],
            cv_text=cv_doc["extracted_text"],
            trigger_source="auto",
        )
        if error:
            log_scheduled_run(user_id, "failed", error_message=error, trigger_source="cron")
        print(f"User {user_id}: {error or f'queued (analysis job #{job_id})'}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
