"""The report of a school: how many of its students joined and found a contract, month after month.

The figures are only worth the answers of the students. So the site asks those who still search, on their home
page and at most once every ``NEWS_DAYS``, whether they found; the school can also have them asked by e-mail.
Numbers only: no name, and nothing that would tell the story of one student.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from database import adapt_sql, connect
from services.companies import STATUS_APPROVED, CompanyError, notify, now_iso
from services.school_outcomes import read_outcomes
from services.schools import BY_HIRE, _known_school

MONTHS = 12
NEWS_DAYS = 30
MAX_ASKED = 500
# Under this number, a delay would tell how long one given student took.
_ENOUGH = 3


def _since() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=NEWS_DAYS)).replace(microsecond=0).isoformat()


# Joined, or last said something, before a given moment, and still searching.
_SILENT = "s.found_at = '' AND s.joined_at < ? AND s.checked_at < ?"


def _last_months(now: datetime) -> list[str]:
    """« 2026-12 », the latest first."""
    first = now.year * 12 + now.month - 1
    return [f"{number // 12}-{number % 12 + 1:02d}" for number in range(first, first - MONTHS, -1)]


def read_report(school_id: int) -> dict[str, Any]:
    school = _known_school(school_id)
    if school["status"] != STATUS_APPROVED:
        raise CompanyError("school.error.not_approved", status=403)
    since, now = _since(), datetime.now(timezone.utc)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT joined_at, found_at, found_by, checked_at FROM school_students WHERE school_id = ?"),
            (int(school_id),),
        ).fetchall()
        to_ask = len(_to_ask(conn, school_id))
        outcomes = read_outcomes(conn, school_id)
    found = [row for row in rows if row["found_at"]]
    searching = [row for row in rows if not row["found_at"]]
    silent = sum(1 for row in searching if row["joined_at"] < since and row["checked_at"] < since)
    # Someone who had already found when they joined did not wait.
    delays = [
        max(0, (datetime.fromisoformat(row["found_at"]) - datetime.fromisoformat(row["joined_at"])).days) for row in found
    ]
    months = {name: {"month": name, "joined": 0, "found": 0} for name in _last_months(now)}
    for row in rows:
        for kind in ("joined", "found"):
            if (line := months.get(row[f"{kind}_at"][:7])) is not None:
                line[kind] += 1
    return {
        "name": school["name"],
        "city": school["city"],
        "made_at": now_iso(),
        "students": len(rows),
        "found": len(found),
        "hired_here": sum(1 for row in found if row["found_by"] == BY_HIRE),
        "searching": len(searching),
        "silent": silent,
        "to_ask": to_ask,
        "median_days": round(median(delays)) if len(delays) >= _ENOUGH else None,
        "months": list(months.values()),
        "outcomes": outcomes,
    }


def _to_ask(conn: Any, school_id: int) -> list[int]:
    """Those without news, not already written to this month."""
    since = _since()
    rows = conn.execute(
        adapt_sql(
            f"""
            SELECT s.user_id FROM school_students s JOIN users u ON u.id = s.user_id
            WHERE s.school_id = ? AND {_SILENT} AND s.news_asked_at < ? AND u.blocked_at = '' AND u.email_verified = 1
            ORDER BY s.user_id LIMIT ?
            """
        ),
        (int(school_id), since, since, since, MAX_ASKED),
    ).fetchall()
    return [int(row["user_id"]) for row in rows]


def ask_news(school_id: int) -> tuple[str, list[int]]:
    """The name of the school and the students to write to, see ``write``. Each one is taken once."""
    school = _known_school(school_id)
    if school["status"] != STATUS_APPROVED:
        raise CompanyError("school.error.not_approved", status=403)
    since, now, asked = _since(), now_iso(), []
    with connect() as conn:
        for user_id in _to_ask(conn, school_id):
            taken = conn.execute(
                adapt_sql("UPDATE school_students SET news_asked_at = ? WHERE user_id = ? AND news_asked_at < ?"),
                (now, user_id, since),
            ).rowcount
            if taken:
                asked.append(user_id)
    return str(school["name"]), asked


def write(name: str, student_ids: list[int]) -> None:
    """Run in background: ``notify`` never raises."""
    for student_id in student_ids:
        notify(student_id, "student_news", "/", company=name)


def question_for(user_id: int) -> str:
    """The name of the school of a student without news, or nothing to ask."""
    since = _since()
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT c.name FROM school_students s JOIN schools c ON c.user_id = s.school_id
                WHERE s.user_id = ? AND {_SILENT}
                """
            ),
            (int(user_id), since, since),
        ).fetchone()
    return str(row["name"]) if row else ""
