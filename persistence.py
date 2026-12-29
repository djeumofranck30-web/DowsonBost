"""Persist analyses, job tracking, notification settings and CV documents."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from constants import ANALYSIS_DEPTH_FORMER, OFFER_WATCH_INTERVAL_HOURS, SUPPORT_INBOX_SIZE
from database import adapt_sql, connect, database_backend, existing_columns, like_words, lock_schema_changes
from same_offer import offer_identities, offer_links

APPLICATION_STATUSES = (
    "new",
    "saved",
    "applied",
    "interview",
    "offer",
    "rejected",
    "archived",
)

APPLICATION_METHODS = (
    "manual",
    "auto_email",
    "auto_prepared",
    # Sent by the app, then refused by the mail server of the recruiter.
    "auto_refused",
)

_APPLIED_HISTORY_STATUSES = ("applied", "interview", "offer")
# The candidate has dealt with these offers: applied, refused or not interested.
HANDLED_STATUSES = (*_APPLIED_HISTORY_STATUSES, "rejected", "archived")
HOME_OFFER_DAYS = 14
FOLLOWUP_AFTER_DAYS = 7
# Depth of the analysis that holds the offers a candidate follows by hand (services/tracked_offers.py).
# It was never run: it is left out of the lists of analyses and of the scores.
TRACKED_DEPTH = "suivi"
NOT_TRACKED = f"COALESCE(a.analysis_depth, '') <> '{TRACKED_DEPTH}'"
SCORED_RESULTS = f"analysis_id NOT IN (SELECT id FROM analyses WHERE analysis_depth = '{TRACKED_DEPTH}')"
_COMPANY_STOPWORDS = {
    "sas",
    "sarl",
    "sa",
    "inc",
    "ltd",
    "llc",
    "group",
    "groupe",
    "france",
    "the",
}

AUTO_SEARCH_WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
    "daily",
)

_ALERT_FREQUENCIES = ("after_search", "daily", "weekly")

_SAFE_TABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# Child rows first so foreign keys never block the users row.
_USER_OWNED_TABLES = (
    "analysis_results",
    "scheduled_runs",
    "analyses",
    "cv_documents",
    "user_notification_settings",
    "password_reset_tokens",
    "password_reset_codes",
    "user_connected_accounts",
    "llm_usage",
    "support_messages",
    "support_conversations",
    "user_profile_photos",
    "analysis_jobs",
    "ai_cache",
    "application_sendings",
    "application_emails",
    "push_devices",
)

_PERSISTENCE_SCHEMA_KEY = (
    "analyses_v1",
    "analysis_results_v3",
    "user_notification_settings_v1",
    "scheduled_runs_v1",
    "cv_documents_v1",
    "user_connected_accounts_v2",
    "llm_usage_v1",
    "support_messages_v2",
    "support_conversations_v1",
    "user_profile_photos_v1",
    "analysis_jobs_v1",
    "notification_settings_v6",
    "admin_events_v2",
    "ai_cache_v1",
    "companies_v9",
    "two_factor_v1",
    "admin_members_v1",
    "admin_settings_v1",
    "admin_journal_v1",
    "career_sites_v1",
    "help_desk_v1",
    "testimonials_v1",
    "application_sendings_v1",
    "application_emails_v1",
    "push_devices_v2",
    "schools_v6",
    "school_agreements_v1",
    "recommendations_v1",
    "offers_accessible_v1",
    "travel_v1",
    "interview_practices_v1",
    "new_jobs_v1",
    "referrals_v1",
    "site_reviews_v1",
)
_AUDIT_TABLES = frozenset({"admin_events"})

_persistence_initialized_for: tuple[str, ...] | None = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_company_name(company: str) -> str:
    """Fold a company name so 'Foo SAS' and 'Foo' count as the same employer."""
    raw = unicodedata.normalize("NFKD", str(company or ""))
    folded = "".join(char for char in raw if not unicodedata.combining(char)).lower()
    folded = re.sub(r"[^a-z0-9]+", " ", folded)
    parts = [part for part in folded.split() if part and part not in _COMPANY_STOPWORDS]
    return " ".join(parts)


def _parse_iso_datetime(value: str | None) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def job_offer_key(job: dict[str, Any]) -> str:
    url = str(job.get("url") or "").strip()
    if url:
        payload = url
    else:
        payload = "|".join(
            str(job.get(field, "")).strip().lower()
            for field in ("title", "company", "location")
        )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:40]


def _create_analyses_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analyses (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                cv_fingerprint TEXT NOT NULL,
                cv_text TEXT NOT NULL,
                extraction_method TEXT NOT NULL,
                criteria_json TEXT NOT NULL,
                user_profile_snapshot TEXT NOT NULL,
                target_job_title TEXT NOT NULL,
                search_plan_json TEXT NOT NULL,
                filter_stats_json TEXT NOT NULL,
                jobs_found INTEGER NOT NULL,
                jobs_raw INTEGER NOT NULL,
                search_strategy TEXT,
                search_query_used TEXT,
                job_provider TEXT NOT NULL,
                analysis_depth TEXT NOT NULL DEFAULT 'standard',
                status TEXT NOT NULL DEFAULT 'completed'
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS analyses_user_created_idx
            ON analyses (user_id, created_at DESC)
            """
        )
        return

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            cv_fingerprint TEXT NOT NULL,
            cv_text TEXT NOT NULL,
            extraction_method TEXT NOT NULL,
            criteria_json TEXT NOT NULL,
            user_profile_snapshot TEXT NOT NULL,
            target_job_title TEXT NOT NULL,
            search_plan_json TEXT NOT NULL,
            filter_stats_json TEXT NOT NULL,
            jobs_found INTEGER NOT NULL,
            jobs_raw INTEGER NOT NULL,
            search_strategy TEXT,
            search_query_used TEXT,
            job_provider TEXT NOT NULL,
            analysis_depth TEXT NOT NULL DEFAULT 'standard',
            status TEXT NOT NULL DEFAULT 'completed',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS analyses_user_created_idx
        ON analyses (user_id, created_at DESC)
        """
    )


def _create_analysis_results_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analysis_results (
                id SERIAL PRIMARY KEY,
                analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                job_key TEXT NOT NULL,
                job_json TEXT NOT NULL,
                match_json TEXT NOT NULL,
                score INTEGER NOT NULL,
                application_status TEXT NOT NULL DEFAULT 'new',
                status_updated_at TEXT,
                notes TEXT NOT NULL DEFAULT '',
                cover_letter_text TEXT,
                adapted_cv_text TEXT,
                documents_generated_at TEXT,
                UNIQUE (analysis_id, job_key)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS ar_user_status_score_idx
            ON analysis_results (user_id, application_status, score DESC)
            """
        )
        return

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS analysis_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            job_key TEXT NOT NULL,
            job_json TEXT NOT NULL,
            match_json TEXT NOT NULL,
            score INTEGER NOT NULL,
            application_status TEXT NOT NULL DEFAULT 'new',
            status_updated_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            cover_letter_text TEXT,
            adapted_cv_text TEXT,
            documents_generated_at TEXT,
            UNIQUE (analysis_id, job_key),
            FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS ar_user_status_score_idx
        ON analysis_results (user_id, application_status, score DESC)
        """
    )


def _create_user_notification_settings_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_notification_settings (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                email_alerts_enabled INTEGER NOT NULL DEFAULT 0,
                alert_min_score INTEGER NOT NULL DEFAULT 70,
                alert_frequency TEXT NOT NULL DEFAULT 'after_search',
                last_alert_sent_at TEXT,
                auto_search_enabled INTEGER NOT NULL DEFAULT 0,
                auto_search_weekday TEXT NOT NULL DEFAULT 'daily',
                auto_search_hour INTEGER NOT NULL DEFAULT 8,
                auto_search_provider TEXT NOT NULL DEFAULT 'all',
                auto_search_depth TEXT NOT NULL DEFAULT 'standard',
                last_auto_search_at TEXT,
                next_auto_search_at TEXT,
                auto_search_daily_limit INTEGER NOT NULL DEFAULT 10,
                followup_emails_enabled INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        return

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_notification_settings (
            user_id INTEGER PRIMARY KEY,
            email_alerts_enabled INTEGER NOT NULL DEFAULT 0,
            alert_min_score INTEGER NOT NULL DEFAULT 70,
            alert_frequency TEXT NOT NULL DEFAULT 'after_search',
            last_alert_sent_at TEXT,
            auto_search_enabled INTEGER NOT NULL DEFAULT 0,
            auto_search_weekday TEXT NOT NULL DEFAULT 'daily',
            auto_search_hour INTEGER NOT NULL DEFAULT 8,
            auto_search_provider TEXT NOT NULL DEFAULT 'all',
            auto_search_depth TEXT NOT NULL DEFAULT 'standard',
            last_auto_search_at TEXT,
            next_auto_search_at TEXT,
            auto_search_daily_limit INTEGER NOT NULL DEFAULT 10,
            followup_emails_enabled INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )


def _migrate_notification_settings_columns(conn: Any) -> None:
    cols = existing_columns(conn, "user_notification_settings")
    extras = (
        ("auto_search_daily_limit", "INTEGER NOT NULL DEFAULT 10"),
        ("followup_emails_enabled", "INTEGER NOT NULL DEFAULT 0"),
        ("watch_enabled", "INTEGER NOT NULL DEFAULT 0"),
        ("watch_min_score", "INTEGER NOT NULL DEFAULT 75"),
        ("watch_interval_hours", "INTEGER NOT NULL DEFAULT 24"),
        ("next_watch_at", "TEXT"),
        ("company_offers_enabled", "INTEGER NOT NULL DEFAULT 0"),
        # « Ma semaine », see services/my_week.py. 0: no goal chosen.
        ("weekly_goal", "INTEGER NOT NULL DEFAULT 0"),
        ("week_summary_enabled", "INTEGER NOT NULL DEFAULT 0"),
        ("last_week_summary_at", "TEXT"),
        # Recruiters and schools, see services/company_week.py and services/school_week.py.
        ("company_week_off", "INTEGER NOT NULL DEFAULT 0"),
        # Last day a recruiter was reminded of the people to write to again, see ``talent_pool``.
        ("pool_told_on", "TEXT NOT NULL DEFAULT ''"),
        # The secret address of the calendar, see ``calendar_feed``. 0: turned off.
        ("calendar_version", "INTEGER NOT NULL DEFAULT 0"),
    )
    for column, typedef in extras:
        if column in cols:
            continue
        if database_backend() == "postgres":
            conn.execute(
                f"ALTER TABLE user_notification_settings ADD COLUMN IF NOT EXISTS {column} {typedef}"
            )
        else:
            conn.execute(
                f"ALTER TABLE user_notification_settings ADD COLUMN {column} {typedef}"
            )


def _create_scheduled_runs_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scheduled_runs (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                analysis_id INTEGER REFERENCES analyses(id) ON DELETE SET NULL,
                error_message TEXT,
                trigger_source TEXT NOT NULL DEFAULT 'cron'
            )
            """
        )
        return

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS scheduled_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            analysis_id INTEGER,
            error_message TEXT,
            trigger_source TEXT NOT NULL DEFAULT 'cron',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE SET NULL
        )
        """
    )


def _create_cv_documents_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cv_documents (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                fingerprint TEXT NOT NULL,
                extracted_text TEXT NOT NULL,
                criteria_json TEXT,
                uploaded_at TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                UNIQUE (user_id, fingerprint)
            )
            """
        )
        return

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cv_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            fingerprint TEXT NOT NULL,
            extracted_text TEXT NOT NULL,
            criteria_json TEXT,
            uploaded_at TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            UNIQUE (user_id, fingerprint),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
        )


