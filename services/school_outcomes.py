"""Six and twelve months after the end of their training, do the former students work?

The end of the training is the one of the group, given by the school. Each student is asked twice, on their home page
and by one e-mail, whether they had found or not: the figures would otherwise only speak of those who did. The school
reads numbers, never who answered what. The share is counted among those who answered and did not go on studying, as
the French figures do (InserJeunes): the page says so.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect, database_backend, existing_columns
from services.companies import STATUS_APPROVED, CompanyError, notify, now_iso

STAGES = (6, 12)
JOB, STUDIES, SEARCHING, OTHER = "job", "studies", "searching", "other"
SITUATIONS = (JOB, STUDIES, SEARCHING, OTHER)
# After this many months the memory of « at six months » is no longer right.
OPEN_MONTHS = 4
# A share of fewer people would tell the story of one of them.
ENOUGH = 5
MAX_MAILS = 500


def ensure_outcome_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS school_outcomes (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            stage INTEGER NOT NULL,
            situation TEXT NOT NULL,
            answered_at TEXT NOT NULL,
            PRIMARY KEY (user_id, stage)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS school_outcomes_school_idx ON school_outcomes (school_id)")
    guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
    for table, column, typedef in (
        ("school_groups", "ends_on", "TEXT NOT NULL DEFAULT ''"),
        # Last stage the student was written to about.
        ("school_students", "outcome_asked", "INTEGER NOT NULL DEFAULT 0"),
    ):
        if column not in existing_columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {guard}{column} {typedef}")


def forget(conn: Any, user_id: int) -> None:
    conn.execute(adapt_sql("DELETE FROM school_outcomes WHERE user_id = ?"), (int(user_id),))


def clean_end(value: str) -> str:
    """Last day of the training of a group; empty: not known yet."""
    if not value:
        return ""
    try:
        day = date.fromisoformat(value)
    except ValueError as exc:
        raise CompanyError("contract.error.date") from exc
    if not 2000 <= day.year <= date.today().year + 10:
        raise CompanyError("contract.error.date")
    return day.isoformat()


def add_months(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def stage_of(ends_on: str, today: date) -> int:
    """The question to ask now, or 0."""
    if not ends_on:
        return 0
    end = date.fromisoformat(ends_on)
    return next(
        (stage for stage in STAGES if add_months(end, stage) <= today < add_months(end, stage + OPEN_MONTHS)), 0
    )


_MEMBERS = f"""
    SELECT s.user_id, s.school_id, s.outcome_asked, g.ends_on, c.name
    FROM school_students s JOIN school_groups g ON g.id = s.group_id AND g.school_id = s.school_id
    JOIN schools c ON c.user_id = s.school_id AND c.status = '{STATUS_APPROVED}'
    JOIN users u ON u.id = s.user_id
    WHERE g.ends_on <> '' AND u.blocked_at = ''
