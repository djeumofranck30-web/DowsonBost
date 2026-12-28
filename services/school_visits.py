"""Where a student works, who their tutor is, and the visits of the school.

The student gives the company and the tutor, by a choice apart from the follow-up; the school can only ask. The
student reads the reports, and takes everything back at any time: the place, the tutor and the visits are then deleted.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect, database_backend, existing_columns
from services.companies import CompanyError, now_iso

MODES = ("onsite", "video", "phone")
# How the visit went.
LEVELS = ("good", "watch", "urgent")
MAX_REPORT = 2000
MAX_VISITS = 40
ASK_DAYS = 14
# A first visit is expected in the two months that follow the start.
FIRST_VISIT_DAYS = 60
# Text of the student -> longest accepted.
_FIELDS = {"company": 160, "city": 100, "tutor_name": 120, "tutor_role": 120, "tutor_contact": 200}


def ensure_visit_tables(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    texts = ", ".join(f"{name} TEXT NOT NULL DEFAULT ''" for name in _FIELDS)
    for sql in (
        f"""
        CREATE TABLE IF NOT EXISTS school_placements (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            {texts},
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL DEFAULT '',
            shared_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS school_placements_school_idx ON school_placements (school_id)",
        f"""
        CREATE TABLE IF NOT EXISTS school_visits (
            id {pk},
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            author_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            mode TEXT NOT NULL,
            visits_at TEXT NOT NULL,
            level TEXT NOT NULL DEFAULT '',
            report TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS school_visits_user_idx ON school_visits (user_id)",
        "CREATE INDEX IF NOT EXISTS school_visits_school_idx ON school_visits (school_id)",
    ):
        conn.execute(sql)
    if "placement_asked_at" not in existing_columns(conn, "school_students"):
        guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
        conn.execute(f"ALTER TABLE school_students ADD COLUMN {guard}placement_asked_at TEXT NOT NULL DEFAULT ''")


def forget(conn: Any, user_id: int) -> None:
    for table in ("school_visits", "school_placements"):
        conn.execute(adapt_sql(f"DELETE FROM {table} WHERE user_id = ?"), (int(user_id),))


# --- The student ----------------------------------------------------------


def _day(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise CompanyError("contract.error.date") from exc


def share(user_id: int, data: dict[str, str]) -> None:
    clean = {name: " ".join(data[name].replace("\x00", "").split())[:limit] for name, limit in _FIELDS.items()}
    if len(clean["company"]) < 2 or len(clean["tutor_name"]) < 2:
        raise CompanyError("school.error.placement")
    starts_on, ends_on = _day(data["starts_on"]), _day(data["ends_on"]) if data["ends_on"] else ""
    if ends_on and ends_on < starts_on:
        raise CompanyError("contract.error.date")
    values = {**clean, "starts_on": starts_on, "ends_on": ends_on, "shared_at": now_iso()}
    with connect() as conn:
        school = conn.execute(
            adapt_sql("SELECT school_id FROM school_students WHERE user_id = ? AND follow = 1"), (int(user_id),)
        ).fetchone()
        if not school:
            raise CompanyError("school.error.follow_first", status=403)
        conn.execute(
            adapt_sql(
                f"""
                INSERT INTO school_placements (user_id, school_id, {", ".join(values)})
                VALUES (?, ?, {", ".join("?" for _ in values)})
                ON CONFLICT (user_id) DO UPDATE SET school_id = excluded.school_id,
                    {", ".join(f"{name} = excluded.{name}" for name in values)}
                """
            ),
            (int(user_id), int(school["school_id"]), *values.values()),
        )


def take_back(user_id: int) -> None:
    with connect() as conn:
        forget(conn, user_id)


# --- What both sides read -------------------------------------------------


def _visit(row: Any) -> dict[str, Any]:
    return {key: row[key] for key in ("id", "mode", "visits_at", "level", "report", "author")}


def read(conn: Any, column: str, number: int) -> dict[int, dict[str, Any]]:
    """By student, for one ``user_id`` or one ``school_id``: ``placement`` and ``visits``, the next ones first."""
    if column not in ("user_id", "school_id"):
        raise ValueError(column)
    places = conn.execute(adapt_sql(f"SELECT * FROM school_placements WHERE {column} = ?"), (int(number),)).fetchall()
    visits = conn.execute(
        adapt_sql(
            f"""
            SELECT v.*, COALESCE(u.full_name, '') AS author FROM school_visits v LEFT JOIN users u ON u.id = v.author_id
            WHERE v.{column} = ? ORDER BY v.visits_at DESC, v.id DESC
            """
        ),
        (int(number),),
    ).fetchall()
    return {
        int(row["user_id"]): {
            "placement": {key: row[key] for key in (*_FIELDS, "starts_on", "ends_on")},
            "visits": [_visit(visit) for visit in visits if visit["user_id"] == row["user_id"]],
        }
        for row in places
    }


def next_step(placement: dict[str, str], visits: list[dict[str, Any]], now: datetime | None = None) -> str:
    """« report »: a visit took place and has no report; « late », « plan »: none is planned; « » : nothing to do."""
    now = now or datetime.now(timezone.utc)
    moment, today = now.isoformat(), now.date().isoformat()
    if any(not visit["level"] and visit["visits_at"] <= moment for visit in visits):
        return "report"
    if visits or (placement["ends_on"] and placement["ends_on"] < today):
        return ""
    return "late" if placement["starts_on"] < (now.date() - timedelta(days=FIRST_VISIT_DAYS)).isoformat() else "plan"


# --- The school -----------------------------------------------------------


def ask(school_id: int, student_id: int) -> bool:
    """The student is written to; False when they were lately."""
    limit = (datetime.now(timezone.utc) - timedelta(days=ASK_DAYS)).replace(microsecond=0).isoformat()
    with connect() as conn:
        if not conn.execute(
            adapt_sql("SELECT 1 FROM school_students WHERE user_id = ? AND school_id = ? AND follow = 1"),
            (int(student_id), int(school_id)),
        ).fetchone():
            raise CompanyError("school.error.student", status=404)
        return bool(
            conn.execute(
                adapt_sql("UPDATE school_students SET placement_asked_at = ? WHERE user_id = ? AND placement_asked_at < ?"),
                (now_iso(), int(student_id), limit),
            ).rowcount
        )


def plan(school_id: int, author_id: int, student_id: int, mode: str, visits_at: str) -> str:
    """A visit to come, or one that already took place and still needs its report. Returns the moment in UTC."""
    if mode not in MODES:
        raise CompanyError("company.error.status")
    now = datetime.now(timezone.utc)
    try:
        moment = datetime.fromisoformat(visits_at.replace("Z", "+00:00"))
        if moment.tzinfo is None or not now - timedelta(days=400) < moment < now + timedelta(days=400):
            raise ValueError("too far or without a time zone")
        moment = moment.astimezone(timezone.utc).replace(second=0, microsecond=0)
    except (ValueError, OverflowError) as exc:
        raise CompanyError("company.error.interview_date") from exc
    with connect() as conn:
        known = conn.execute(
            adapt_sql(
                """
                SELECT (SELECT COUNT(*) FROM school_visits v WHERE v.user_id = p.user_id) AS visits
                FROM school_placements p WHERE p.user_id = ? AND p.school_id = ?
                """
            ),
            (int(student_id), int(school_id)),
        ).fetchone()
        if not known:
            raise CompanyError("school.error.student", status=404)
        if int(known["visits"]) >= MAX_VISITS:
            raise CompanyError("school.error.too_many_visits", count=MAX_VISITS)
        conn.execute(
            adapt_sql(
                "INSERT INTO school_visits (user_id, school_id, author_id, mode, visits_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)"
            ),
            (int(student_id), int(school_id), int(author_id), mode, moment.isoformat(), now_iso()),
        )
    return moment.isoformat()


def report(school_id: int, author_id: int, visit_id: int, level: str, text: str) -> None:
    """Once the visit took place. Any adviser of the school can write it, and correct it."""
    if level not in LEVELS:
        raise CompanyError("company.error.status")
    with connect() as conn:
        if not conn.execute(
            adapt_sql(
                """
                UPDATE school_visits SET level = ?, report = ?, author_id = ?, updated_at = ?
                WHERE id = ? AND school_id = ? AND visits_at <= ?
                """
            ),
            (
                level, text.replace("\x00", "").strip()[:MAX_REPORT], int(author_id), now_iso(),
                int(visit_id), int(school_id), datetime.now(timezone.utc).isoformat(),
            ),
        ).rowcount:
            raise CompanyError("school.error.visit", status=404)


def cancel(school_id: int, visit_id: int) -> tuple[int, bool]:
    """The student, and whether the visit was still to come: they are then told."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql("DELETE FROM school_visits WHERE id = ? AND school_id = ? RETURNING user_id, visits_at"),
            (int(visit_id), int(school_id)),
        ).fetchone()
    if not row:
        raise CompanyError("school.error.visit", status=404)
    return int(row["user_id"]), row["visits_at"] > datetime.now(timezone.utc).isoformat()


def in_calendar(user: dict[str, Any]) -> list[dict[str, Any]]:
    """For the calendar of a school, of its advisers or of a student: visits not reported yet."""
    if user["account_type"] not in ("school", "candidate"):
        return []
    school = user["account_type"] == "school"
    column, number = ("v.school_id", user["school_id"]) if school else ("v.user_id", user["id"])
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT v.id, v.mode, v.visits_at, v.updated_at, p.company, p.city, p.tutor_contact, u.full_name
                FROM school_visits v JOIN school_placements p ON p.user_id = v.user_id JOIN users u ON u.id = v.user_id
                WHERE {column} = ? AND v.level = '' ORDER BY v.visits_at
                """
            ),
            (int(number),),
        ).fetchall()
    return [
        {
            "uid": f"visite-{row['id']}", "starts_at": row["visits_at"], "updated_at": row["updated_at"],
            "name": f"{row['full_name']}, {row['company']}" if school else row["company"],
            "place": " ".join((row["company"], row["city"])).strip() if row["mode"] == "onsite" else "",
        }
        for row in rows
    ]