def _create_user_connected_accounts_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_connected_accounts (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                provider TEXT NOT NULL,
                account_email TEXT NOT NULL DEFAULT '',
                profile_url TEXT NOT NULL DEFAULT '',
                connected_at TEXT NOT NULL,
                UNIQUE (user_id, provider)
            )
            """
        )
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_connected_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            provider TEXT NOT NULL,
            account_email TEXT NOT NULL DEFAULT '',
            profile_url TEXT NOT NULL DEFAULT '',
            connected_at TEXT NOT NULL,
            UNIQUE (user_id, provider),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )


def _migrate_user_connected_accounts_columns(conn: Any) -> None:
    cols = existing_columns(conn, "user_connected_accounts")
    if not cols or "profile_url" in cols:
        return
    if database_backend() == "postgres":
        conn.execute(
            "ALTER TABLE user_connected_accounts ADD COLUMN IF NOT EXISTS profile_url TEXT NOT NULL DEFAULT ''"
        )
        return
    conn.execute(
        "ALTER TABLE user_connected_accounts ADD COLUMN profile_url TEXT NOT NULL DEFAULT ''"
    )


def _create_support_messages_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS support_messages (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                sender_role TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL,
                read_at TEXT,
                admin_id INTEGER,
                admin_email TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS support_messages_user_created_idx
            ON support_messages (user_id, created_at ASC, id ASC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS support_messages_unread_idx
            ON support_messages (user_id, sender_role, read_at)
            """
        )
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS support_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            sender_role TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            read_at TEXT,
            admin_id INTEGER,
            admin_email TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS support_messages_user_created_idx
        ON support_messages (user_id, created_at ASC, id ASC)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS support_messages_unread_idx
        ON support_messages (user_id, sender_role, read_at)
        """
    )


def _create_support_conversations_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS support_conversations (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL DEFAULT 'user'
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS support_conversations_user_idx
            ON support_conversations (user_id, created_at DESC, id DESC)
            """
        )
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS support_conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL DEFAULT 'user',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS support_conversations_user_idx
        ON support_conversations (user_id, created_at DESC, id DESC)
        """
    )


def _migrate_support_conversations(conn: Any) -> None:
    """Add conversation threads and attach existing messages to one thread per user."""
    _create_support_conversations_table(conn)
    cols = existing_columns(conn, "support_messages")
    if "conversation_id" not in cols:
        if database_backend() == "postgres":
            conn.execute(
                "ALTER TABLE support_messages ADD COLUMN IF NOT EXISTS conversation_id INTEGER"
            )
        else:
            conn.execute("ALTER TABLE support_messages ADD COLUMN conversation_id INTEGER")
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS support_messages_conversation_idx
        ON support_messages (conversation_id, created_at ASC, id ASC)
        """
    )
    pending = conn.execute(
        adapt_sql(
            """
            SELECT DISTINCT user_id
            FROM support_messages
            WHERE conversation_id IS NULL
            """
        )
    ).fetchall()
    for row in pending:
        user_id = int(row["user_id"])
        created_at = utc_now_iso()
        if database_backend() == "postgres":
            created = conn.execute(
                adapt_sql(
                    """
                    INSERT INTO support_conversations (user_id, created_at, created_by)
                    VALUES (?, ?, ?)
                    RETURNING id
                    """
                ),
                (user_id, created_at, "user"),
            ).fetchone()
            conversation_id = int(created["id"])
        else:
            cur = conn.execute(
                adapt_sql(
                    """
                    INSERT INTO support_conversations (user_id, created_at, created_by)
                    VALUES (?, ?, ?)
                    """
                ),
                (user_id, created_at, "user"),
            )
            conversation_id = int(cur.lastrowid)
        conn.execute(
            adapt_sql(
                """
                UPDATE support_messages
                SET conversation_id = ?
                WHERE user_id = ? AND conversation_id IS NULL
                """
            ),
            (conversation_id, user_id),
        )


def _create_user_profile_photos_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_profile_photos (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                mime_type TEXT NOT NULL,
                image_data BYTEA NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_profile_photos (
            user_id INTEGER PRIMARY KEY,
            mime_type TEXT NOT NULL,
            image_data BLOB NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )


def _create_application_sendings_table(conn: Any) -> None:
    """Applications e-mailed in the last 24 hours, to limit them. Older rows are deleted."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS application_sendings (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            sent_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS application_sendings_user_idx ON application_sendings (user_id, sent_at)"
    )


def _create_application_emails_table(conn: Any) -> None:
    """E-mails sent to recruiters. ``state``: empty while watched, then « arrived » or « refused »."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS application_emails (
            message_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            result_id INTEGER NOT NULL,
            to_email TEXT NOT NULL,
            sent_at TEXT NOT NULL,
            checked_at TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS application_emails_state_idx ON application_emails (state, sent_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS application_emails_address_idx ON application_emails (to_email)")
    conn.execute("CREATE INDEX IF NOT EXISTS application_emails_user_idx ON application_emails (user_id)")


def _migrate_analysis_results_columns(conn: Any) -> None:
    cols = existing_columns(conn, "analysis_results")
    guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
    for column in (
        "application_method",
        # CV of an application made on the site of the offer: original or adapted.
        "applied_cv",
        "followup_sent_at",
        "interview_prep_json",
        "confirmed_skills_json",
        "sending_at",
        # First day of the application: ``status_updated_at`` also moves with a follow-up or an answer.
        "applied_at",
    ):
        if column not in cols:
            conn.execute(f"ALTER TABLE analysis_results ADD COLUMN {guard}{column} TEXT")


def _create_analysis_jobs_table(conn: Any) -> None:
    """Queue of CV analyses: click stores a ticket, a worker runs the matching."""
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analysis_jobs (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                job_provider TEXT NOT NULL,
                analysis_depth TEXT NOT NULL DEFAULT 'standard',
                matching_pool INTEGER NOT NULL,
                matching_top INTEGER NOT NULL,
                cv_fingerprint TEXT NOT NULL DEFAULT '',
                cv_text TEXT,
                extraction_method TEXT NOT NULL DEFAULT 'native',
                pdf_blob BYTEA,
                user_profile_json TEXT NOT NULL,
                trigger_source TEXT NOT NULL DEFAULT 'ui',
                progress_percent INTEGER NOT NULL DEFAULT 0,
                progress_label TEXT NOT NULL DEFAULT '',
                error_message TEXT,
                analysis_id INTEGER,
                notices_json TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS analysis_jobs_status_idx
            ON analysis_jobs (status, id)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS analysis_jobs_user_idx
            ON analysis_jobs (user_id, created_at DESC)
            """
        )
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS analysis_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            job_provider TEXT NOT NULL,
            analysis_depth TEXT NOT NULL DEFAULT 'standard',
            matching_pool INTEGER NOT NULL,
            matching_top INTEGER NOT NULL,
            cv_fingerprint TEXT NOT NULL DEFAULT '',
            cv_text TEXT,
            extraction_method TEXT NOT NULL DEFAULT 'native',
            pdf_blob BLOB,
            user_profile_json TEXT NOT NULL,
            trigger_source TEXT NOT NULL DEFAULT 'ui',
            progress_percent INTEGER NOT NULL DEFAULT 0,
            progress_label TEXT NOT NULL DEFAULT '',
            error_message TEXT,
            analysis_id INTEGER,
            notices_json TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS analysis_jobs_status_idx
        ON analysis_jobs (status, id)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS analysis_jobs_user_idx
        ON analysis_jobs (user_id, created_at DESC)
        """
    )


def _migrate_analysis_jobs_columns(conn: Any) -> None:
    # When the first ranking, without AI, was tried (services/quick_ranking.py).
    if "previewed_at" not in existing_columns(conn, "analysis_jobs"):
        guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
        conn.execute(f"ALTER TABLE analysis_jobs ADD COLUMN {guard}previewed_at TEXT")
    # Last sign of life of the worker running it (services/analysis_worker.py).
    if "alive_at" not in existing_columns(conn, "analysis_jobs"):
        guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
        conn.execute(f"ALTER TABLE analysis_jobs ADD COLUMN {guard}alive_at TEXT")


def _create_ai_cache_table(conn: Any) -> None:
    """AI answers kept per candidate (see services/ai_cache.py)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_cache (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            cache_key TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, cache_key)
        )
        """
    )


def init_persistence_tables() -> None:
    """Create persistence tables once per process."""
    global _persistence_initialized_for
    if _persistence_initialized_for == _PERSISTENCE_SCHEMA_KEY:
        return
    with connect() as conn:
        lock_schema_changes(conn)
        _create_analyses_table(conn)
        _create_analysis_results_table(conn)
        _migrate_analysis_results_columns(conn)
        _create_user_notification_settings_table(conn)
        _migrate_notification_settings_columns(conn)
        _create_scheduled_runs_table(conn)
        _create_cv_documents_table(conn)
        _create_user_connected_accounts_table(conn)
        _migrate_user_connected_accounts_columns(conn)
        _create_support_messages_table(conn)
        _migrate_support_conversations(conn)
        _create_user_profile_photos_table(conn)
        _create_application_sendings_table(conn)
        _create_application_emails_table(conn)
        _create_analysis_jobs_table(conn)
        _migrate_analysis_jobs_columns(conn)
        _create_ai_cache_table(conn)
        from services.llm_usage import ensure_llm_usage_table
        from services.admin_events import ensure_admin_events_table
        from services.admin_journal import ensure_journal_table
        from services.admin_team import ensure_admin_team_table
        from services.ai_costs import ensure_admin_settings_table
        from services.career_sites import ensure_career_sites_table
        from services.companies import ensure_company_tables
        from services.company_images import ensure_company_image_table
        from services.company_showcase import ensure_showcase_tables
        from services.company_api import ensure_api_tables
        from services.company_team import ensure_team_tables
        from services.cv_files import ensure_cv_file_table
        from services.help_desk import ensure_help_desk_tables
        from services.offer_store import ensure_offer_tables
        from services.interview_practice import ensure_practice_table
        from services.minors import ensure_consent_table
        from services.new_job import ensure_new_job_table
        from services.push import ensure_push_table
        from services.recommendations import ensure_recommendation_tables
        from services.recruitment_reviews import ensure_review_table
        from services.referrals import ensure_referral_tables
        from services.reports import ensure_report_table
        from services.offer_proposals import ensure_proposal_table
        from services.school_agreements import ensure_agreement_table
        from services.schools import ensure_school_tables
        from services.site_reviews import ensure_site_review_table
        from services.talent_pool import ensure_pool_table
        from services.testimonials import ensure_testimonials_table
        from services.travel import ensure_travel_table
        from services.two_factor import ensure_two_factor_table
        from services.video_rooms import ensure_room_tables

        ensure_llm_usage_table(conn)
        ensure_admin_events_table(conn)
        ensure_company_tables(conn)
        ensure_company_image_table(conn)
        ensure_showcase_tables(conn)
        ensure_team_tables(conn)
        ensure_api_tables(conn)
        ensure_pool_table(conn)
        ensure_room_tables(conn)
        ensure_school_tables(conn)
        ensure_agreement_table(conn)
        ensure_proposal_table(conn)
        ensure_recommendation_tables(conn)
        ensure_travel_table(conn)
        ensure_practice_table(conn)
        ensure_consent_table(conn)
        ensure_new_job_table(conn)
        ensure_referral_tables(conn)
        ensure_cv_file_table(conn)
        ensure_offer_tables(conn)
        ensure_report_table(conn)
        ensure_review_table(conn)
        ensure_two_factor_table(conn)
        ensure_push_table(conn)
        ensure_admin_team_table(conn)
        ensure_admin_settings_table(conn)
        ensure_journal_table(conn)
        ensure_career_sites_table(conn)
        ensure_help_desk_tables(conn)
        ensure_testimonials_table(conn)
        ensure_site_review_table(conn)
        _ = existing_columns(conn, "analyses")
    _persistence_initialized_for = _PERSISTENCE_SCHEMA_KEY


def _table_exists(conn: Any, table: str) -> bool:
    if not _SAFE_TABLE_NAME.match(table):
        return False
    if database_backend() == "postgres":
        row = conn.execute(
            """
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = %s
            """,
            (table,),
        ).fetchone()
        return bool(row)
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return bool(row)


def _tables_with_user_id_column(conn: Any) -> list[str]:
    names: list[str] = []
    if database_backend() == "postgres":
        rows = conn.execute(
            """
            SELECT table_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND column_name = 'user_id'
            """
        ).fetchall()
        for row in rows:
            name = str(row["table_name"])
            if _SAFE_TABLE_NAME.match(name):
                names.append(name)
        return names
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    for row in rows:
        name = str(row["name"])
        if not _SAFE_TABLE_NAME.match(name):
            continue
        if "user_id" in existing_columns(conn, name):
            names.append(name)
    return names


def delete_all_user_data(conn: Any, user_id: int, email: str) -> None:
    """Erase every row owned by this user. Caller must then delete the users row.

    The admin log keeps what happened and when, without anything about the person:
    messages and payloads can hold a name, a support message or a recruiter address.
    Refused logins are only linked to the account by their e-mail.
    """
    from services.companies import delete_company_links
    from services.reports import forget_account

    if _table_exists(conn, "companies"):
        delete_company_links(conn, user_id)
    if _table_exists(conn, "content_reports"):
        forget_account(conn, user_id)
    if _table_exists(conn, "admin_journal"):
        from services import admin_journal

        admin_journal.forget_account(conn, user_id)
    if _table_exists(conn, "school_students"):
        for table in ("school_students", "school_visits", "school_placements", "school_outcomes"):
            conn.execute(adapt_sql(f"DELETE FROM {table} WHERE school_id = ?"), (user_id,))
    if _table_exists(conn, "referrals"):
        conn.execute(adapt_sql("DELETE FROM referrals WHERE referrer_id = ?"), (user_id,))
    if _table_exists(conn, "recommendations"):
        conn.execute(adapt_sql("DELETE FROM recommendations WHERE recommender_id = ?"), (user_id,))
    deleted: set[str] = set()
    for table in _USER_OWNED_TABLES:
        if not _table_exists(conn, table):
            continue
        conn.execute(adapt_sql(f"DELETE FROM {table} WHERE user_id = ?"), (user_id,))
        deleted.add(table)
    for table in _tables_with_user_id_column(conn):
        if table in deleted or table == "users" or table in _AUDIT_TABLES:
            continue
        conn.execute(adapt_sql(f"DELETE FROM {table} WHERE user_id = ?"), (user_id,))
    if _table_exists(conn, "admin_events"):
        conn.execute(
            adapt_sql(
                """
                UPDATE admin_events
                SET user_id = NULL, user_email = '', user_name = 'Compte supprimé',
                    message = '', payload_json = NULL
                WHERE user_id = ? OR (user_email <> '' AND LOWER(user_email) = LOWER(?))
                """
            ),
            (user_id, (email or "").strip()),
        )


def _delete_users_by_id_or_email(conn: Any, user_id: int, email: str) -> None:
    conn.execute(adapt_sql("DELETE FROM users WHERE id = ?"), (user_id,))
    cleaned = (email or "").strip()
    if cleaned:
        conn.execute(
            adapt_sql("DELETE FROM users WHERE LOWER(email) = LOWER(?)"),
            (cleaned,),
        )


def release_user_identity(conn: Any, user_id: int, email: str) -> None:
    """Remove owned rows and the users identity so the e-mail can be registered again.

    The recruiters of a company go away with the account that created it.
    """
    if _table_exists(conn, "company_members"):
        from services.company_team import member_accounts

        for member_id, member_email in member_accounts(conn, user_id):
            release_user_identity(conn, member_id, member_email)
    delete_all_user_data(conn, user_id, email)
    try:
        _delete_users_by_id_or_email(conn, user_id, email)
    except Exception:
        if database_backend() != "sqlite":
            raise
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            delete_all_user_data(conn, user_id, email)
            _delete_users_by_id_or_email(conn, user_id, email)
        finally:
            conn.execute("PRAGMA foreign_keys = ON")


def strip_nul_bytes(value: Any) -> Any:
    """Remove U+0000. PostgreSQL rejects NUL bytes in text and JSON columns."""
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.replace(b"\x00", b"")
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {strip_nul_bytes(key): strip_nul_bytes(item) for key, item in value.items()}
    if isinstance(value, list):
        return [strip_nul_bytes(item) for item in value]
    if isinstance(value, tuple):
        return tuple(strip_nul_bytes(item) for item in value)
    return value


def _db_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value).replace("\x00", "")


