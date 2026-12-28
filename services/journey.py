"""From the sign-up to the hire: how many candidates reach each step, and where they stop.

Only counts, for candidates who signed up in the period. A step counts those who reached it or a later one, so that
someone hired without an analysis does not make a hole. The hires are those that a company, the candidate or the
student wrote down: the real number is higher.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from database import adapt_sql, connect
from persistence import TRACKED_DEPTH

STEPS = ("signed_up", "profile", "analysis", "application", "interview", "hired")
PERIODS = (30, 90, 365, 0)
_SENT = "('applied', 'interview', 'offer', 'rejected')"

# For each step, the first moment a candidate reached it.
_FIRST = {
    "profile": "SELECT user_id, MIN(uploaded_at) AS at FROM cv_documents GROUP BY user_id",
    "analysis": f"""
        SELECT user_id, MIN(created_at) AS at FROM analyses WHERE analysis_depth <> '{TRACKED_DEPTH}' GROUP BY user_id
    """,
    "application": f"""
        SELECT user_id, MIN(at) AS at FROM (
            SELECT user_id, created_at AS at FROM company_applications
            UNION ALL SELECT user_id, status_updated_at FROM analysis_results WHERE application_status IN {_SENT}
        ) sent GROUP BY user_id
    """,
    "interview": """
        SELECT user_id, MIN(at) AS at FROM (
            SELECT user_id, updated_at AS at FROM company_interviews
            UNION ALL SELECT user_id, updated_at FROM company_applications WHERE status = 'interview'
            UNION ALL SELECT user_id, status_updated_at FROM analysis_results WHERE application_status IN ('interview', 'offer')
        ) met GROUP BY user_id
    """,
    "hired": """
        SELECT user_id, MIN(at) AS at FROM (
            SELECT user_id, updated_at AS at FROM company_applications WHERE status = 'hired'
            UNION ALL SELECT user_id, found_at FROM school_students WHERE found_at <> ''
            UNION ALL SELECT user_id, status_updated_at FROM analysis_results WHERE application_status = 'offer'
        ) taken GROUP BY user_id
    """,
}


def _days(start: str, end: str | None) -> float | None:
    try:
        first, last = (datetime.fromisoformat(value.replace("Z", "+00:00")) for value in (start, end or ""))
        first, last = (one if one.tzinfo else one.replace(tzinfo=timezone.utc) for one in (first, last))
    except ValueError:
        return None
    return max(0.0, (last - first).total_seconds() / 86_400)


def _funnel(people: list[str], signed: dict[int, str], reached: dict[str, dict[int, str]], ids: set[int]) -> list[dict[str, Any]]:
    steps, before = [], len(ids)
    total = len(ids)
    for number, step in enumerate(people):
        later = set().union(*(reached[name].keys() for name in people[number:])) & ids if number else ids
        waits = [
            days for user_id in ids & reached.get(step, {}).keys()
            if (days := _days(signed[user_id], reached[step][user_id])) is not None
        ]
        steps.append({
            "step": step, "people": len(later),
            "of_all": round(100 * len(later) / total, 1) if total else None,
            "of_before": round(100 * len(later) / before, 1) if before and number else None,
            "days": round(median(waits), 1) if number and len(waits) >= 5 else None,
        })
        before = len(later)
    return steps


def journey(days: int = 90, now: datetime | None = None) -> dict[str, Any]:
    days = days if days in PERIODS else 90
    since = "" if not days else ((now or datetime.now(timezone.utc)) - timedelta(days=days)).isoformat()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT u.id, u.created_at, CASE WHEN s.user_id IS NULL THEN 0 ELSE 1 END AS student
                FROM users u LEFT JOIN school_students s ON s.user_id = u.id
                WHERE u.account_type = 'candidate' AND u.email_verified = 1 AND u.created_at >= ?
                """
            ),
            (since,),
        ).fetchall()
        reached = {"signed_up": {}} | {
            step: {int(row["user_id"]): str(row["at"] or "") for row in conn.execute(sql).fetchall()}
            for step, sql in _FIRST.items()
        }
    signed = {int(row["id"]): str(row["created_at"]) for row in rows}
    students = {int(row["id"]) for row in rows if row["student"]}
    steps = list(STEPS)
    everybody = _funnel(steps, signed, reached, set(signed))
    drops = [(one["of_before"], one["step"]) for one in everybody[1:] if one["of_before"] is not None]
    return {
        "days": days,
        "steps": everybody,
        "students": _funnel(steps, signed, reached, students),
        "others": _funnel(steps, signed, reached, set(signed) - students),
        # Where the most people stop: the first thing to improve.
        "weakest": min(drops)[1] if drops and len(signed) >= 10 else "",
    }
