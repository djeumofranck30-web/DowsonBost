"""Students who have searched for long without a contract: the school is told, to offer its help in time.

By name only for those who agreed to be followed, from what their advisers already see. The others are a number,
when it is large enough; they can be offered the follow-up, without the school learning who they are.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect, database_backend, existing_columns
from services.companies import CompanyError, notify, now_iso

# Weeks of search before the alert. 0: never.
WEEKS = (0, 4, 8, 12)
DEFAULT_WEEKS = 8
QUIET_DAYS = 30
UNSEEN_DAYS = 21
MANY_APPLICATIONS = 8
# Once the adviser has seen the student.
LATER_DAYS = 14
OFFER_DAYS = 30
MAX_WRITTEN = 500
_ENOUGH = 3

# The training is over: what becomes of them is asked by services.school_outcomes.
ENDED = "EXISTS (SELECT 1 FROM school_groups g WHERE g.id = s.group_id AND g.ends_on <> '' AND g.ends_on < ?)"

# Searching, since a day.
SINCE = "CASE WHEN s.searching_since <> '' THEN s.searching_since ELSE s.joined_at END"


def ensure_alert_columns(conn: Any) -> None:
    guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
    for table, column, typedef in (
        ("schools", "alert_weeks", f"INTEGER NOT NULL DEFAULT {DEFAULT_WEEKS}"),
        # After a contract that ended: the search starts again. Empty: since they joined.
        ("school_students", "searching_since", "TEXT NOT NULL DEFAULT ''"),
        # The adviser took care of it: no alert before this moment.
        ("school_students", "help_after", "TEXT NOT NULL DEFAULT ''"),
        ("school_students", "follow_offered_at", "TEXT NOT NULL DEFAULT ''"),
    ):
        if column not in existing_columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {guard}{column} {typedef}")


def _ago(**wait: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(**wait)).replace(microsecond=0).isoformat()


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def days_since(moment: str) -> int:
    return max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(moment)).days)


def weeks_of(conn: Any, school_id: int) -> int:
    row = conn.execute(adapt_sql("SELECT alert_weeks FROM schools WHERE user_id = ?"), (int(school_id),)).fetchone()
    return int(row["alert_weeks"]) if row else 0


def set_weeks(school_id: int, weeks: int) -> None:
    if weeks not in WEEKS:
        raise CompanyError("company.error.status")
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE schools SET alert_weeks = ? WHERE user_id = ?"), (weeks, int(school_id)))


def reasons(student: dict[str, Any], weeks: int) -> list[str]:
    """Why this followed student needs help, what to do first at the top. Nothing: no alert."""
    if not weeks or student["found"] or student["search_status"] == "closed" or student["searching_days"] < weeks * 7:
        return []
    if not student["cv"]:
        first = ["no_cv"]
    elif not student["applications"]:
        first = ["no_application"]
    elif student["applications"] >= MANY_APPLICATIONS and not student["interviews"]:
        first = ["no_interview"]
    elif student["last_applied_at"] and student["last_applied_at"] < _ago(days=QUIET_DAYS):
        first = ["quiet"]
    else:
        first = ["long"]
    unseen = not student["last_seen_at"] or student["last_seen_at"] < _ago(days=UNSEEN_DAYS)
    return [*first, *(["unseen"] if unseen else [])]


def helped(school_id: int, student_id: int) -> None:
    """The adviser saw the student: the alert comes back later if nothing changed."""
    later = (datetime.now(timezone.utc) + timedelta(days=LATER_DAYS)).replace(microsecond=0).isoformat()
    with connect() as conn:
        if not conn.execute(
            adapt_sql("UPDATE school_students SET help_after = ? WHERE user_id = ? AND school_id = ? AND follow = 1"),
            (later, int(student_id), int(school_id)),
        ).rowcount:
            raise CompanyError("school.error.student", status=404)


# --- Those who did not agree to be followed -------------------------------

_ALONE = f"""
    FROM school_students s JOIN users u ON u.id = s.user_id
    WHERE s.school_id = ? AND s.follow = 0 AND s.found_at = '' AND u.blocked_at = '' AND u.search_status <> 'closed'
        AND {SINCE} < ? AND NOT {ENDED}
"""


def alone(school_id: int) -> dict[str, int]:
    """How many search for long without a follow-up, and how many of them can be written to now."""
    with connect() as conn:
        weeks = weeks_of(conn, school_id)
        if not weeks:
            return {"count": 0, "to_offer": 0}
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT COUNT(*) AS n,
                    COALESCE(SUM(CASE WHEN s.follow_offered_at < ? AND u.email_verified = 1 THEN 1 ELSE 0 END), 0) AS free
                {_ALONE}
                """
            ),
            (_ago(days=OFFER_DAYS), int(school_id), _ago(weeks=weeks), _today()),
        ).fetchone()
    enough = int(row["n"]) >= _ENOUGH
    return {"count": int(row["n"]) if enough else 0, "to_offer": int(row["free"]) if enough else 0}


def offer_follow_up(school_id: int) -> list[int]:
    """The students to write to, see ``write``. Each one is taken once a month at most."""
    if not alone(school_id)["to_offer"]:
        return []
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(f"SELECT s.user_id {_ALONE} AND s.follow_offered_at < ? AND u.email_verified = 1 LIMIT ?"),
            (int(school_id), _ago(weeks=weeks_of(conn, school_id)), _today(), _ago(days=OFFER_DAYS), MAX_WRITTEN),
        ).fetchall()
        return [
            int(row["user_id"]) for row in rows
            if conn.execute(
                adapt_sql("UPDATE school_students SET follow_offered_at = ? WHERE user_id = ? AND follow_offered_at < ?"),
                (now_iso(), int(row["user_id"]), _ago(days=OFFER_DAYS)),
            ).rowcount
        ]


def write(name: str, student_ids: list[int]) -> None:
    """Run in background: ``notify`` never raises."""
    for student_id in student_ids:
        notify(student_id, "student_follow_offer", "/profil", company=name)