def _json_dumps(value: Any) -> str:
    return json.dumps(strip_nul_bytes(value), ensure_ascii=False, sort_keys=True)


def _json_loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default if default is not None else {}
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default if default is not None else {}


_JSON_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _sql_json_text(column: str, key: str) -> str:
    """SQL snippet that reads a top-level JSON string field on SQLite and Postgres."""
    if not _JSON_KEY_RE.match(key) or not _JSON_KEY_RE.match(column.replace(".", "_")):
        raise ValueError("invalid json extract identifier")
    if database_backend() == "postgres":
        return f"({column}::json)->>'{key}'"
    return f"json_extract({column}, '$.{key}')"


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def job_card_preview(job: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only the fields needed to render a collapsed job card."""
    data = job or {}
    preview = {
        "title": data.get("title") or "",
        "company": data.get("company") or "",
        "location": data.get("location") or "",
        "url": data.get("url") or "",
        "source": data.get("source") or "",
        "published_at": data.get("published_at") or "",
        "contract_type": data.get("contract_type") or "",
        "inferred_contract": data.get("inferred_contract") or "",
        "company_url": data.get("company_url") or "",
        "listing_kind": data.get("listing_kind") or "",
        "apply_url": data.get("apply_url") or "",
        "other_sources": data.get("other_sources") or [],
        "offline": bool(data.get("offline")),
    }
    email = str(data.get("recruiter_email") or "").strip()
    if email:
        preview["recruiter_email"] = email
        preview["recruiter_email_source"] = str(data.get("recruiter_email_source") or "")
        preview["recruiter_email_resolved"] = True
    return preview


def match_card_preview(
    match: dict[str, Any] | None,
    *,
    score: int | None = None,
) -> dict[str, Any]:
    """Keep ATS scores and summary; drop skill/experience blobs until details open."""
    data = match or {}
    preview_score = _optional_int(data.get("score_correspondance"))
    if preview_score is None:
        preview_score = int(score or 0)

    def _score_field(key: str) -> int:
        value = _optional_int(data.get(key))
        return preview_score if value is None else value

    return {
        "score_correspondance": preview_score,
        "score_competences": _score_field("score_competences"),
        "score_experiences": _score_field("score_experiences"),
        "score_titre": _score_field("score_titre"),
        "score_localisation": _score_field("score_localisation"),
        "synthese_ats": data.get("synthese_ats") or "",
        "titre_cv_recommande": data.get("titre_cv_recommande") or "",
    }


def _job_preview_from_row(row: Any) -> dict[str, Any]:
    keys = set(row.keys()) if hasattr(row, "keys") else set()
    preview = {
        "title": row["job_title"] or "",
        "company": row["job_company"] or "",
        "location": row["job_location"] or "",
        "url": row["job_url"] or "",
        "source": row["job_source"] or "",
        "published_at": row["job_published_at"] or "",
        "contract_type": row["job_contract_type"] or "",
        "inferred_contract": row["job_inferred_contract"] or "",
        "already_seen": bool(row["job_already_seen"]),
        "offline": bool(row["job_offline"]),
        "other_sources": _json_loads(row["job_other_sources"], []) or [],
    }
    if "job_listing_kind" in keys:
        preview["listing_kind"] = str(row["job_listing_kind"] or "")
    if "job_apply_url" in keys:
        preview["apply_url"] = str(row["job_apply_url"] or "")
    if "job_company_url" in keys:
        preview["company_url"] = str(row["job_company_url"] or "")
    email = ""
    if "job_recruiter_email" in keys:
        email = str(row["job_recruiter_email"] or "").strip()
    if email:
        preview["recruiter_email"] = email
        preview["recruiter_email_source"] = (
            str(row["job_recruiter_email_source"] or "")
            if "job_recruiter_email_source" in keys
            else ""
        )
        preview["recruiter_email_resolved"] = True
    return preview


def _match_preview_from_row(row: Any) -> dict[str, Any]:
    score = int(row["score"] or 0)

    def _score_field(column: str) -> int:
        value = _optional_int(row[column])
        return score if value is None else value

    return {
        "score_correspondance": score,
        "score_competences": _score_field("match_score_competences"),
        "score_experiences": _score_field("match_score_experiences"),
        "score_titre": _score_field("match_score_titre"),
        "score_localisation": _score_field("match_score_localisation"),
        "synthese_ats": row["match_synthese_ats"] or "",
        "titre_cv_recommande": row["match_titre_cv_recommande"] or "",
        "score_pending": bool(row["match_score_pending"]),
    }


def _analysis_result_select_preview_sql() -> str:
    job = "ar.job_json"
    match = "ar.match_json"
    return f"""
        {_sql_json_text(job, "title")} AS job_title,
        {_sql_json_text(job, "company")} AS job_company,
        {_sql_json_text(job, "location")} AS job_location,
        {_sql_json_text(job, "url")} AS job_url,
        {_sql_json_text(job, "source")} AS job_source,
        {_sql_json_text(job, "published_at")} AS job_published_at,
        {_sql_json_text(job, "contract_type")} AS job_contract_type,
        {_sql_json_text(job, "inferred_contract")} AS job_inferred_contract,
        {_sql_json_text(job, "already_seen")} AS job_already_seen,
        {_sql_json_text(job, "offline")} AS job_offline,
        {_sql_json_text(job, "other_sources")} AS job_other_sources,
        {_sql_json_text(job, "listing_kind")} AS job_listing_kind,
        {_sql_json_text(job, "apply_url")} AS job_apply_url,
        {_sql_json_text(job, "company_url")} AS job_company_url,
        {_sql_json_text(job, "recruiter_email")} AS job_recruiter_email,
        {_sql_json_text(job, "recruiter_email_source")} AS job_recruiter_email_source,
        {_sql_json_text(match, "score_competences")} AS match_score_competences,
        {_sql_json_text(match, "score_experiences")} AS match_score_experiences,
        {_sql_json_text(match, "score_titre")} AS match_score_titre,
        {_sql_json_text(match, "score_localisation")} AS match_score_localisation,
        {_sql_json_text(match, "synthese_ats")} AS match_synthese_ats,
        {_sql_json_text(match, "titre_cv_recommande")} AS match_titre_cv_recommande,
        {_sql_json_text(match, "score_pending")} AS match_score_pending
    """


def _row_to_analysis_result(row: Any) -> dict[str, Any]:
    return {
        "result_id": row["result_id"],
        "analysis_id": row["analysis_id"],
        "job_key": row["job_key"] if "job_key" in row.keys() else "",
        "job": _json_loads(row["job_json"], {}),
        "match": _json_loads(row["match_json"], {}),
        "score": row["score"],
        "application_status": row["application_status"],
        "status_updated_at": row["status_updated_at"],
        "notes": row["notes"] or "",
        "cover_letter_text": row["cover_letter_text"],
        "adapted_cv_text": row["adapted_cv_text"],
        "documents_generated_at": row["documents_generated_at"]
        if "documents_generated_at" in row.keys()
        else None,
        "interview_prep": _json_loads(row["interview_prep_json"], None) or None
        if "interview_prep_json" in row.keys()
        else None,
        "application_method": row["application_method"] if "application_method" in row.keys() else None,
        # None: the candidate was never asked which of the missing skills are real.
        "confirmed_skills": _json_loads(row["confirmed_skills_json"], [])
        if "confirmed_skills_json" in row.keys() and row["confirmed_skills_json"]
        else None,
    }


def insert_analysis_results(
    conn: Any,
    user_id: int,
    analysis_id: int,
    results: list[dict[str, Any]],
    seen: SeenOffers,
    to_apply: SeenOffers,
) -> None:
    """Add offers to an analysis, marked when an earlier one (``seen``) already had them."""
    now = utc_now_iso()
    rows = []
    for entry in results:
        job = dict(entry.get("job") or {})
        match = entry.get("match") or {}
        job.pop("already_seen", None)
        if job in seen:
            job["already_seen"] = 1
        rows.append(
            (
                analysis_id,
                user_id,
                _db_text(job_offer_key(job)),
                _json_dumps(job),
                _json_dumps(match),
                int(match.get("score_correspondance", 0)),
                "saved" if job in to_apply else "new",
                now,
            )
        )
    if rows:
        # One batch instead of one network round trip per offer.
        conn.cursor().executemany(
            adapt_sql(
                """
                INSERT INTO analysis_results (
                    analysis_id, user_id, job_key, job_json, match_json, score,
                    application_status, status_updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """
            ),
            rows,
        )


def save_analysis(
    user_id: int,
    analysis: dict[str, Any],
    *,
    cv_fingerprint: str,
    analysis_depth: str = "standard",
    status: str = "completed",
) -> int:
    """Persist an analysis and its job results. Returns analysis id.

    ``status`` is ``scoring`` while the AI has not rated every offer
    (services/live_results.py).
    """
    init_persistence_tables()
    created_at = utc_now_iso()
    seen = SeenOffers(user_id)
    to_apply = SeenOffers(user_id, ("saved",))
    with connect() as conn:
        cur = conn.execute(
            adapt_sql(
                """
                INSERT INTO analyses (
                    user_id, created_at, cv_fingerprint, cv_text, extraction_method,
                    criteria_json, user_profile_snapshot, target_job_title,
                    search_plan_json, filter_stats_json, jobs_found, jobs_raw,
                    search_strategy, search_query_used, job_provider, analysis_depth, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            ),
            (
                user_id,
                created_at,
                _db_text(cv_fingerprint),
                _db_text(analysis.get("cv_text", "")),
                _db_text(analysis.get("extraction_method", "native"), "native"),
                _json_dumps(analysis.get("criteria", {})),
                _json_dumps(analysis.get("user_profile", {})),
                _db_text(analysis.get("target_job_title", "")),
                _json_dumps(analysis.get("search_plan", {})),
                _json_dumps(analysis.get("filter_stats", {})),
                int(analysis.get("jobs_found", 0)),
                int(analysis.get("jobs_raw", 0)),
                None
                if analysis.get("search_strategy") is None
                else _db_text(analysis.get("search_strategy")),
                None
                if analysis.get("search_query_used") is None
                else _db_text(analysis.get("search_query_used")),
                _db_text(analysis.get("job_provider", "")),
                _db_text(analysis_depth, "standard"),
                status,
            ),
        )
        analysis_id = int(getattr(cur, "lastrowid", 0) or 0)
        if database_backend() == "postgres":
            row = conn.execute(
                adapt_sql(
                    "SELECT id FROM analyses WHERE user_id = ? AND created_at = ? ORDER BY id DESC LIMIT 1"
                ),
                (user_id, created_at),
            ).fetchone()
            analysis_id = int(row["id"]) if row else analysis_id

        insert_analysis_results(
            conn, user_id, analysis_id, list(analysis.get("results", [])), seen, to_apply
        )

    analysis["analysis_id"] = analysis_id
    analysis["saved_at"] = created_at
    return analysis_id


def upsert_active_cv_document(
    user_id: int,
    fingerprint: str,
    extracted_text: str,
    criteria: dict[str, Any] | None = None,
) -> None:
    """Store the latest CV text for scheduled searches."""
    init_persistence_tables()
    uploaded_at = utc_now_iso()
    extracted_text = _db_text(extracted_text)
    fingerprint = _db_text(fingerprint)
    criteria_json = _json_dumps(criteria or {})
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE cv_documents SET is_active = 0 WHERE user_id = ?"),
            (user_id,),
        )
        existing = conn.execute(
            adapt_sql(
                "SELECT id FROM cv_documents WHERE user_id = ? AND fingerprint = ? LIMIT 1"
            ),
            (user_id, fingerprint),
        ).fetchone()
        if existing:
            conn.execute(
                adapt_sql(
                    """
                    UPDATE cv_documents
                    SET extracted_text = ?, criteria_json = ?, uploaded_at = ?, is_active = 1
                    WHERE user_id = ? AND fingerprint = ?
                    """
                ),
                (extracted_text, criteria_json, uploaded_at, user_id, fingerprint),
            )
        else:
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO cv_documents (
                        user_id, fingerprint, extracted_text, criteria_json, uploaded_at, is_active
                    ) VALUES (?, ?, ?, ?, ?, 1)
                    """
                ),
                (user_id, fingerprint, extracted_text, criteria_json, uploaded_at),
            )


def get_active_cv_document(user_id: int) -> dict[str, Any] | None:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT fingerprint, extracted_text, criteria_json, uploaded_at
                FROM cv_documents
                WHERE user_id = ? AND is_active = 1
                ORDER BY uploaded_at DESC
                LIMIT 1
                """
            ),
            (user_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "fingerprint": row["fingerprint"],
        "extracted_text": row["extracted_text"],
        "criteria": _json_loads(row["criteria_json"], {}),
        "uploaded_at": row["uploaded_at"],
    }


