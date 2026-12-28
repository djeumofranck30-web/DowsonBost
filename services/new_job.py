"""First weeks in a new job, until the end of the trial period. Only the person ever reads it.

The site suggests the end date in France (``frontend/src/lib/trial.ts``) and the person corrects it: the contract
prevails. One e-mail leaves, a week before that date, when the person wants it.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect
from email_service import email_configured
from observability import get_logger
from persistence import init_persistence_tables
from services.companies import CompanyError, notify, now_iso

logger = get_logger(__name__)

STEPS = ("contract", "papers", "people", "goals", "payslip", "health", "talk", "decision")
MOODS = 5
MAX_MOODS = 60
MAX_NOTE = 600
REMINDER_DAYS = 7


def ensure_new_job_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS new_jobs (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            company TEXT NOT NULL DEFAULT '',
            contract TEXT NOT NULL,
            status TEXT NOT NULL,
            started_on TEXT NOT NULL,
            contract_end TEXT NOT NULL DEFAULT '',
            trial_end TEXT NOT NULL DEFAULT '',
            steps_json TEXT NOT NULL DEFAULT '[]',
            moods_json TEXT NOT NULL DEFAULT '[]',
            ending TEXT NOT NULL DEFAULT '',
            remind INTEGER NOT NULL DEFAULT 1,
            reminded_at TEXT,
            created_at TEXT NOT NULL
        )
        """
    )


def _day(value: str, needed: bool = False) -> str:
    try:
        return date.fromisoformat(value).isoformat() if value or needed else ""
    except ValueError as exc:
        raise CompanyError("new_job.error.date") from exc


def _view(row: Any) -> dict[str, Any]:
    kept = ("title", "company", "contract", "status", "started_on", "contract_end", "trial_end", "ending", "created_at")
    return {
        **{key: row[key] for key in kept},
        "steps": json.loads(row["steps_json"]),
        "moods": json.loads(row["moods_json"]),
        "remind": bool(row["remind"]),
    }


def read(user_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT * FROM new_jobs WHERE user_id = ?"), (user_id,)).fetchone()
    return _view(row) if row else None


def _existing(user_id: int) -> dict[str, Any]:
    found = read(user_id)
    if not found:
        raise CompanyError("new_job.error.not_found", status=404)
    return found


def _set(user_id: int, **values: Any) -> dict[str, Any]:
    columns = ", ".join(f"{name} = ?" for name in values)
    with connect() as conn:
        conn.execute(adapt_sql(f"UPDATE new_jobs SET {columns} WHERE user_id = ?"), (*values.values(), user_id))
    return _existing(user_id)


def save(user_id: int, data: dict[str, Any]) -> dict[str, Any]:
    """A new job, or its dates corrected: what was ticked and written stays."""
    started = _day(data["started_on"], needed=True)
    contract_end, trial_end = _day(data["contract_end"]), _day(data["trial_end"])
    today = date.today()
    if not today - timedelta(days=366) <= date.fromisoformat(started) <= today + timedelta(days=366):
        raise CompanyError("new_job.error.start")
    if any(end and end < started for end in (contract_end, trial_end)):
        raise CompanyError("new_job.error.order")
    values = {
        "title": data["title"].strip(), "company": data["company"].strip(), "contract": data["contract"],
        "status": data["status"], "started_on": started, "contract_end": contract_end, "trial_end": trial_end,
        "remind": int(data["remind"]),
    }  # fmt: skip
    if not values["title"]:
        raise CompanyError("new_job.error.title")
    before = read(user_id)
    if before:
        # Another date is announced again.
        again = {"reminded_at": None} if before["trial_end"] != trial_end else {}
        return _set(user_id, **values, **again)
    values |= {"user_id": user_id, "created_at": now_iso()}
    with connect() as conn:
        conn.execute(
            adapt_sql(f"INSERT INTO new_jobs ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})"),
            tuple(values.values()),
        )
    return _existing(user_id)


def set_step(user_id: int, step: str, done: bool) -> dict[str, Any]:
    ticked = set(_existing(user_id)["steps"]) - {step} | ({step} if done else set())
    return _set(user_id, steps_json=json.dumps([name for name in STEPS if name in ticked]))


def add_mood(user_id: int, mood: int, note: str, today: str) -> dict[str, Any]:
    """One a day, in the date of the person: a second one replaces the first."""
    day = _day(today, needed=True)
    if abs((date.fromisoformat(day) - datetime.now(timezone.utc).date()).days) > 1:
        raise CompanyError("new_job.error.date")
    moods = [item for item in _existing(user_id)["moods"] if item["day"] != day]
    moods.append({"day": day, "mood": mood, "note": note.strip()})
    return _set(user_id, moods_json=json.dumps(moods[-MAX_MOODS:], ensure_ascii=False))


def set_ending(user_id: int, ending: str) -> dict[str, Any]:
    _existing(user_id)
    return _set(user_id, ending=ending)


def forget(user_id: int) -> None:
    with connect() as conn:
        conn.execute(adapt_sql("DELETE FROM new_jobs WHERE user_id = ?"), (user_id,))


def for_home(user_id: int) -> dict[str, Any] | None:
    """Home page: the job followed, or an accepted offer to start from."""
    job = read(user_id)
    if job:
        return None if job["ending"] else {key: job[key] for key in ("title", "company", "started_on", "trial_end", "moods")}
    recent = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT job_json FROM analysis_results
                WHERE user_id = ? AND application_status = 'offer' AND status_updated_at >= ?
                ORDER BY status_updated_at DESC LIMIT 1
                """
            ),
            (user_id, recent),
        ).fetchone()
    if not row:
        return None
    offer = json.loads(row["job_json"] or "{}")
    return {"title": str(offer.get("title") or ""), "company": str(offer.get("company") or ""), "started_on": "", "trial_end": "", "moods": []}


def run_due_trial_reminders() -> dict[str, int]:
    """A week before the end of the trial period, once. One failure never stops the others."""
    counts = {"sent": 0, "failed": 0}
    if not email_configured():
        logger.warning("Trial period reminders skipped: no e-mail service configured")
        return counts
    init_persistence_tables()
    today = date.today()
    with connect() as conn:
        due = conn.execute(
            adapt_sql(
                """
                SELECT * FROM new_jobs
                WHERE remind = 1 AND reminded_at IS NULL AND ending = '' AND trial_end >= ? AND trial_end <= ?
                """
            ),
            (today.isoformat(), (today + timedelta(days=REMINDER_DAYS)).isoformat()),
        ).fetchall()
    for row in due:
        counts["sent" if _remind(row) else "failed"] += 1
    return counts


def _remind(row: Any) -> bool:
    """Marked before sending: a stopped run must not write twice. Tried again when the e-mail did not leave."""
    user_id = int(row["user_id"])
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE new_jobs SET reminded_at = ? WHERE user_id = ?"), (now_iso(), user_id))
    end = date.fromisoformat(row["trial_end"])
    sent = notify(user_id, "trial_end", "/nouveau-poste", title=row["title"], date=f"{end:%d/%m/%Y}")
    if not sent:
        with connect() as conn:
            conn.execute(adapt_sql("UPDATE new_jobs SET reminded_at = NULL WHERE user_id = ?"), (user_id,))
    return sent
