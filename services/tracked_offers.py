"""Offers a candidate follows by hand: found on a career site, or applied to elsewhere.

They live in ``analysis_results`` like the others, so the follow-ups, the weekly goal, the export and
the deletion of the account hold them too. One analysis per candidate, never run (``TRACKED_DEPTH``),
carries them.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from database import adapt_sql, connect
from persistence import (
    TRACKED_DEPTH,
    _applied_at,
    _db_text,
    _json_dumps,
    _sql_json_text,
    init_persistence_tables,
    job_offer_key,
    save_analysis,
    save_result_match,
    utc_now_iso,
)
from services.companies import CompanyError
from services.offer_store import keep_offer_texts, stored_offer

MAX_TRACKED = 500
MAX_AGE_DAYS = 730
_JOB_FIELDS = ("title", "company", "location", "url", "source", "contract_type", "published_at")

# The report of the offer is written when it is asked for.
_TO_COMPARE = {"score_pending": 1, "details_pending": 1}


def _holder(user_id: int) -> int:
    """The analysis that carries them. Its date moves on, so the yearly clean-up leaves it alone."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT id FROM analyses WHERE user_id = ? AND analysis_depth = ? ORDER BY id LIMIT 1"),
            (user_id, TRACKED_DEPTH),
        ).fetchone()
        if row:
            conn.execute(
                adapt_sql("UPDATE analyses SET created_at = ? WHERE id = ?"), (utc_now_iso(), int(row["id"]))
            )
            return int(row["id"])
    return save_analysis(user_id, {}, cv_fingerprint="", analysis_depth=TRACKED_DEPTH)


def _moment(applied_on: date | None) -> str:
    """When the application was sent: noon of the chosen day, now for today."""
    today = datetime.now(timezone.utc).date()
    if applied_on is None or applied_on >= today:
        return utc_now_iso()
    day = max(applied_on, today - timedelta(days=MAX_AGE_DAYS))
    return datetime.combine(day, time(12), timezone.utc).isoformat()


def track(
    user_id: int, job: dict[str, Any], status: str, *, applied_on: date | None = None, notes: str = ""
) -> dict[str, Any]:
    """Follow an offer. One the candidate already has, by its address, changes status instead of doubling."""
    init_persistence_tables()
    text = str(job.get("description") or "").strip()
    job = {name: str(job.get(name) or "").strip() for name in _JOB_FIELDS}
    # Without it, ``with_text`` looks for the text later.
    match = _TO_COMPARE if text else {"score_pending": 1}
    if text:
        job["description"] = text
    moment = _moment(applied_on if status != "saved" else None)
    applied_at, sent_on = _applied_at(status, moment)
    # Kept to apply to later: nothing was sent, by hand nor by the site.
    method = None if status == "saved" else "manual"
    with connect() as conn:
        found = statuses(user_id, [job["url"]]).get(job["url"]) if job["url"] else None
        if found:
            if status == "saved" and found["status"] not in ("new", "archived"):
                return found
            conn.execute(
                adapt_sql(
                    f"""
                    UPDATE analysis_results
                    SET {applied_at}, application_status = ?, status_updated_at = ?,
                        application_method = COALESCE(application_method, ?),
                        notes = CASE WHEN ? <> '' THEN ? ELSE notes END
                    WHERE id = ? AND user_id = ?
                    """
                ),
                (*sent_on, status, moment, method, notes, notes, found["result_id"], user_id),
            )
            return {"result_id": found["result_id"], "status": status}
        holder = _holder(user_id)
        count = conn.execute(
            adapt_sql("SELECT COUNT(*) AS n FROM analysis_results WHERE analysis_id = ?"), (holder,)
        ).fetchone()
        if int(count["n"]) >= MAX_TRACKED:
            raise CompanyError("company.error.too_many_saved")
        key = _db_text(job_offer_key(job))
        conn.execute(
            adapt_sql(
                """
                INSERT INTO analysis_results (
                    analysis_id, user_id, job_key, job_json, match_json, score,
                    application_status, status_updated_at, application_method, applied_at, notes
                ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                ON CONFLICT (analysis_id, job_key) DO UPDATE SET
                    application_status = excluded.application_status,
                    status_updated_at = excluded.status_updated_at,
                    application_method = excluded.application_method,
                    applied_at = excluded.applied_at
                """
            ),
            (
                holder, user_id, key, _json_dumps(job), _json_dumps(match),
                status, moment, method, sent_on[0] if sent_on else None, _db_text(notes),
            ),
        )
        row = conn.execute(
            adapt_sql("SELECT id FROM analysis_results WHERE analysis_id = ? AND job_key = ?"), (holder, key)
        ).fetchone()
    return {"result_id": int(row["id"]), "status": status}


def with_text(user_id: int, result: dict[str, Any]) -> dict[str, Any]:
    """The followed offer with its text, read the first time a letter is asked for: the AI needs it.

    The report of the offer then comes with it, so the candidate is asked about the missing skills.
    """
    from job_providers import _add_board_details

    job = dict(result.get("job") or {})
    if "description" in job:  # every offer of an analysis
        return result
    stored = stored_offer(str(job.get("url") or ""))
    if not stored:
        return result
    if not stored["description"] and stored["_details_url"]:
        _add_board_details([(stored, stored["_details_url"])])
        keep_offer_texts({stored["url"]: stored["description"]})
    if not stored["description"]:
        return result
    job["description"] = stored["description"]
    match = dict(_TO_COMPARE)
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE analysis_results SET job_json = ? WHERE id = ? AND user_id = ?"),
            (_json_dumps(job), int(result["result_id"]), user_id),
        )
        save_result_match(user_id, int(result["result_id"]), match)
    return {**result, "job": job, "match": match}


def untrack(user_id: int, result_id: int) -> None:
    """Only what the candidate added: the offers of an analysis stay in it."""
    with connect() as conn:
        deleted = conn.execute(
            adapt_sql(
                """
                DELETE FROM analysis_results
                WHERE id = ? AND user_id = ?
                  AND analysis_id IN (SELECT id FROM analyses WHERE user_id = ? AND analysis_depth = ?)
                """
            ),
            (result_id, user_id, user_id, TRACKED_DEPTH),
        )
    if not deleted.rowcount:
        raise CompanyError("api.offer_not_found", status=404)


def statuses(user_id: int, urls: list[str]) -> dict[str, dict[str, Any]]:
    """Where the candidate is with these offers, by address: the furthest step when several analyses had one."""
    if not urls:
        return {}
    url_sql = _sql_json_text("job_json", "url")
    marks = ", ".join("?" for _ in urls)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT id, application_status, {url_sql} AS url FROM analysis_results
                WHERE user_id = ? AND {url_sql} IN ({marks})
                ORDER BY CASE application_status
                    WHEN 'new' THEN 0 WHEN 'archived' THEN 1 WHEN 'saved' THEN 2 WHEN 'applied' THEN 3 ELSE 4 END, id
                """
            ),
            (user_id, *urls),
        ).fetchall()
    return {row["url"]: {"result_id": int(row["id"]), "status": row["application_status"]} for row in rows}