_ACCOUNT_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SITE_USERNAME_RE = re.compile(r"^[\w.+-]{3,80}$")
MIN_SITE_PASSWORD_LEN = 8


def _normalize_site_login(account_login: str) -> str:
    raw = (account_login or "").strip()
    if "@" in raw:
        return raw.lower()
    return raw


def _is_valid_site_login(account_login: str) -> bool:
    if not account_login:
        return False
    if "@" in account_login:
        return bool(_ACCOUNT_EMAIL_RE.match(account_login))
    return bool(_SITE_USERNAME_RE.match(account_login))


def _is_complete_site_password(site_password: str) -> bool:
    return len((site_password or "").strip()) >= MIN_SITE_PASSWORD_LEN


def _normalize_profile_url(profile_url: str) -> str:
    return (profile_url or "").strip()[:500]


def list_connected_job_accounts(user_id: int) -> list[dict[str, Any]]:
    init_persistence_tables()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT provider, account_email, profile_url, connected_at
                FROM user_connected_accounts
                WHERE user_id = ?
                ORDER BY provider
                """
            ),
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_connected_job_account(user_id: int, provider: str) -> dict[str, Any] | None:
    init_persistence_tables()
    key = (provider or "").strip().lower()
    if not key:
        return None
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT provider, account_email, profile_url, connected_at
                FROM user_connected_accounts
                WHERE user_id = ? AND provider = ?
                LIMIT 1
                """
            ),
            (user_id, key),
        ).fetchone()
    return dict(row) if row else None


def connect_job_account(
    user_id: int,
    provider: str,
    account_email: str,
    *,
    has_existing_account: bool = False,
    site_password: str = "",
    site_password_confirm: str | None = None,
    profile_url: str = "",
) -> tuple[bool, str]:
    """Remember which job-board login the candidate uses.

    Passwords are optional and never stored: DowsonBost cannot log into
    third-party sites. The link is a reminder, not a live session.
    """
    from i18n import t
    from job_providers import CONNECTABLE_JOB_PROVIDERS, job_board_display_name

    key = (provider or "").strip().lower()
    login = _normalize_site_login(account_email)
    url = _normalize_profile_url(profile_url)
    if key not in CONNECTABLE_JOB_PROVIDERS:
        return False, t("accounts.unknown_provider")
    name = job_board_display_name(key)
    if not has_existing_account:
        return False, t("accounts.not_created", name=name)
    if not _is_valid_site_login(login):
        return False, t("accounts.login_failed", name=name)
    if site_password and site_password_confirm is not None and site_password != site_password_confirm:
        return False, t("accounts.login_mismatch", name=name)
    init_persistence_tables()
    now = utc_now_iso()
    with connect() as conn:
        existing = conn.execute(
            adapt_sql(
                "SELECT id FROM user_connected_accounts WHERE user_id = ? AND provider = ?"
            ),
            (user_id, key),
        ).fetchone()
        if existing:
            conn.execute(
                adapt_sql(
                    """
                    UPDATE user_connected_accounts
                    SET account_email = ?, profile_url = ?, connected_at = ?
                    WHERE user_id = ? AND provider = ?
                    """
                ),
                (login, url, now, user_id, key),
            )
        else:
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO user_connected_accounts (
                        user_id, provider, account_email, profile_url, connected_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """
                ),
                (user_id, key, login, url, now),
            )
    return True, t("accounts.connected", name=job_board_display_name(key))


def connect_all_job_accounts(
    user_id: int,
    account_email: str,
    *,
    has_existing_account: bool = False,
    site_password: str = "",
) -> tuple[bool, str, int]:
    """Link every supported job board with the same login (skip already linked)."""
    from i18n import t
    from job_providers import CONNECTABLE_JOB_PROVIDERS

    if not has_existing_account:
        return False, t("accounts.not_created_all"), 0
    login = _normalize_site_login(account_email)
    if not _is_valid_site_login(login):
        return False, t("accounts.login_failed_all"), 0
    already = {row["provider"] for row in list_connected_job_accounts(user_id)}
    linked_now = 0
    for provider in CONNECTABLE_JOB_PROVIDERS:
        if provider in already:
            continue
        ok, _message = connect_job_account(
            user_id,
            provider,
            login,
            has_existing_account=True,
            site_password=site_password,
        )
        if ok:
            linked_now += 1
    if linked_now == 0 and already:
        return True, t("accounts.already_all_connected"), 0
    return True, t("accounts.connected_all", count=linked_now, email=login), linked_now


def disconnect_job_account(user_id: int, provider: str) -> tuple[bool, str]:
    from i18n import t
    from job_providers import job_board_display_name

    key = (provider or "").strip().lower()
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                "DELETE FROM user_connected_accounts WHERE user_id = ? AND provider = ?"
            ),
            (user_id, key),
        )
    return True, t("accounts.disconnected", name=job_board_display_name(key))


def list_analyses(user_id: int, *, limit: int = 50) -> list[dict[str, Any]]:
    init_persistence_tables()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT a.id, a.created_at, a.target_job_title, a.jobs_found, a.jobs_raw,
                       a.job_provider, a.analysis_depth, a.cv_fingerprint
                FROM analyses a
                WHERE a.user_id = ? AND {NOT_TRACKED}
                ORDER BY created_at DESC
                LIMIT ?
                """
            ),
            (user_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def get_analysis(user_id: int, analysis_id: int) -> dict[str, Any] | None:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT * FROM analyses WHERE id = ? AND user_id = ?"),
            (analysis_id, user_id),
        ).fetchone()
        if not row:
            return None
        results = conn.execute(
            adapt_sql(
                """
                SELECT id, job_key, job_json, match_json, score, application_status,
                       status_updated_at, notes, cover_letter_text, adapted_cv_text,
                       documents_generated_at
                FROM analysis_results
                WHERE analysis_id = ? AND user_id = ?
                ORDER BY score DESC
                """
            ),
            (analysis_id, user_id),
        ).fetchall()

    analysis = dict(row)
    analysis["criteria"] = _json_loads(analysis.pop("criteria_json", ""), {})
    analysis["user_profile"] = _json_loads(analysis.pop("user_profile_snapshot", ""), {})
    analysis["search_plan"] = _json_loads(analysis.pop("search_plan_json", ""), {})
    analysis["filter_stats"] = _json_loads(analysis.pop("filter_stats_json", ""), {})
    analysis["results"] = []
    for result_row in results:
        analysis["results"].append(
            {
                "result_id": result_row["id"],
                "job_key": result_row["job_key"],
                "job": _json_loads(result_row["job_json"], {}),
                "match": _json_loads(result_row["match_json"], {}),
                "application_status": result_row["application_status"],
                "status_updated_at": result_row["status_updated_at"],
                "notes": result_row["notes"] or "",
                "cover_letter_text": result_row["cover_letter_text"],
                "adapted_cv_text": result_row["adapted_cv_text"],
                "documents_generated_at": result_row["documents_generated_at"],
            }
        )
    return analysis


def get_analysis_apply_context(user_id: int, analysis_id: int) -> dict[str, Any] | None:
    """Load only the CV and profile snapshot needed for apply actions."""
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT cv_text, user_profile_snapshot, criteria_json
                FROM analyses
                WHERE id = ? AND user_id = ?
                """
            ),
            (analysis_id, user_id),
        ).fetchone()
    if not row:
        return None
    return {
        "cv_text": row["cv_text"] or "",
        "user_profile": _json_loads(row["user_profile_snapshot"], {}),
        "criteria": _json_loads(row["criteria_json"], {}),
    }


def analysis_to_session_dict(stored: dict[str, Any]) -> dict[str, Any]:
    """Convert DB analysis row to the in-app analysis dict shape."""
    if stored.get("analysis_id") and stored.get("saved_at") and "cv_text" in stored:
        return stored
    return {
        "analysis_id": stored["id"],
        "saved_at": stored["created_at"],
        "cv_text": stored["cv_text"],
        "extraction_method": stored["extraction_method"],
        "criteria": stored["criteria"],
        "user_profile": stored["user_profile"],
        "target_job_title": stored["target_job_title"],
        "search_plan": stored["search_plan"],
        "filter_stats": stored["filter_stats"],
        "jobs_found": stored["jobs_found"],
        "jobs_raw": stored["jobs_raw"],
        "search_strategy": stored.get("search_strategy"),
        "search_query_used": stored.get("search_query_used"),
        "job_provider": stored["job_provider"],
        "analysis_depth": stored.get("analysis_depth", "standard"),
        "results": [
            {
                "result_id": entry["result_id"],
                "job_key": entry["job_key"],
                "job": job_card_preview(entry.get("job")),
                "match": match_card_preview(
                    entry.get("match"),
                    score=entry.get("match", {}).get("score_correspondance")
                    if isinstance(entry.get("match"), dict)
                    else None,
                ),
                "application_status": entry.get("application_status", "new"),
                "notes": entry.get("notes", ""),
            }
            for entry in stored["results"]
        ],
    }


def list_dashboard_results(
    user_id: int,
    *,
    analysis_id: int | None = None,
    status_filter: str | None = None,
    min_score: int = 0,
    max_score: int = 100,
    company_query: str = "",
    sort_by: str = "score_desc",
    since_iso: str = "",
    limit: int = 200,
) -> list[dict[str, Any]]:
    init_persistence_tables()
    clauses = ["ar.user_id = ?", "ar.score >= ?", "ar.score <= ?"]
    params: list[Any] = [user_id, min_score, max_score]
    if since_iso:
        clauses.append("a.created_at >= ?")
        params.append(since_iso)
    if analysis_id is not None:
        clauses.append("ar.analysis_id = ?")
        params.append(analysis_id)
    else:
        clauses.extend(("a.status <> 'scoring'", NOT_TRACKED))
    if status_filter and status_filter != "all":
        clauses.append("ar.application_status = ?")
        params.append(status_filter)
    company_sql = _sql_json_text("ar.job_json", "company")
    if company_query.strip():
        clauses.append(f"LOWER(COALESCE({company_sql}, '')) LIKE ?")
        params.append(f"%{company_query.strip().lower()}%")

    order_map = {
        "score_desc": "ar.score DESC, a.created_at DESC, ar.id",
        "score_asc": "ar.score ASC, a.created_at DESC",
        "date_desc": "a.created_at DESC, ar.score DESC",
        "date_asc": "a.created_at ASC, ar.score DESC",
        "company_asc": f"LOWER(COALESCE({company_sql}, '')) ASC",
    }
    order_sql = order_map.get(sort_by, order_map["score_desc"])
    where_sql = " AND ".join(clauses)
    preview_sql = _analysis_result_select_preview_sql()

    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT ar.id AS result_id, ar.analysis_id, ar.job_key,
                       ar.score, ar.application_status, ar.status_updated_at,
                       ar.notes, ar.documents_generated_at, a.created_at AS analysis_created_at,
                       a.target_job_title, a.job_provider,
                       {preview_sql}
                FROM analysis_results ar
                JOIN analyses a ON a.id = ar.analysis_id
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ?
                """
            ),
            (*params, limit),
        ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        results.append(
            {
                "result_id": row["result_id"],
                "analysis_id": row["analysis_id"],
                "job_key": row["job_key"],
                "job": _job_preview_from_row(row),
                "match": _match_preview_from_row(row),
                "score": row["score"],
                "application_status": row["application_status"],
                "status_updated_at": row["status_updated_at"],
                "notes": row["notes"] or "",
                "documents_generated_at": row["documents_generated_at"],
                "analysis_created_at": row["analysis_created_at"],
                "target_job_title": row["target_job_title"],
                "job_provider": row["job_provider"],
            }
        )
    return results


def _applied_at(status: str, now: str) -> tuple[str, tuple[str, ...]]:
    """(assignment, its values). The first day is kept, until the application is undone."""
    if status in _APPLIED_HISTORY_STATUSES:
        return "applied_at = COALESCE(applied_at, ?)", (now,)
    return ("applied_at = NULL" if status in ("new", "saved") else "applied_at = applied_at"), ()