"""


def _answered(conn: Any, user_id: int, stage: int) -> bool:
    return bool(
        conn.execute(
            adapt_sql("SELECT 1 FROM school_outcomes WHERE user_id = ? AND stage = ?"), (int(user_id), stage)
        ).fetchone()
    )


def question_for(user_id: int, today: date | None = None) -> dict[str, Any] | None:
    """On the home page of the student."""
    with connect() as conn:
        row = conn.execute(adapt_sql(f"{_MEMBERS} AND s.user_id = ?"), (int(user_id),)).fetchone()
        stage = stage_of(row["ends_on"], today or date.today()) if row else 0
        if not stage or _answered(conn, user_id, stage):
            return None
    return {"school": row["name"], "stage": stage}


def answer(user_id: int, stage: int, situation: str) -> None:
    """Can be changed while the question is open."""
    if situation not in SITUATIONS:
        raise CompanyError("company.error.status")
    with connect() as conn:
        row = conn.execute(adapt_sql(f"{_MEMBERS} AND s.user_id = ?"), (int(user_id),)).fetchone()
        if not row or stage_of(row["ends_on"], date.today()) != stage:
            raise CompanyError("school.error.outcome", status=404)
        conn.execute(
            adapt_sql(
                """
                INSERT INTO school_outcomes (user_id, school_id, stage, situation, answered_at) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (user_id, stage) DO UPDATE SET school_id = excluded.school_id,
                    situation = excluded.situation, answered_at = excluded.answered_at
                """
            ),
            (int(user_id), int(row["school_id"]), stage, situation, now_iso()),
        )


def answers_of(conn: Any, user_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        adapt_sql("SELECT stage, situation, answered_at FROM school_outcomes WHERE user_id = ? ORDER BY stage"),
        (int(user_id),),
    ).fetchall()
    return [dict(row) for row in rows]


# --- The school -----------------------------------------------------------


def _figures(stage: int, members: list[dict[str, Any]], today: date) -> dict[str, Any]:
    concerned = [one for one in members if add_months(date.fromisoformat(one["ends_on"]), stage) <= today]
    said = [one["answers"][stage] for one in concerned if stage in one["answers"]]
    counts = {name: said.count(name) for name in SITUATIONS}
    looking = len(said) - counts[STUDIES]
    return {
        "stage": stage,
        "concerned": len(concerned),
        "answered": len(said),
        "situations": counts if len(said) >= ENOUGH else None,
        "rate": round(counts[JOB] * 100 / looking) if looking >= ENOUGH else None,
    }


def read_outcomes(conn: Any, school_id: int, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    rows = conn.execute(
        adapt_sql(
            """
            SELECT s.user_id, COALESCE(g.id, 0) AS group_id, COALESCE(g.name, '') AS "group", COALESCE(g.ends_on, '') AS ends_on
            FROM school_students s LEFT JOIN school_groups g ON g.id = s.group_id AND g.school_id = s.school_id
            WHERE s.school_id = ?
            """
        ),
        (int(school_id),),
    ).fetchall()
    answers: dict[int, dict[int, str]] = {}
    for row in conn.execute(
        adapt_sql("SELECT user_id, stage, situation FROM school_outcomes WHERE school_id = ?"), (int(school_id),)
    ).fetchall():
        answers.setdefault(int(row["user_id"]), {})[int(row["stage"])] = row["situation"]
    members = [{**dict(row), "answers": answers.get(int(row["user_id"]), {})} for row in rows if row["ends_on"]]
    groups: dict[int, list[dict[str, Any]]] = {}
    for one in members:
        groups.setdefault(int(one["group_id"]), []).append(one)
    lines = [
        {"id": number, "name": group[0]["group"], "ends_on": group[0]["ends_on"],
         "rates": [_figures(stage, group, today)["rate"] for stage in STAGES]}
        for number, group in groups.items()
    ]
    return {
        "least": ENOUGH,
        "undated": len(rows) - len(members),
        "stages": [_figures(stage, members, today) for stage in STAGES],
        "groups": sorted((line for line in lines if any(rate is not None for rate in line["rates"])),
                         key=lambda line: line["ends_on"], reverse=True),
    }


def run_due_outcome_questions(now: datetime | None = None) -> dict[str, int]:
    """One e-mail for each stage, marked before it leaves so that nobody is written to twice."""
    from email_service import email_configured

    counts = {"sent": 0, "failed": 0}
    if not email_configured():
        return counts
    today = (now or datetime.now(timezone.utc)).date()
    # The first stage starts that long after the end.
    latest = add_months(today, -STAGES[0]).isoformat()
    oldest = (add_months(today, -STAGES[-1] - OPEN_MONTHS) - timedelta(days=1)).isoformat()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"{_MEMBERS} AND u.email_verified = 1 AND g.ends_on <= ? AND g.ends_on >= ? AND s.outcome_asked < ?"
                " ORDER BY s.user_id"
            ),
            (latest, oldest, STAGES[-1]),
        ).fetchall()
    due = [(row, stage) for row in rows if (stage := stage_of(row["ends_on"], today)) > int(row["outcome_asked"])]
    for row, stage in due[:MAX_MAILS]:
        user_id = int(row["user_id"])
        with connect() as conn:
            taken = conn.execute(
                adapt_sql("UPDATE school_students SET outcome_asked = ? WHERE user_id = ? AND outcome_asked < ?"),
                (stage, user_id, stage),
            ).rowcount
            wanted = taken and not _answered(conn, user_id, stage)
        if wanted:
            sent = notify(user_id, "student_outcome", "/", company=row["name"], months=stage)
            counts["sent" if sent else "failed"] += 1
    return counts
