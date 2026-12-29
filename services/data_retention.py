"""Automatic deletion of old analyses, applications to companies, chats and reports."""

from __future__ import annotations

from calendar import monthrange
from datetime import datetime, timedelta, timezone
from typing import Any

from constants import (
    AI_CACHE_DAYS,
    ANALYSIS_RETENTION_MONTHS,
    COMPANY_RETENTION_MONTHS,
    JOURNAL_RETENTION_MONTHS,
    REPORT_RETENTION_MONTHS,
    SCHOOL_OUTCOME_MONTHS,
    SCHOOL_RETENTION_MONTHS,
)
from database import adapt_sql, connect
from persistence import init_persistence_tables
from services import admin_journal, help_desk, minors
from services.cv_files import delete_unused_cv_files

# An analysis holding an offer in any other status is kept: the candidate follows it.
_UNFOLLOWED_STATUSES = ("new", "archived")


def _months_before(moment: datetime, months: int) -> datetime:
    year, month0 = divmod(moment.year * 12 + moment.month - 1 - months, 12)
    last_day = monthrange(year, month0 + 1)[1]
    return moment.replace(year=year, month=month0 + 1, day=min(moment.day, last_day))


def _purge_company_data(conn: Any, cutoff: str, team_cutoff: str) -> tuple[int, int]:
    """Also the links to join a team that expired before ``team_cutoff``.

    Applications (they hold the CV text) and chats without any contact since ``cutoff``."""
    applications = conn.execute(
        adapt_sql(
            """
            DELETE FROM company_applications
            WHERE created_at < ? AND updated_at < ? AND NOT EXISTS (
                SELECT 1 FROM company_conversations k
                JOIN company_messages m ON m.conversation_id = k.id
                WHERE k.user_id = company_applications.user_id
                    AND k.company_id = company_applications.company_id AND m.created_at >= ?
            )
            """
        ),
        (cutoff, cutoff, cutoff),
    ).rowcount
    delete_unused_cv_files(conn)
    conn.execute(adapt_sql("DELETE FROM company_team_invitations WHERE expires_at < ?"), (team_cutoff,))
    conn.execute(adapt_sql("DELETE FROM company_invitations WHERE created_at < ?"), (cutoff,))
    conn.execute(adapt_sql("DELETE FROM company_pool WHERE created_at < ?"), (cutoff,))
    old_chats = """
        SELECT k.id FROM company_conversations k
        WHERE k.created_at < ? AND NOT EXISTS (
            SELECT 1 FROM company_messages m WHERE m.conversation_id = k.id AND m.created_at >= ?
        ) AND NOT EXISTS (
            SELECT 1 FROM company_applications a WHERE a.user_id = k.user_id AND a.company_id = k.company_id
        )
    """
    chats = [int(row["id"]) for row in conn.execute(adapt_sql(old_chats), (cutoff, cutoff)).fetchall()]
    for chat_id in chats:
        conn.execute(adapt_sql("DELETE FROM company_messages WHERE conversation_id = ?"), (chat_id,))
        conn.execute(adapt_sql("DELETE FROM company_conversations WHERE id = ?"), (chat_id,))
    return applications, len(chats)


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
        conn.execute(adapt_sql("DELETE FROM application_emails WHERE sent_at < ?"), (cutoff,))
        answers = conn.execute(
            adapt_sql("DELETE FROM ai_cache WHERE created_at < ?"), (cache_cutoff,)
        ).rowcount
        applications, chats = _purge_company_data(
            conn, _months_before(moment, COMPANY_RETENTION_MONTHS).isoformat(),
            _months_before(moment, 1).isoformat(),
        )
        conn.execute(
            adapt_sql(
                """
                DELETE FROM school_students WHERE joined_at < ? AND NOT EXISTS (
                    SELECT 1 FROM school_groups g WHERE g.id = school_students.group_id AND g.ends_on >= ?
                )
                """
            ),
            (
                _months_before(moment, SCHOOL_RETENTION_MONTHS).isoformat(),
                # The question at twelve months is still to be asked.
                _months_before(moment, SCHOOL_OUTCOME_MONTHS).date().isoformat(),
            ),
        )
        minors.purge_consents(conn, moment)
        for table in ("school_placements", "school_visits", "school_outcomes"):
            conn.execute(f"DELETE FROM {table} WHERE user_id NOT IN (SELECT user_id FROM school_students)")
        for table in ("recruitment_reviews", "site_reviews"):
            conn.execute(
                adapt_sql(f"DELETE FROM {table} WHERE updated_at < ?"),
                (_months_before(moment, COMPANY_RETENTION_MONTHS).isoformat(),),
            )
        # Not answered, or refused: the student may ask again.
        conn.execute(
            adapt_sql("DELETE FROM school_requests WHERE asked_at < ?"), (_months_before(moment, 2).isoformat(),)
        )
        conn.execute(
            adapt_sql("DELETE FROM signup_echoes WHERE created_at < ?"), ((moment - timedelta(days=2)).isoformat(),)
        )
        conn.execute(
            adapt_sql("DELETE FROM school_invitations WHERE created_at < ?"), (_months_before(moment, 3).isoformat(),)
        )
        conn.execute(
            adapt_sql("DELETE FROM school_events WHERE starts_at < ?"), (_months_before(moment, 12).isoformat(),)
        )
        conn.execute(
            adapt_sql("DELETE FROM school_notes WHERE created_at < ?"),
            (_months_before(moment, SCHOOL_RETENTION_MONTHS).isoformat(),),
        )
        conn.execute(adapt_sql("DELETE FROM school_join_codes WHERE expires_at < ?"), (moment.isoformat(),))
        conn.execute(
            adapt_sql("DELETE FROM school_shares WHERE shared_at < ?"),
            (_months_before(moment, SCHOOL_RETENTION_MONTHS).isoformat(),),
        )
        reports = conn.execute(
            adapt_sql("DELETE FROM content_reports WHERE decided_at <> '' AND decided_at < ?"),
            (_months_before(moment, REPORT_RETENTION_MONTHS).isoformat(),),
        ).rowcount
        journal = admin_journal.purge(conn, _months_before(moment, JOURNAL_RETENTION_MONTHS).isoformat())
        help_desk.resolve_forgotten(conn, moment)
    return {
        "journal": journal,
        "analyses": len(expired),
        "queue_entries": jobs,
        "ai_answers": answers,
        "company_applications": applications,
        "company_chats": chats,
        "reports": reports,
    }