def update_application_status(
    user_id: int,
    result_id: int,
    status: str,
    *,
    notes: str | None = None,
) -> bool:
    """Save status and notes. The date moves only when the status does: follow-ups count from it."""
    if status not in APPLICATION_STATUSES:
        return False
    init_persistence_tables()
    updated_at = utc_now_iso()
    applied_at, sent_on = _applied_at(status, updated_at)
    # A file only prepared by the app, then sent by the candidate, is a manual application.
    method = "application_method = application_method"
    if status == "applied":
        method = (
            "application_method = CASE WHEN application_method IN ('auto_prepared', 'auto_refused') "
            "THEN 'manual' ELSE application_method END"
        )
    with connect() as conn:
        if notes is None:
            cur = conn.execute(
                adapt_sql(
                    f"""
                    UPDATE analysis_results
                    SET status_updated_at = CASE WHEN application_status = ?
                            THEN status_updated_at ELSE ? END,
                        {applied_at},
                        application_status = ?, {method}
                    WHERE id = ? AND user_id = ?
                    """
                ),
                (status, updated_at, *sent_on, status, result_id, user_id),
            )
        else:
            cur = conn.execute(
                adapt_sql(
                    f"""
                    UPDATE analysis_results
                    SET status_updated_at = CASE WHEN application_status = ?
                            THEN status_updated_at ELSE ? END,
                        {applied_at},
                        application_status = ?, {method}, notes = ?
                    WHERE id = ? AND user_id = ?
                    """
                ),
                (status, updated_at, *sent_on, status, notes, result_id, user_id),
            )
        return bool(getattr(cur, "rowcount", 0))


def record_application(
    user_id: int,
    result_id: int,
    method: str,
    *,
    status: str = "applied",
    notes: str | None = None,
    cv: str | None = None,
) -> bool:
    """Persist how the user applied (manual vs automatic). An e-mail sent by the app is never forgotten.

    ``cv`` is the one the candidate says they sent themselves: ``original`` or ``adapted``.
    """
    if method not in APPLICATION_METHODS:
        return False
    if status not in APPLICATION_STATUSES:
        return False
    init_persistence_tables()
    updated_at = utc_now_iso()
    applied_at, sent_on = _applied_at(status, updated_at)
    with connect() as conn:
        if notes is None:
            cur = conn.execute(
                adapt_sql(
                    f"""
                    UPDATE analysis_results
                    SET {applied_at},
                        application_status = ?, status_updated_at = ?, applied_cv = ?, application_method = CASE
                            WHEN application_method = 'auto_email' THEN application_method ELSE ? END
                    WHERE id = ? AND user_id = ?
                    """
                ),
                (*sent_on, status, updated_at, cv, method, result_id, user_id),
            )
        else:
            cur = conn.execute(
                adapt_sql(
                    f"""
                    UPDATE analysis_results
                    SET {applied_at},
                        application_status = ?, status_updated_at = ?, applied_cv = ?, notes = ?,
                        application_method = CASE
                            WHEN application_method = 'auto_email' THEN application_method ELSE ? END
                    WHERE id = ? AND user_id = ?
                    """
                ),
                (*sent_on, status, updated_at, cv, notes, method, result_id, user_id),
            )
        return bool(getattr(cur, "rowcount", 0))


def mark_application_refused(user_id: int, result_id: int, note: str) -> dict[str, Any] | None:
    """The e-mail never reached the recruiter: the offer is to apply to again. Returns the offer.

    None when the application is no longer « applied » by e-mail: the candidate handled it meanwhile.
    """
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT job_json, notes FROM analysis_results
                WHERE id = ? AND user_id = ? AND application_status = 'applied' AND application_method = 'auto_email'
                """
            ),
            (result_id, user_id),
        ).fetchone()
        if not row:
            return None
        conn.execute(
            adapt_sql(
                """
                UPDATE analysis_results
                SET application_status = 'saved', application_method = 'auto_refused', applied_at = NULL,
                    status_updated_at = ?, notes = ?
                WHERE id = ? AND user_id = ?
                """
            ),
            (utc_now_iso(), f"{row['notes'] or ''}\n{note}".strip(), result_id, user_id),
        )
    save_result_recruiter_email(user_id, result_id, "", "refused")
    return dict(_json_loads(row["job_json"], {}))


def list_user_applications(user_id: int) -> list[dict[str, Any]]:
    """Offers the user applied to (manual or automatic) or kept to apply to."""
    init_persistence_tables()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT ar.id AS result_id, ar.analysis_id, ar.application_status,
                       ar.application_method, ar.status_updated_at, ar.notes,
                       ar.followup_sent_at, ar.applied_cv,
                       a.analysis_depth, ar.score, a.target_job_title, a.created_at AS analysis_created_at,
                       {_analysis_result_select_preview_sql()}
                FROM analysis_results ar
                INNER JOIN analyses a ON a.id = ar.analysis_id
                WHERE ar.user_id = ?
                  AND (
                    ar.application_method IS NOT NULL
                    OR ar.application_status IN (?, ?, ?, 'saved')
                  )
                ORDER BY COALESCE(ar.status_updated_at, a.created_at) DESC
                """
            ),
            (user_id, *_APPLIED_HISTORY_STATUSES),
        ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        method = row["application_method"]
        status = row["application_status"]
        if method in ("auto_email", "auto_prepared", "auto_refused"):
            channel = "automatic"
        elif method == "manual" or status in (*_APPLIED_HISTORY_STATUSES, "saved"):
            channel = "manual"
        else:
            continue
        results.append(
            {
                "result_id": row["result_id"],
                "analysis_id": row["analysis_id"],
                "application_status": status,
                "application_method": method,
                "applied_cv": row["applied_cv"],
                "channel": channel,
                "tracked": row["analysis_depth"] == TRACKED_DEPTH,
                "status_updated_at": row["status_updated_at"],
                "followup_sent_at": row["followup_sent_at"],
                "notes": row["notes"] or "",
                "score": row["score"],
                "job": _job_preview_from_row(row),
                "match": _match_preview_from_row(row),
                "target_job_title": row["target_job_title"],
                "analysis_created_at": row["analysis_created_at"],
            }
        )
    return results


def count_user_applications(user_id: int) -> int:
    """Count job offers the user applied to without loading JSON payloads."""
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT COUNT(*) AS total
                FROM analysis_results ar
                WHERE ar.user_id = ?
                  AND (
                    ar.application_method IS NOT NULL
                    OR ar.application_status IN (?, ?, ?)
                  )
                """
            ),
            (user_id, *_APPLIED_HISTORY_STATUSES),
        ).fetchone()
    return int((row["total"] if row else 0) or 0)


def already_applied_to_company(
    user_id: int,
    company: str,
    *,
    exclude_result_id: int | None = None,
) -> dict[str, Any] | None:
    """Return an earlier application to the same employer, if any."""
    key = normalize_company_name(company)
    if not key:
        return None
    skip = int(exclude_result_id) if exclude_result_id else None
    for entry in list_user_applications(user_id):
        if skip and int(entry.get("result_id") or 0) == skip:
            continue
        status = str(entry.get("application_status") or "")
        if status not in _APPLIED_HISTORY_STATUSES:
            continue
        other = normalize_company_name(str((entry.get("job") or {}).get("company") or ""))
        if other and other == key:
            return entry
    return None


def already_applied_to_offer(
    user_id: int,
    job: dict[str, Any] | None,
    *,
    exclude_result_id: int | None = None,
) -> dict[str, Any] | None:
    """Return an earlier application to the same listing URL/title, if any."""
    payload = dict(job or {})
    url = str(payload.get("url") or "").strip()
    title = str(payload.get("title") or "").strip()
    if not url and not title:
        return None
    key = job_offer_key(payload)
    links = offer_links(payload)
    skip = int(exclude_result_id) if exclude_result_id else None
    for entry in list_user_applications(user_id):
        if skip and int(entry.get("result_id") or 0) == skip:
            continue
        status = str(entry.get("application_status") or "")
        if status not in _APPLIED_HISTORY_STATUSES:
            continue
        other = entry.get("job") or {}
        if job_offer_key(other) == key or not links.isdisjoint(offer_links(other)):
            return entry
    return None


def _followup_cutoff(after_days: int = FOLLOWUP_AFTER_DAYS) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=max(1, int(after_days)))


def applications_needing_followup(
    user_id: int,
    *,
    after_days: int = FOLLOWUP_AFTER_DAYS,
) -> list[dict[str, Any]]:
    """Applications still waiting for a reply after ``after_days``."""
    cutoff = _followup_cutoff(after_days)
    return [
        entry
        for entry in list_user_applications(user_id)
        if str(entry.get("application_status") or "") == "applied"
        and _followup_is_due(entry, cutoff)
    ]


def get_users_due_for_followup_email() -> list[int]:
    """Candidates who want reminders and got none in the last day."""
    init_persistence_tables()
    day_ago = datetime.now(timezone.utc) - timedelta(days=1)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT s.user_id FROM user_notification_settings s
                WHERE s.followup_emails_enabled = 1
                  AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = s.user_id AND u.blocked_at <> '')
                  AND NOT EXISTS (
                    SELECT 1 FROM analysis_results ar
                    WHERE ar.user_id = s.user_id AND ar.followup_sent_at > ?
                  )
                ORDER BY s.user_id
                """
            ),
            (day_ago.replace(microsecond=0).isoformat(),),
        ).fetchall()
    return [int(row["user_id"]) for row in rows]


def mark_followups_sent(user_id: int, result_ids: list[int]) -> None:
    marks = ", ".join("?" for _ in result_ids)
    with connect() as conn:
        conn.execute(
            adapt_sql(
                f"UPDATE analysis_results SET followup_sent_at = ? "
                f"WHERE user_id = ? AND id IN ({marks})"
            ),
            (utc_now_iso(), user_id, *result_ids),
        )


def record_followup(user_id: int, result_id: int, notes: str) -> None:
    """The candidate wrote to the recruiter again: wait another week from today."""
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE analysis_results SET status_updated_at = ?, notes = ?
                WHERE id = ? AND user_id = ?
                """
            ),
            (utc_now_iso(), notes, result_id, user_id),
        )


def _control_center_rows(conn: Any, user_id: int) -> tuple[Any, list[Any]]:
    """Totals, then the dates of the applications still waiting for a reply."""
    totals = conn.execute(
        adapt_sql(
            f"""
            SELECT SUM(CASE WHEN {SCORED_RESULTS} THEN 1 ELSE 0 END) AS found,
                   SUM(CASE WHEN application_status = 'applied' THEN 1 ELSE 0 END) AS waiting,
                   SUM(CASE WHEN application_status = 'interview' THEN 1 ELSE 0 END) AS interview,
                   SUM(CASE WHEN application_status = 'offer' THEN 1 ELSE 0 END) AS offer,
                   SUM(CASE WHEN application_status = 'rejected' THEN 1 ELSE 0 END) AS rejected,
                   COALESCE(AVG(CASE WHEN {SCORED_RESULTS} THEN score END), 0) AS avg_score,
                   SUM(CASE WHEN score >= 75 THEN 1 ELSE 0 END) AS high_matches
            FROM analysis_results
            WHERE user_id = ?
            """
        ),
        (user_id,),
    ).fetchone()
    waiting = conn.execute(
        adapt_sql(
            """
            SELECT ar.status_updated_at, a.created_at AS analysis_created_at
            FROM analysis_results ar
            INNER JOIN analyses a ON a.id = ar.analysis_id
            WHERE ar.user_id = ? AND ar.application_status = 'applied'
            """
        ),
        (user_id,),
    ).fetchall()
    return totals, waiting


def _followup_is_due(entry: Any, cutoff: datetime) -> bool:
    stamp = _parse_iso_datetime(
        str(entry["status_updated_at"] or entry["analysis_created_at"] or "")
    )
    return bool(stamp and stamp <= cutoff)


def control_center_counts(user_id: int) -> dict[str, int]:
    """Pipeline counts for the student job-search control center."""
    init_persistence_tables()
    with connect() as conn:
        totals, waiting_rows = _control_center_rows(conn, user_id)
        # Offers posted on DowsonBost by companies are applications too.
        company = {
            row["status"]: int(row["total"])
            for row in conn.execute(
                adapt_sql(
                    "SELECT status, COUNT(*) AS total FROM company_applications WHERE user_id = ? GROUP BY status"
                ),
                (user_id,),
            ).fetchall()
        }
    found = int(totals["found"] or 0)
    waiting = int(totals["waiting"] or 0) + company.get("received", 0) + company.get("shortlisted", 0)
    offer = int(totals["offer"] or 0) + company.get("hired", 0)
    interview = int(totals["interview"] or 0) + company.get("interview", 0)
    high_matches = int(totals["high_matches"] or 0)
    applied = waiting + interview + offer
    responses = interview + offer
    cutoff = _followup_cutoff()
    return {
        "found": found,
        "applied": applied,
        "waiting": waiting,
        "rejected": int(totals["rejected"] or 0) + company.get("rejected", 0),
        "offer": offer,
        "followup": sum(1 for row in waiting_rows if _followup_is_due(row, cutoff)),
        "avg_score": int(round(float(totals["avg_score"] or 0))),
        "matching_rate": round((high_matches / found) * 100) if found else 0,
        "response_rate": round((responses / applied) * 100) if applied else 0,
    }


def applications_csv(user_id: int) -> str:
    """Export the candidate application ledger as CSV."""
    import csv
    from io import StringIO

    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["date", "title", "company", "location", "status", "method", "score", "url"]
    )
    for entry in list_user_applications(user_id):
        job = entry.get("job") or {}
        writer.writerow(
            [
                str(entry.get("status_updated_at") or entry.get("analysis_created_at") or ""),
                str(job.get("title") or entry.get("target_job_title") or ""),
                str(job.get("company") or ""),
                str(job.get("location") or ""),
                str(entry.get("application_status") or ""),
                str(entry.get("application_method") or ""),
                int(entry.get("score") or 0),
                str(job.get("url") or ""),
            ]
        )
    return buffer.getvalue()


def get_application_result(user_id: int, result_id: int) -> dict[str, Any] | None:
    """Fetch one application entry with job, match, and generated documents."""
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT ar.id AS result_id, ar.analysis_id, ar.application_status,
                       ar.application_method, ar.status_updated_at, ar.notes,
                       ar.score, ar.job_json, ar.match_json,
                       ar.cover_letter_text, ar.adapted_cv_text,
                       a.target_job_title, a.created_at AS analysis_created_at
                FROM analysis_results ar
                INNER JOIN analyses a ON a.id = ar.analysis_id
                WHERE ar.user_id = ? AND ar.id = ?
                """
            ),
            (user_id, result_id),
        ).fetchone()
    if not row:
        return None
    method = row["application_method"]
    status = row["application_status"]
    if method in ("auto_email", "auto_prepared", "auto_refused"):
        channel = "automatic"
    elif method == "manual" or status in _APPLIED_HISTORY_STATUSES:
        channel = "manual"
    else:
        return None
    return {
        "result_id": row["result_id"],
        "analysis_id": row["analysis_id"],
        "application_status": status,
        "application_method": method,
        "channel": channel,
        "status_updated_at": row["status_updated_at"],
        "notes": row["notes"] or "",
        "score": row["score"],
        "job": _json_loads(row["job_json"], {}),
        "match": _json_loads(row["match_json"], {}),
        "target_job_title": row["target_job_title"],
        "analysis_created_at": row["analysis_created_at"],
        "cover_letter_text": row["cover_letter_text"],
        "adapted_cv_text": row["adapted_cv_text"],
    }


