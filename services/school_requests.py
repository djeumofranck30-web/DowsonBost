"""Students without an address of their school ask to join it: the school reads their name, then accepts or not.

The name serves for this answer alone: once accepted, it is hidden again unless the student shows it.
A refused student cannot ask the same school again until the row is deleted, see ``services.data_retention``.
"""

from __future__ import annotations

from typing import Any

from database import adapt_sql, connect, database_backend, existing_columns
from services.companies import CompanyError, now_iso

MAX_SHOWN = 200


def ensure_request_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS school_requests (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            show_name INTEGER NOT NULL DEFAULT 0,
            asked_at TEXT NOT NULL,
            refused_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    if "group_id" not in existing_columns(conn, "school_requests"):
        guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
        conn.execute(f"ALTER TABLE school_requests ADD COLUMN {guard}group_id INTEGER NOT NULL DEFAULT 0")
    conn.execute("CREATE INDEX IF NOT EXISTS school_requests_school_idx ON school_requests (school_id)")


def ask(conn: Any, user_id: int, school_id: int, show_name: bool, group_id: int = 0) -> bool:
    """True when it is the only one waiting: the school is told then, not at each student of a class."""
    known = conn.execute(
        adapt_sql("SELECT school_id, refused_at FROM school_requests WHERE user_id = ?"), (int(user_id),)
    ).fetchone()
    if known and known["refused_at"] and int(known["school_id"]) == int(school_id):
        raise CompanyError("school.error.request_refused")
    conn.execute(
        adapt_sql(
            """
            INSERT INTO school_requests (user_id, school_id, show_name, asked_at, group_id) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE SET school_id = excluded.school_id, show_name = excluded.show_name,
                asked_at = excluded.asked_at, group_id = excluded.group_id, refused_at = ''
            """
        ),
        (int(user_id), int(school_id), int(show_name), now_iso(), int(group_id)),
    )
    waiting = conn.execute(
        adapt_sql("SELECT COUNT(*) AS n FROM school_requests WHERE school_id = ? AND refused_at = ''"),
        (int(school_id),),
    ).fetchone()
    return int(waiting["n"]) == 1 and not (known and int(known["school_id"]) == int(school_id))


def waiting(conn: Any, school_id: int) -> list[dict[str, Any]]:
    """The oldest first."""
    rows = conn.execute(
        adapt_sql(
            """
            SELECT u.id, u.full_name AS name, r.asked_at FROM school_requests r JOIN users u ON u.id = r.user_id
            WHERE r.school_id = ? AND r.refused_at = '' AND u.blocked_at = '' ORDER BY r.asked_at, u.id LIMIT ?
            """
        ),
        (int(school_id), MAX_SHOWN),
    ).fetchall()
    return [dict(row) for row in rows]


def answer(school_id: int, student_ids: list[int], accept: bool) -> list[int]:
    """Those really answered: a student may have taken the request back in the meantime."""
    now, done = now_iso(), []
    with connect() as conn:
        for student_id in dict.fromkeys(map(int, student_ids)):
            key = (student_id, int(school_id))
            row = conn.execute(
                adapt_sql(
                    "SELECT show_name, group_id FROM school_requests WHERE user_id = ? AND school_id = ? AND refused_at = ''"
                ),
                key,
            ).fetchone()
            if not row:
                continue
            if accept:
                changed = conn.execute(
                    adapt_sql("DELETE FROM school_requests WHERE user_id = ? AND school_id = ? AND refused_at = ''"), key
                ).rowcount
            else:
                changed = conn.execute(
                    adapt_sql(
                        "UPDATE school_requests SET refused_at = ?"
                        " WHERE user_id = ? AND school_id = ? AND refused_at = ''"
                    ),
                    (now, *key),
                ).rowcount
            if not changed:
                continue
            if accept:
                enter(conn, student_id, school_id, bool(row["show_name"]))
                conn.execute(
                    adapt_sql("UPDATE school_students SET group_id = ? WHERE user_id = ?"), (row["group_id"], student_id)
                )
            done.append(student_id)
    return done


def enter(conn: Any, user_id: int, school_id: int, show_name: bool, email_key: str = "") -> None:
    """The student is now one of the school; the previous one is left."""
    from services import school_outcomes, school_visits
    from services.schools import follow_hires

    before = conn.execute(
        adapt_sql("SELECT school_id FROM school_students WHERE user_id = ?"), (int(user_id),)
    ).fetchone()
    if before and int(before["school_id"]) != int(school_id):
        # What was shared with the previous school is not for the next one.
        school_visits.forget(conn, user_id)
        school_outcomes.forget(conn, user_id)
        conn.execute(
            adapt_sql(
                """
                UPDATE school_students SET searching_since = '', help_after = '', placement_asked_at = '', outcome_asked = 0
                WHERE user_id = ?
                """
            ),
            (int(user_id),),
        )
    conn.execute(
        adapt_sql(
            """
            INSERT INTO school_students (user_id, school_id, show_name, joined_at, email_key) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE SET school_id = excluded.school_id, show_name = excluded.show_name,
                joined_at = excluded.joined_at, email_key = excluded.email_key,
                group_id = CASE WHEN school_students.school_id = excluded.school_id THEN school_students.group_id ELSE 0 END,
                follow = CASE WHEN school_students.school_id = excluded.school_id THEN school_students.follow ELSE 0 END
            """
        ),
        (int(user_id), int(school_id), int(show_name), now_iso(), email_key),
    )
    follow_hires(conn, user_id)


def request_of(user_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT c.name, r.asked_at, r.refused_at FROM school_requests r JOIN schools c ON c.user_id = r.school_id
                WHERE r.user_id = ?
                """
            ),
            (int(user_id),),
        ).fetchone()
    return {"name": row["name"], "asked_at": row["asked_at"], "refused": bool(row["refused_at"])} if row else None


def take_back(user_id: int) -> None:
    """A refusal stays: it is not the student's to delete."""
    with connect() as conn:
        conn.execute(adapt_sql("DELETE FROM school_requests WHERE user_id = ? AND refused_at = ''"), (int(user_id),))
