"""Automatic deletion of old analyses, ``ANALYSIS_RETENTION_MONTHS`` after they were made."""

from __future__ import annotations

from calendar import monthrange
from datetime import datetime, timedelta, timezone

from constants import AI_CACHE_DAYS, ANALYSIS_RETENTION_MONTHS
from database import adapt_sql, connect
from persistence import init_persistence_tables

# An analysis holding an offer in any other status is kept: the candidate follows it.
_UNFOLLOWED_STATUSES = ("new", "archived")


def _months_before(moment: datetime, months: int) -> datetime:
    year, month0 = divmod(moment.year * 12 + moment.month - 1 - months, 12)
    last_day = monthrange(year, month0 + 1)[1]
    return moment.replace(year=year, month=month0 + 1, day=min(moment.day, last_day))


def purge_old_data(now: datetime | None = None) -> dict[str, int]:
    """Delete old analyses, old queue entries (they hold the CV text) and expired AI answers."""
    init_persistence_tables()
    moment = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    cutoff = _months_before(moment, ANALYSIS_RETENTION_MONTHS).isoformat()
    cache_cutoff = (moment - timedelta(days=AI_CACHE_DAYS)).isoformat()
    marks = ", ".join("?" for _ in _UNFOLLOWED_STATUSES)
    with connect() as conn:
        expired = conn.execute(
            adapt_sql(
                f"""
                SELECT a.id FROM analyses a
                WHERE a.created_at < ?
                  AND NOT EXISTS (
                      SELECT 1 FROM analysis_results r
                      WHERE r.analysis_id = a.id
                        AND (r.application_status NOT IN ({marks}) OR r.notes <> '')
                  )
                """
            ),
            (cutoff, *_UNFOLLOWED_STATUSES),
        ).fetchall()
        for row in expired:
            for sql in (
                "DELETE FROM analysis_results WHERE analysis_id = ?",
                "DELETE FROM analyses WHERE id = ?",
            ):
                conn.execute(adapt_sql(sql), (int(row["id"]),))
        jobs = conn.execute(
            adapt_sql(
                """
                DELETE FROM analysis_jobs
                WHERE status IN ('completed', 'failed') AND finished_at < ?
                """
            ),
            (cutoff,),
        ).rowcount
        answers = conn.execute(
            adapt_sql("DELETE FROM ai_cache WHERE created_at < ?"), (cache_cutoff,)
        ).rowcount
    return {"analyses": len(expired), "queue_entries": jobs, "ai_answers": answers}