def get_analysis_result(user_id: int, result_id: int) -> dict[str, Any] | None:
    """Load one job result with full job, match, and generated documents."""
    payloads = get_analysis_results_by_ids(user_id, [result_id])
    return payloads.get(int(result_id))


def get_analysis_results_by_ids(
    user_id: int,
    result_ids: list[int],
) -> dict[int, dict[str, Any]]:
    """Batch-load full analysis results for expanded cards or apply actions."""
    ids = [int(item) for item in result_ids if item]
    if not ids:
        return {}
    init_persistence_tables()
    placeholders = ", ".join("?" for _ in ids)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT ar.id AS result_id, ar.analysis_id, ar.job_key, ar.job_json,
                       ar.match_json, ar.score, ar.application_status, ar.status_updated_at,
                       ar.notes, ar.cover_letter_text, ar.adapted_cv_text,
                       ar.documents_generated_at, ar.interview_prep_json,
                       ar.application_method, ar.confirmed_skills_json
                FROM analysis_results ar
                WHERE ar.user_id = ? AND ar.id IN ({placeholders})
                """
            ),
            (user_id, *ids),
        ).fetchall()
    return {int(row["result_id"]): _row_to_analysis_result(row) for row in rows}


def set_result_offline(user_id: int, result_id: int, offline: bool) -> None:
    """The offer is no longer on its site, or is there again."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT job_json FROM analysis_results WHERE id = ? AND user_id = ?"),
            (int(result_id), int(user_id)),
        ).fetchone()
        job = _json_loads(row["job_json"], {}) if row else {}
        if not job or bool(job.get("offline")) == offline:
            return
        job.pop("offline", None)
        if offline:
            job["offline"] = 1
        conn.execute(
            adapt_sql("UPDATE analysis_results SET job_json = ? WHERE id = ? AND user_id = ?"),
            (_json_dumps(job), int(result_id), int(user_id)),
        )


def save_result_recruiter_email(
    user_id: int,
    result_id: int,
    email: str | None,
    source: str = "",
) -> bool:
    """Stamp a recruiter mailbox onto the stored offer; an empty one replaces a former address."""
    init_persistence_tables()
    cleaned = str(email or "").strip()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                "SELECT job_json FROM analysis_results WHERE id = ? AND user_id = ?"
            ),
            (result_id, user_id),
        ).fetchone()
        if not row:
            return False
        job = _json_loads(row["job_json"], {})
        if not isinstance(job, dict):
            job = {}
        if cleaned:
            job["recruiter_email"] = cleaned
            job["recruiter_email_source"] = source or job.get("recruiter_email_source") or "lookup"
            job["recruiter_email_resolved"] = True
        else:
            job.pop("recruiter_email", None)
            job["recruiter_email_resolved"] = True
            if source:
                job["recruiter_email_source"] = source
        cur = conn.execute(
            adapt_sql(
                "UPDATE analysis_results SET job_json = ? WHERE id = ? AND user_id = ?"
            ),
            (_json_dumps(job), result_id, user_id),
        )
        return bool(getattr(cur, "rowcount", 0))


def save_result_match(
    user_id: int, result_id: int, match: dict[str, Any], *, score: int | None = None
) -> None:
    """Replace the ATS report of one offer. Its ranking score only changes with ``score``."""
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE analysis_results SET match_json = ?, score = COALESCE(?, score)
                WHERE id = ? AND user_id = ?
                """
            ),
            (_json_dumps(match), score, int(result_id), int(user_id)),
        )


def save_interview_prep(user_id: int, result_id: int, prep: dict[str, Any]) -> None:
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE analysis_results SET interview_prep_json = ? WHERE id = ? AND user_id = ?"),
            (_json_dumps(prep), int(result_id), int(user_id)),
        )


def save_confirmed_skills(user_id: int, result_id: int, skills: list[str]) -> None:
    """Skills of the offer, absent from the CV, that the candidate says are real."""
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE analysis_results SET confirmed_skills_json = ? WHERE id = ? AND user_id = ?"),
            (_json_dumps(skills), int(result_id), int(user_id)),
        )


def claim_application_sending(user_id: int, result_id: int) -> bool:
    """Reserve one offer before its e-mail leaves, so that two requests never send it twice.

    A reservation left by a server that stopped ends after ten minutes.
    """
    init_persistence_tables()
    now = datetime.now(timezone.utc)
    with connect() as conn:
        cur = conn.execute(
            adapt_sql(
                """
                UPDATE analysis_results SET sending_at = ?
                WHERE id = ? AND user_id = ?
                  AND (sending_at IS NULL OR sending_at < ?)
                  AND COALESCE(application_method, '') <> 'auto_email'
                """
            ),
            (now.isoformat(), int(result_id), int(user_id), (now - timedelta(minutes=10)).isoformat()),
        )
        return bool(cur.rowcount)


def release_application_sending(user_id: int, result_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE analysis_results SET sending_at = NULL WHERE id = ? AND user_id = ?"),
            (int(result_id), int(user_id)),
        )


def count_daily_sendings(user_id: int) -> int:
    """Applications e-mailed for this candidate in the last 24 hours."""
    init_persistence_tables()
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT COUNT(*) AS total FROM application_sendings WHERE user_id = ? AND sent_at >= ?"),
            (int(user_id), since),
        ).fetchone()
    return int(row["total"])


def reserve_daily_sending(user_id: int, limit: int) -> str | None:
    """Count one more e-mailed application, or None once ``limit`` is reached.

    Written before it is counted: requests made at the same moment cannot pass the limit together.
    """
    init_persistence_tables()
    now = datetime.now(timezone.utc)
    sending_id = uuid.uuid4().hex
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM application_sendings WHERE sent_at < ?"),
            ((now - timedelta(days=1)).isoformat(),),
        )
        conn.execute(
            adapt_sql("INSERT INTO application_sendings (id, user_id, sent_at) VALUES (?, ?, ?)"),
            (sending_id, int(user_id), now.isoformat()),
        )
    if count_daily_sendings(user_id) > limit:
        cancel_daily_sending(sending_id)
        return None
    return sending_id


def cancel_daily_sending(sending_id: str) -> None:
    """The e-mail did not leave: it does not count."""
    with connect() as conn:
        conn.execute(adapt_sql("DELETE FROM application_sendings WHERE id = ?"), (sending_id,))


def save_generated_documents(
    user_id: int,
    result_id: int,
    *,
    cover_letter_text: str | None = None,
    adapted_cv_text: str | None = None,
) -> bool:
    init_persistence_tables()
    generated_at = utc_now_iso()
    with connect() as conn:
        cur = conn.execute(
            adapt_sql(
                """
                UPDATE analysis_results
                SET cover_letter_text = COALESCE(?, cover_letter_text),
                    adapted_cv_text = COALESCE(?, adapted_cv_text),
                    documents_generated_at = ?
                WHERE id = ? AND user_id = ?
                """
            ),
            (
                None if cover_letter_text is None else _db_text(cover_letter_text),
                None if adapted_cv_text is None else _db_text(adapted_cv_text),
                generated_at,
                result_id,
                user_id,
            ),
        )
        return bool(getattr(cur, "rowcount", 0))


def get_notification_settings(user_id: int) -> dict[str, Any]:
    init_persistence_tables()
    defaults = {
        "user_id": user_id,
        "email_alerts_enabled": False,
        "alert_min_score": 70,
        "alert_frequency": "after_search",
        "last_alert_sent_at": None,
        "auto_search_enabled": False,
        "auto_search_weekday": "daily",
        "auto_search_hour": 8,
        "auto_search_provider": "all",
        "auto_search_depth": "standard",
        "last_auto_search_at": None,
        "next_auto_search_at": None,
        "auto_search_daily_limit": 10,
        "followup_emails_enabled": False,
        "watch_enabled": False,
        "watch_min_score": 75,
        "watch_interval_hours": 24,
        "next_watch_at": None,
        "company_offers_enabled": False,
        "weekly_goal": 0,
        "week_summary_enabled": False,
        "last_week_summary_at": None,
    }
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT * FROM user_notification_settings WHERE user_id = ?"),
            (user_id,),
        ).fetchone()
    if not row:
        return defaults
    data = dict(row)
    data["email_alerts_enabled"] = bool(data.get("email_alerts_enabled"))
    data["auto_search_enabled"] = bool(data.get("auto_search_enabled"))
    data["followup_emails_enabled"] = bool(data.get("followup_emails_enabled"))
    data["watch_enabled"] = bool(data.get("watch_enabled"))
    data["company_offers_enabled"] = bool(data.get("company_offers_enabled"))
    data["week_summary_enabled"] = bool(data.get("week_summary_enabled"))
    depth = data.get("auto_search_depth")
    data["auto_search_depth"] = ANALYSIS_DEPTH_FORMER.get(depth, depth)
    try:
        data["auto_search_daily_limit"] = max(
            1, min(50, int(data.get("auto_search_daily_limit") or 10))
        )
    except (TypeError, ValueError):
        data["auto_search_daily_limit"] = 10
    return data


def save_notification_settings(user_id: int, settings: dict[str, Any]) -> None:
    init_persistence_tables()
    weekday = settings.get("auto_search_weekday", "daily")
    if weekday not in AUTO_SEARCH_WEEKDAYS:
        weekday = "daily"
    hour = max(0, min(23, int(settings.get("auto_search_hour", 8))))
    frequency = settings.get("alert_frequency", "after_search")
    if frequency not in _ALERT_FREQUENCIES:
        frequency = "after_search"
    next_run = compute_next_auto_search_at(weekday, hour)
    watch_enabled = bool(settings.get("watch_enabled"))
    watch_interval = int(settings.get("watch_interval_hours") or 24)
    if watch_interval not in OFFER_WATCH_INTERVAL_HOURS:
        watch_interval = 24

    with connect() as conn:
        existing = conn.execute(
            adapt_sql(
                """
                SELECT watch_enabled, watch_interval_hours, next_watch_at
                FROM user_notification_settings WHERE user_id = ?
                """
            ),
            (user_id,),
        ).fetchone()
        next_watch = None
        if watch_enabled:
            unchanged = (
                existing
                and existing["watch_enabled"]
                and int(existing["watch_interval_hours"]) == watch_interval
            )
            # Saving another setting must not bring the next (paid) run forward.
            next_watch = (existing["next_watch_at"] if unchanged else None) or utc_now_iso()
        values = (
            1 if settings.get("email_alerts_enabled") else 0,
            max(0, min(100, int(settings.get("alert_min_score", 70)))),
            frequency,
            1 if settings.get("auto_search_enabled") else 0,
            weekday,
            hour,
            str(settings.get("auto_search_provider", "all")),
            str(settings.get("auto_search_depth", "standard")),
            max(1, min(50, int(settings.get("auto_search_daily_limit", 10) or 10))),
            1 if settings.get("followup_emails_enabled") else 0,
            next_run,
            1 if watch_enabled else 0,
            max(0, min(100, int(settings.get("watch_min_score", 75)))),
            watch_interval,
            next_watch,
            1 if settings.get("company_offers_enabled") else 0,
            1 if settings.get("week_summary_enabled") else 0,
            user_id,
        )
        if existing:
            conn.execute(
                adapt_sql(
                    """
                    UPDATE user_notification_settings SET
                        email_alerts_enabled = ?,
                        alert_min_score = ?,
                        alert_frequency = ?,
                        auto_search_enabled = ?,
                        auto_search_weekday = ?,
                        auto_search_hour = ?,
                        auto_search_provider = ?,
                        auto_search_depth = ?,
                        auto_search_daily_limit = ?,
                        followup_emails_enabled = ?,
                        next_auto_search_at = ?,
                        watch_enabled = ?,
                        watch_min_score = ?,
                        watch_interval_hours = ?,
                        next_watch_at = ?,
                        company_offers_enabled = ?,
                        week_summary_enabled = ?
                    WHERE user_id = ?
                    """
                ),
                values,
            )
        else:
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO user_notification_settings (
                        email_alerts_enabled, alert_min_score, alert_frequency,
                        auto_search_enabled, auto_search_weekday, auto_search_hour,
                        auto_search_provider, auto_search_depth,
                        auto_search_daily_limit, followup_emails_enabled,
                        next_auto_search_at, watch_enabled, watch_min_score,
                        watch_interval_hours, next_watch_at, company_offers_enabled,
                        week_summary_enabled, user_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """
                ),
                values,
            )


def compute_next_auto_search_at(weekday: str, hour: int, *, from_dt: datetime | None = None) -> str:
    """Compute next scheduled run (UTC) for weekday + hour."""
    reference = from_dt or datetime.now(timezone.utc)
    candidate = reference.replace(hour=hour, minute=0, second=0, microsecond=0)
    weekday_map = {
        "monday": 0,
        "tuesday": 1,
        "wednesday": 2,
        "thursday": 3,
        "friday": 4,
        "saturday": 5,
        "sunday": 6,
    }
    if weekday == "daily":
        if candidate <= reference:
            candidate += timedelta(days=1)
        return candidate.isoformat()

    target = weekday_map.get(weekday, 0)
    days_ahead = (target - candidate.weekday()) % 7
    candidate = candidate + timedelta(days=days_ahead)
    if candidate <= reference:
        candidate += timedelta(days=7)
    return candidate.isoformat()


def is_auto_search_due(settings: dict[str, Any]) -> bool:
    if not settings.get("auto_search_enabled"):
        return False
    next_at = settings.get("next_auto_search_at")
    if not next_at:
        return True
    try:
        due = datetime.fromisoformat(next_at)
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) >= due
    except ValueError:
        return True


def mark_auto_search_completed(user_id: int, weekday: str, hour: int) -> None:
    init_persistence_tables()
    now = utc_now_iso()
    next_run = compute_next_auto_search_at(weekday, hour)
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE user_notification_settings
                SET last_auto_search_at = ?, next_auto_search_at = ?
                WHERE user_id = ?
                """
            ),
            (now, next_run, user_id),
        )


def postpone_auto_search(user_id: int, weekday: str, hour: int) -> None:
    """Before the search: one that fails is tried again a day later at the soonest, not at each check."""
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat()
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE user_notification_settings SET next_auto_search_at = ? WHERE user_id = ?"),
            (min(tomorrow, compute_next_auto_search_at(weekday, hour)), user_id),
        )


def log_scheduled_run(
    user_id: int,
    status: str,
    *,
    analysis_id: int | None = None,
    error_message: str = "",
    trigger_source: str = "cron",
) -> int:
    init_persistence_tables()
    started_at = utc_now_iso()
    finished_at = utc_now_iso() if status != "running" else None
    with connect() as conn:
        cur = conn.execute(
            adapt_sql(
                """
                INSERT INTO scheduled_runs (
                    user_id, started_at, finished_at, status, analysis_id,
                    error_message, trigger_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """
            ),
            (user_id, started_at, finished_at, status, analysis_id, error_message, trigger_source),
        )
        run_id = int(getattr(cur, "lastrowid", 0) or 0)
    # The analysis queue ("app") already reports its own failures.
    if status == "failed" and trigger_source != "app":
        from services.admin_events import record_scheduled_run_failed

        record_scheduled_run_failed(user_id=user_id, error=error_message)
    return run_id


def get_users_due_for_auto_search() -> list[dict[str, Any]]:
    init_persistence_tables()
    now = utc_now_iso()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT uns.user_id, uns.auto_search_weekday, uns.auto_search_hour,
                       uns.auto_search_provider, uns.auto_search_depth, u.email, u.full_name
                FROM user_notification_settings uns
                JOIN users u ON u.id = uns.user_id
                WHERE uns.auto_search_enabled = 1 AND u.blocked_at = ''
                  AND (uns.next_auto_search_at IS NULL OR uns.next_auto_search_at <= ?)
                """
            ),
            (now,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_users_due_for_offer_watch() -> list[dict[str, Any]]:
    init_persistence_tables()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT user_id, watch_min_score, watch_interval_hours, next_watch_at,
                       auto_search_provider
                FROM user_notification_settings
                WHERE watch_enabled = 1
                  AND (next_watch_at IS NULL OR next_watch_at <= ?)
                  AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = user_notification_settings.user_id AND u.blocked_at <> '')
                ORDER BY user_id
                """
            ),
            (utc_now_iso(),),
        ).fetchall()
    return [dict(row) for row in rows]


def claim_offer_watch(row: dict[str, Any]) -> bool:
    """Set the next run date. False when another process already took this one."""
    next_at = datetime.now(timezone.utc) + timedelta(hours=int(row["watch_interval_hours"]))
    with connect() as conn:
        updated = conn.execute(
            adapt_sql(
                """
                UPDATE user_notification_settings SET next_watch_at = ?
                WHERE user_id = ? AND watch_enabled = 1 AND COALESCE(next_watch_at, '') = ?
                """
            ),
            (
                next_at.replace(microsecond=0).isoformat(),
                int(row["user_id"]),
                str(row.get("next_watch_at") or ""),
            ),
        )
        return int(updated.rowcount or 0) > 0


class SeenOffers:
    """Offers already in the candidate's analyses, whatever their link: ``job in seen``.

    ``statuses`` keeps only the offers given one of these application statuses.
    """

    def __init__(
        self, user_id: int, statuses: tuple[str, ...] = (), *, except_analysis: int = 0
    ) -> None:
        self._urls, self._identities = _list_seen_offers(user_id, statuses, except_analysis)

    def __contains__(self, job: dict[str, Any]) -> bool:
        return not self._urls.isdisjoint(offer_links(job)) or not self._identities.isdisjoint(
            offer_identities(job)
        )

    def add(self, job: dict[str, Any]) -> None:
        self._identities |= offer_identities(job)


def offers_set_aside(user_id: int, *, except_analysis: int = 0) -> Callable[[dict[str, Any]], bool]:
    """Whether an offer would be hidden in a new analysis, because an earlier one showed it.

    An offer kept to apply to stays in sight: it is not one of them.
    """
    seen = SeenOffers(user_id, except_analysis=except_analysis)
    to_apply = SeenOffers(user_id, ("saved",))
    return lambda job: job in seen and job not in to_apply


def _list_seen_offers(
    user_id: int, statuses: tuple[str, ...], except_analysis: int
) -> tuple[set[str], set[str]]:
    init_persistence_tables()
    fields = ("url", "title", "company", "location")
    columns = ", ".join(f"{_sql_json_text('job_json', field)} AS {field}" for field in fields)
    only = f" AND application_status IN ({', '.join('?' for _ in statuses)})" if statuses else ""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"SELECT {columns} FROM analysis_results WHERE user_id = ? AND analysis_id <> ?{only}"
            ),
            (user_id, except_analysis, *statuses),
        ).fetchall()
    seen = [{field: row[field] for field in fields} for row in rows]
    urls = {str(job["url"]).strip() for job in seen if job["url"]}
    # An offer without title nor company cannot be recognised.
    return urls, {name for job in seen if job["title"] or job["company"] for name in offer_identities(job)}


def best_open_offers(user_id: int, *, limit: int = 5, since: datetime | None = None) -> list[dict[str, Any]]:
    """Best recent offers the candidate has not dealt with, each once."""
    since = since or datetime.now(timezone.utc) - timedelta(days=HOME_OFFER_DAYS)
    done = SeenOffers(user_id, HANDLED_STATUSES)
    best: list[dict[str, Any]] = []
    for row in list_dashboard_results(
        user_id, since_iso=since.astimezone(timezone.utc).replace(microsecond=0).isoformat(), limit=200
    ):
        if row["job"]["offline"] or row["job"] in done:
            continue
        done.add(row["job"])
        best.append(row)
        if len(best) == limit:
            break
    return best


def delete_analysis(user_id: int, analysis_id: int) -> None:
    init_persistence_tables()
    with connect() as conn:
        for sql in (
            "DELETE FROM analysis_results WHERE analysis_id = ? AND user_id = ?",
            "DELETE FROM analyses WHERE id = ? AND user_id = ?",
        ):
            conn.execute(adapt_sql(sql), (analysis_id, user_id))


def get_high_score_results_since(
    user_id: int,
    min_score: int,
    since_iso: str | None,
) -> list[dict[str, Any]]:
    init_persistence_tables()
    clauses = [
        "ar.user_id = ?",
        "ar.score >= ?",
        "ar.application_status <> 'archived'",
        "a.status <> 'scoring'",
        NOT_TRACKED,
    ]
    params: list[Any] = [user_id, min_score]
    if since_iso:
        clauses.append("a.created_at > ?")
        params.append(since_iso)
    where_sql = " AND ".join(clauses)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT ar.score, ar.job_json, ar.match_json, a.created_at, a.target_job_title
                FROM analysis_results ar
                JOIN analyses a ON a.id = ar.analysis_id
                WHERE {where_sql}
                ORDER BY ar.score DESC
                LIMIT 20
                """
            ),
            tuple(params),
        ).fetchall()
    return [
        {
            "score": row["score"],
            "job": _json_loads(row["job_json"], {}),
            "match": _json_loads(row["match_json"], {}),
            "created_at": row["created_at"],
            "target_job_title": row["target_job_title"],
        }
        for row in rows
    ]


def get_users_due_for_analysis_digest() -> list[dict[str, Any]]:
    """Candidates who chose a daily or weekly summary and got none in that period.

    ``since`` is where the next summary starts: the last one, unless it is too old.
    """
    init_persistence_tables()
    now = datetime.now(timezone.utc)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT user_id, alert_frequency, last_alert_sent_at
                FROM user_notification_settings
                WHERE email_alerts_enabled = 1 AND alert_frequency IN ('daily', 'weekly')
                  AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = user_notification_settings.user_id AND u.blocked_at <> '')
                ORDER BY user_id
                """
            )
        ).fetchall()
    due: list[dict[str, Any]] = []
    for row in rows:
        period = timedelta(days=7 if row["alert_frequency"] == "weekly" else 1)
        start = (now - period).replace(microsecond=0).isoformat()
        last = str(row["last_alert_sent_at"] or "")
        if last <= start:
            oldest = (now - 2 * period).replace(microsecond=0).isoformat()
            since = max(last, oldest) if last else start
            due.append({"user_id": int(row["user_id"]), "since": since})
    return due


def best_results_since(user_id: int, since: str, min_score: int) -> list[dict[str, Any]]:
    """Best offers of the analyses finished after ``since``, each offer once.

    New-offer alerts (depth ``alerte``) are left out: they were already e-mailed.
    """
    init_persistence_tables()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT ar.job_key, ar.job_json, ar.score
                FROM analysis_results ar
                JOIN analyses a ON a.id = ar.analysis_id
                WHERE ar.user_id = ? AND a.created_at > ? AND ar.score >= ?
                  AND COALESCE(a.analysis_depth, '') <> 'alerte' AND a.status <> 'scoring' AND {NOT_TRACKED}
                ORDER BY ar.score DESC, ar.id DESC
                """
            ),
            (user_id, since, min_score),
        ).fetchall()
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        best.setdefault(row["job_key"], {"score": int(row["score"]), "job": json.loads(row["job_json"])})
    return list(best.values())


def mark_alert_sent(user_id: int, at: str | None = None) -> None:
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE user_notification_settings
                SET last_alert_sent_at = ?
                WHERE user_id = ?
                """
            ),
            (at or utc_now_iso(), user_id),
        )


def dashboard_status_counts(user_id: int, *, analysis_id: int | None = None) -> dict[str, int]:
    init_persistence_tables()
    counts = {status: 0 for status in APPLICATION_STATUSES}
    clauses = ["user_id = ?"]
    params: list[Any] = [user_id]
    if analysis_id is not None:
        clauses.append("analysis_id = ?")
        params.append(analysis_id)
    where_sql = " AND ".join(clauses)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT application_status, COUNT(*) AS total
                FROM analysis_results
                WHERE {where_sql}
                GROUP BY application_status
                """
            ),
            tuple(params),
        ).fetchall()
    for row in rows:
        counts[row["application_status"]] = int(row["total"])
    counts["all"] = sum(counts.values())
    return counts


def _support_message_from_row(row: Any) -> dict[str, Any]:
    conversation_id = row["conversation_id"] if "conversation_id" in row.keys() else None
    return {
        "id": int(row["id"]),
        "conversation_id": int(conversation_id) if conversation_id is not None else None,
        "user_id": int(row["user_id"]),
        "sender_role": str(row["sender_role"] or ""),
        "body": str(row["body"] or ""),
        "created_at": str(row["created_at"] or ""),
        "read_at": row["read_at"],
        "admin_id": int(row["admin_id"]) if row["admin_id"] is not None else None,
        "admin_email": str(row["admin_email"] or ""),
    }


# See services/help_desk.py.
_REQUEST_TEXTS = ("subject", "category", "status", "assigned_to", "first_reply_at", "resolved_at", "helpful")
_REQUEST_COLUMNS = "c.subject, c.category, c.status, c.assigned_to, c.first_reply_at, c.resolved_at, c.helpful, c.urgent"


def _support_conversation_from_row(row: Any) -> dict[str, Any]:
    last_body = str(row["last_body"] or "") if "last_body" in row.keys() else ""
    last_at = str(row["last_at"] or "") if "last_at" in row.keys() else ""
    conversation_id = row["id"] if "id" in row.keys() else None
    return {
        "id": int(conversation_id) if conversation_id is not None else None,
        "user_id": int(row["user_id"]),
        "created_at": str(row["created_at"] or "") if "created_at" in row.keys() else "",
        "created_by": str(row["created_by"] or "user") if "created_by" in row.keys() else "user",
        "full_name": str(row["full_name"] or "") if "full_name" in row.keys() else "",
        "email": str(row["email"] or "") if "email" in row.keys() else "",
        "last_body": last_body,
        "last_at": last_at,
        "last_role": str(row["last_role"] or "") if "last_role" in row.keys() else "",
        "unread": int(row["unread"] or 0) if "unread" in row.keys() else 0,
        "has_messages": bool(last_at),
        **{name: str(row[name] or "") if name in row.keys() else "" for name in _REQUEST_TEXTS},
        "urgent": bool(row["urgent"]) if "urgent" in row.keys() else False,
    }


def create_support_conversation(user_id: int, *, created_by: str = "user") -> dict[str, Any]:
    init_persistence_tables()
    created_at = utc_now_iso()
    role = "admin" if created_by == "admin" else "user"
    with connect() as conn:
        if database_backend() == "postgres":
            row = conn.execute(
                adapt_sql(
                    """
                    INSERT INTO support_conversations (user_id, created_at, created_by)
                    VALUES (?, ?, ?)
                    RETURNING id, user_id, created_at, created_by
                    """
                ),
                (int(user_id), created_at, role),
            ).fetchone()
            return {
                "id": int(row["id"]),
                "user_id": int(row["user_id"]),
                "created_at": str(row["created_at"] or created_at),
                "created_by": str(row["created_by"] or role),
                "last_body": "",
                "last_at": "",
                "unread": 0,
                "has_messages": False,
            }
        cur = conn.execute(
            adapt_sql(
                """
                INSERT INTO support_conversations (user_id, created_at, created_by)
                VALUES (?, ?, ?)
                """
            ),
            (int(user_id), created_at, role),
        )
        conversation_id = int(cur.lastrowid)
    return {
        "id": conversation_id,
        "user_id": int(user_id),
        "created_at": created_at,
        "created_by": role,
        "last_body": "",
        "last_at": "",
        "unread": 0,
        "has_messages": False,
    }


def get_support_conversation(
    conversation_id: int,
    *,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT c.id, c.user_id, c.created_at, c.created_by,
                       u.full_name, u.email, {_REQUEST_COLUMNS}
                FROM support_conversations c
                JOIN users u ON u.id = c.user_id
                WHERE c.id = ?
                """
            ),
            (int(conversation_id),),
        ).fetchone()
    if not row:
        return None
    item = _support_conversation_from_row(row)
    if user_id is not None and int(item["user_id"]) != int(user_id):
        return None
    return item


def latest_support_conversation_id(user_id: int) -> int | None:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT id
                FROM support_conversations
                WHERE user_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """
            ),
            (int(user_id),),
        ).fetchone()
    if not row:
        return None
    return int(row["id"])


def _ensure_support_conversation_id(user_id: int, conversation_id: int | None = None) -> int:
    if conversation_id:
        owned = get_support_conversation(int(conversation_id), user_id=int(user_id))
        if owned:
            return int(owned["id"])
    latest = latest_support_conversation_id(int(user_id))
    if latest:
        return latest
    return int(create_support_conversation(int(user_id), created_by="user")["id"])


def insert_support_message(
    user_id: int,
    sender_role: str,
    body: str,
    *,
    admin_id: int | None = None,
    admin_email: str = "",
    conversation_id: int | None = None,
) -> dict[str, Any]:
    init_persistence_tables()
    thread_id = _ensure_support_conversation_id(int(user_id), conversation_id)
    created_at = utc_now_iso()
    with connect() as conn:
        if database_backend() == "postgres":
            row = conn.execute(
                adapt_sql(
                    """
                    INSERT INTO support_messages
                        (user_id, sender_role, body, created_at, admin_id, admin_email, conversation_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    RETURNING id, user_id, sender_role, body, created_at, read_at, admin_id, admin_email, conversation_id
                    """
                ),
                (user_id, sender_role, body, created_at, admin_id, admin_email, thread_id),
            ).fetchone()
            return _support_message_from_row(row)
        cur = conn.execute(
            adapt_sql(
                """
                INSERT INTO support_messages
                    (user_id, sender_role, body, created_at, admin_id, admin_email, conversation_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """
            ),
            (user_id, sender_role, body, created_at, admin_id, admin_email, thread_id),
        )
        msg_id = int(cur.lastrowid)
    return {
        "id": msg_id,
        "conversation_id": thread_id,
        "user_id": int(user_id),
        "sender_role": sender_role,
        "body": body,
        "created_at": created_at,
        "read_at": None,
        "admin_id": admin_id,
        "admin_email": admin_email,
    }


def list_support_thread(
    user_id: int,
    *,
    conversation_id: int | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    init_persistence_tables()
    sql = """
        SELECT id, user_id, sender_role, body, created_at, read_at, admin_id, admin_email, conversation_id
        FROM support_messages
        WHERE user_id = ?
    """
    params: list[Any] = [int(user_id)]
    if conversation_id:
        sql += " AND conversation_id = ?"
        params.append(int(conversation_id))
    sql += " ORDER BY created_at ASC, id ASC LIMIT ?"
    params.append(int(limit))
    with connect() as conn:
        rows = conn.execute(adapt_sql(sql), tuple(params)).fetchall()
    return [_support_message_from_row(row) for row in rows]


def count_unread_support_messages(
    user_id: int,
    *,
    incoming_role: str,
    conversation_id: int | None = None,
) -> int:
    """Unread messages in a thread whose sender_role matches incoming_role."""
    init_persistence_tables()
    sql = """
        SELECT COUNT(*) AS total
        FROM support_messages
        WHERE user_id = ? AND sender_role = ? AND read_at IS NULL
    """
    params: list[Any] = [int(user_id), incoming_role]
    if conversation_id:
        sql += " AND conversation_id = ?"
        params.append(int(conversation_id))
    with connect() as conn:
        row = conn.execute(adapt_sql(sql), tuple(params)).fetchone()
    return int((row["total"] if row else 0) or 0)


def count_admin_unread_support() -> int:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT COUNT(*) AS total
                FROM support_messages
                WHERE sender_role = 'user' AND read_at IS NULL
                """
            )
        ).fetchone()
    return int((row["total"] if row else 0) or 0)


def mark_support_thread_read(
    user_id: int,
    *,
    incoming_role: str,
    conversation_id: int | None = None,
) -> None:
    init_persistence_tables()
    sql = """
        UPDATE support_messages
        SET read_at = ?
        WHERE user_id = ? AND sender_role = ? AND read_at IS NULL
    """
    params: list[Any] = [utc_now_iso(), int(user_id), incoming_role]
    if conversation_id:
        sql += " AND conversation_id = ?"
        params.append(int(conversation_id))
    with connect() as conn:
        conn.execute(adapt_sql(sql), tuple(params))


def list_user_support_conversations(user_id: int) -> list[dict[str, Any]]:
    init_persistence_tables()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT c.id, c.user_id, c.created_at, c.created_by, {_REQUEST_COLUMNS},
                       last_msg.body AS last_body,
                       last_msg.created_at AS last_at,
                       last_msg.sender_role AS last_role,
                       COALESCE(unread.total, 0) AS unread
                FROM support_conversations c
                LEFT JOIN (
                    SELECT conversation_id, MAX(id) AS last_id
                    FROM support_messages
                    WHERE conversation_id IS NOT NULL
                    GROUP BY conversation_id
                ) latest ON latest.conversation_id = c.id
                LEFT JOIN support_messages last_msg ON last_msg.id = latest.last_id
                LEFT JOIN (
                    SELECT conversation_id, COUNT(*) AS total
                    FROM support_messages
                    WHERE sender_role = 'admin' AND read_at IS NULL
                    GROUP BY conversation_id
                ) unread ON unread.conversation_id = c.id
                WHERE c.user_id = ?
                ORDER BY COALESCE(last_msg.created_at, c.created_at) DESC, c.id DESC
                """
            ),
            (int(user_id),),
        ).fetchall()
    return [_support_conversation_from_row(row) for row in rows]


def list_support_conversations(
    query: str = "", *, statuses: tuple[str, ...] = (), assigned_to: str = "", limit: int = SUPPORT_INBOX_SIZE
) -> list[dict[str, Any]]:
    """Admin inbox: conversations first, then the accounts that have none, among those that match ``query``.

    With ``statuses`` or ``assigned_to``: only the requests, those that wait for the longest first."""
    init_persistence_tables()
    words = like_words(query)
    matches = """
        (LOWER(full_name || ' ' || email || ' ' || subject) LIKE ? ESCAPE '!' OR user_id IN (
            SELECT user_id FROM companies WHERE LOWER(name) LIKE ? ESCAPE '!'
            UNION
            SELECT m.user_id FROM company_members m JOIN companies c ON c.user_id = m.company_id
            WHERE LOWER(c.name) LIKE ? ESCAPE '!'
        ))
    """
    parts, values = [matches] * len(words), [word for word in words for _ in range(3)]
    if statuses:
        parts.append(f"status IN ({', '.join('?' for _ in statuses)}) AND last_at <> ''")
        values += statuses
    if assigned_to:
        parts.append("assigned_to = ?")
        values.append(assigned_to)
    wanted = "WHERE " + " AND ".join(parts) if parts else ""
    order = "urgent DESC, last_at" if statuses else "unread DESC, COALESCE(last_at, created_at) DESC"
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT * FROM (
                SELECT c.id, c.user_id, c.created_at, c.created_by,
                       u.full_name, u.email, {_REQUEST_COLUMNS},
                       last_msg.body AS last_body,
                       last_msg.created_at AS last_at,
                       last_msg.sender_role AS last_role,
                       COALESCE(unread.total, 0) AS unread
                FROM support_conversations c
                JOIN users u ON u.id = c.user_id
                LEFT JOIN (
                    SELECT conversation_id, MAX(id) AS last_id
                    FROM support_messages
                    WHERE conversation_id IS NOT NULL
                    GROUP BY conversation_id
                ) latest ON latest.conversation_id = c.id
                LEFT JOIN support_messages last_msg ON last_msg.id = latest.last_id
                LEFT JOIN (
                    SELECT conversation_id, COUNT(*) AS total
                    FROM support_messages
                    WHERE sender_role = 'user' AND read_at IS NULL
                    GROUP BY conversation_id
                ) unread ON unread.conversation_id = c.id
                UNION ALL
                SELECT CAST(NULL AS INTEGER) AS id, u.id AS user_id, '' AS created_at, 'user' AS created_by,
                       u.full_name, u.email, '' AS subject, '' AS category, '' AS status, '' AS assigned_to,
                       '' AS first_reply_at, '' AS resolved_at, '' AS helpful, 0 AS urgent,
                       '' AS last_body, '' AS last_at, '' AS last_role, 0 AS unread
                FROM users u
                WHERE NOT EXISTS (
                    SELECT 1 FROM support_conversations c WHERE c.user_id = u.id
                )
                ) inbox
                {wanted}
                ORDER BY {order}, full_name ASC, user_id
                LIMIT ?
                """
            ),
            (*values, int(limit)),
        ).fetchall()
    return [_support_conversation_from_row(row) for row in rows]


def _photo_bytes(value: Any) -> bytes:
    if value is None:
        return b""
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    return bytes(value)


def upsert_user_profile_photo(user_id: int, mime_type: str, image_data: bytes) -> None:
    init_persistence_tables()
    updated_at = utc_now_iso()
    with connect() as conn:
        if database_backend() == "postgres":
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO user_profile_photos (user_id, mime_type, image_data, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (user_id) DO UPDATE SET
                        mime_type = EXCLUDED.mime_type,
                        image_data = EXCLUDED.image_data,
                        updated_at = EXCLUDED.updated_at
                    """
                ),
                (int(user_id), mime_type, image_data, updated_at),
            )
            return
        conn.execute(
            adapt_sql(
                """
                INSERT INTO user_profile_photos (user_id, mime_type, image_data, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    mime_type = excluded.mime_type,
                    image_data = excluded.image_data,
                    updated_at = excluded.updated_at
                """
            ),
            (int(user_id), mime_type, image_data, updated_at),
        )


def get_user_profile_photo(user_id: int) -> dict[str, Any] | None:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT user_id, mime_type, image_data, updated_at
                FROM user_profile_photos
                WHERE user_id = ?
                """
            ),
            (int(user_id),),
        ).fetchone()
    if not row:
        return None
    data = _photo_bytes(row["image_data"])
    if not data:
        return None
    return {
        "user_id": int(row["user_id"]),
        "mime_type": str(row["mime_type"] or "image/jpeg"),
        "image_data": data,
        "updated_at": str(row["updated_at"] or ""),
    }


def delete_user_profile_photo(user_id: int) -> None:
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM user_profile_photos WHERE user_id = ?"),
            (int(user_id),),
        )


def user_has_profile_photo(user_id: int) -> bool:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT 1 AS present FROM user_profile_photos WHERE user_id = ?"),
            (int(user_id),),
        ).fetchone()
    return bool(row)

