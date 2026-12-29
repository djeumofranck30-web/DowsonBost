"""Forums and meetings of the schools: companies and students sign up, the school reads who comes.

A company sees the events of its country. A student sees those of their school, and those open to everybody.
Signing up gives the name to the school that organises, which the page says before.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect, database_backend
from services import companies
from services.companies import STATUS_APPROVED, CompanyError, now_iso
from services.local_time import zone_of

MAX_EVENTS = 100
MAX_TEXT = 3000
MINE, ALL = "mine", "all"


def ensure_event_tables(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    for sql in (
        f"""
        CREATE TABLE IF NOT EXISTS school_events (
            id {pk},
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            starts_at TEXT NOT NULL,
            duration INTEGER NOT NULL,
            place TEXT NOT NULL DEFAULT '',
            audience TEXT NOT NULL DEFAULT 'mine',
            companies INTEGER NOT NULL DEFAULT 1,
            seats INTEGER NOT NULL DEFAULT 0,
            cancelled_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS school_events_school_idx ON school_events (school_id, starts_at)",
        # ``company_id``: 0 for a student. One line by company, whoever signs it up.
        """
        CREATE TABLE IF NOT EXISTS school_event_people (
            event_id INTEGER NOT NULL REFERENCES school_events(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL DEFAULT 0,
            message TEXT NOT NULL DEFAULT '',
            reminded_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            PRIMARY KEY (event_id, user_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS school_event_people_user_idx ON school_event_people (user_id)",
    ):
        conn.execute(sql)


def _line(value: str, limit: int) -> str:
    return " ".join(value.replace("\x00", "").split())[:limit]


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    title, place = _line(data["title"], 160), _line(data["place"], 300)
    if len(title) < 3:
        raise CompanyError("school.error.event_title")
    if len(place) < 2:
        raise CompanyError("school.error.event_place")
    try:
        moment = datetime.fromisoformat(str(data["starts_at"]).replace("Z", "+00:00"))
        if moment.tzinfo is None or moment <= datetime.now(timezone.utc):
            raise ValueError("past or without a time zone")
    except (ValueError, OverflowError) as exc:
        raise CompanyError("company.error.interview_date") from exc
    return {
        "title": title, "place": place, "description": data["description"].replace("\x00", "").strip()[:MAX_TEXT],
        "starts_at": moment.astimezone(timezone.utc).replace(second=0, microsecond=0).isoformat(),
        "duration": max(15, min(3 * 24 * 60, int(data["duration"]))),
        "audience": ALL if data["audience"] == ALL else MINE,
        "companies": int(bool(data["companies"])), "seats": max(0, min(100_000, int(data["seats"]))),
    }


def save(school_id: int, data: dict[str, Any], event_id: int | None = None) -> int:
    clean = _clean(data)
    with connect() as conn:
        if event_id is not None:
            if not conn.execute(
                adapt_sql(
                    f"""
                    UPDATE school_events SET {", ".join(f"{name} = ?" for name in clean)}
                    WHERE id = ? AND school_id = ? AND cancelled_at = ''
                    """
                ),
                (*clean.values(), int(event_id), int(school_id)),
            ).rowcount:
                raise CompanyError("school.error.event", status=404)
            return int(event_id)
        used = conn.execute(
            adapt_sql("SELECT COUNT(*) AS n FROM school_events WHERE school_id = ?"), (int(school_id),)
        ).fetchone()
        if int(used["n"]) >= MAX_EVENTS:
            raise CompanyError("school.error.too_many_events", count=MAX_EVENTS)
        row = conn.execute(
            adapt_sql(
                f"""
                INSERT INTO school_events (school_id, {", ".join(clean)}, created_at)
                VALUES (?, {", ".join("?" for _ in clean)}, ?) RETURNING id
                """
            ),
            (int(school_id), *clean.values(), now_iso()),
        ).fetchone()
    return int(row["id"])


_EVENTS = """
    SELECT e.*, s.name AS school, s.city, s.country,
        (SELECT COUNT(*) FROM school_event_people p WHERE p.event_id = e.id AND p.company_id = 0) AS students,
        (SELECT COUNT(*) FROM school_event_people p WHERE p.event_id = e.id AND p.company_id <> 0) AS firms
    FROM school_events e JOIN schools s ON s.user_id = e.school_id
"""


def _since() -> str:
    """An event stays on the pages until the day after."""
    return (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()


def _view(row: Any) -> dict[str, Any]:
    keys = ("id", "title", "description", "starts_at", "duration", "place", "audience", "seats", "school", "city")
    return {
        **{key: row[key] for key in keys}, "school_id": int(row["school_id"]), "companies": bool(row["companies"]),
        "firms": int(row["firms"]), "students": int(row["students"]),
        "full": bool(row["seats"]) and int(row["students"]) >= int(row["seats"]),
    }


def events_of_school(school_id: int) -> list[dict[str, Any]]:
    """With the people who come. Past events stay six months."""
    oldest = (datetime.now(timezone.utc) - timedelta(days=183)).isoformat()
    with connect() as conn:
        events = conn.execute(
            adapt_sql(f"{_EVENTS} WHERE e.school_id = ? AND e.cancelled_at = '' AND e.starts_at > ? ORDER BY e.starts_at"),
            (int(school_id), oldest),
        ).fetchall()
        people = conn.execute(
            adapt_sql(
                """
                SELECT p.event_id, p.company_id, p.message, u.full_name, u.email, u.phone, COALESCE(c.name, '') AS company
                FROM school_event_people p JOIN school_events e ON e.id = p.event_id JOIN users u ON u.id = p.user_id
                LEFT JOIN companies c ON c.user_id = p.company_id
                WHERE e.school_id = ? ORDER BY LOWER(COALESCE(c.name, '')), LOWER(u.full_name)
                """
            ),
            (int(school_id),),
        ).fetchall()
    now = datetime.now(timezone.utc).isoformat()
    return [
        {
            **_view(event), "over": event["starts_at"] < now,
            "coming": [
                # The address of a student is not given: the school writes to them in its own way.
                {"company": one["company"], "name": one["full_name"], "message": one["message"],
                 "email": one["email"] if one["company_id"] else "", "phone": one["phone"] if one["company_id"] else ""}
                for one in people if one["event_id"] == event["id"]
            ],
        }
        for event in events
    ]


def cancel(school_id: int, event_id: int) -> dict[str, Any]:
    """Returns the event, and who to tell."""
    with connect() as conn:
        event = conn.execute(
            adapt_sql(f"{_EVENTS} WHERE e.id = ? AND e.school_id = ? AND e.cancelled_at = ''"), (int(event_id), int(school_id))
        ).fetchone()
        if not event:
            raise CompanyError("school.error.event", status=404)
        people = conn.execute(
            adapt_sql("SELECT user_id FROM school_event_people WHERE event_id = ?"), (int(event_id),)
        ).fetchall()
        conn.execute(adapt_sql("UPDATE school_events SET cancelled_at = ? WHERE id = ?"), (now_iso(), int(event_id)))
    return {**_view(event), "people": [int(row["user_id"]) for row in people]}


def tell_cancelled(event: dict[str, Any]) -> None:
    for user_id in event["people"]:
        companies.notify(user_id, "event_cancelled", "/rencontres", company=event["school"], title=event["title"])


# --- Those who come -------------------------------------------------------


def _open_to(user: dict[str, Any]) -> tuple[str, list[Any]]:
    if user["account_type"] == "company":
        return "e.companies = 1 AND s.country = (SELECT country FROM companies WHERE user_id = ?)", [int(user["company_id"])]
    return (
        "(e.audience = 'all' OR e.school_id = (SELECT school_id FROM school_students WHERE user_id = ?))",
        [int(user["id"])],
    )


def upcoming(user: dict[str, Any], event_id: int | None = None) -> list[dict[str, Any]]:
    """For a company or a candidate. ``coming``: this account signed up, or a colleague did."""
    clause, values = _open_to(user)
    if event_id is not None:
        clause, values = f"{clause} AND e.id = ?", [*values, int(event_id)]
    company = user["account_type"] == "company"
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                {_EVENTS} WHERE {clause} AND e.cancelled_at = '' AND e.starts_at > ? AND s.status = ?
                ORDER BY e.starts_at LIMIT 100
                """
            ),
            (*values, _since(), STATUS_APPROVED),
        ).fetchall()
        mine = conn.execute(
            adapt_sql(
                f"SELECT event_id, message FROM school_event_people WHERE {'company_id' if company else 'user_id'} = ?"
            ),
            (int(user["company_id"] if company else user["id"]),),
        ).fetchall()
    signed = {int(row["event_id"]): row["message"] for row in mine}
    return [
        {**_view(row), "coming": int(row["id"]) in signed, "message": signed.get(int(row["id"]), "")} for row in rows
    ]


def sign_up(user: dict[str, Any], event_id: int, message: str) -> dict[str, Any]:
    """Returns the event: the school is told when a company comes."""
    event = next(iter(upcoming(user, event_id)), None)
    if not event:
        raise CompanyError("school.error.event", status=404)
    company_id = int(user["company_id"]) if user["account_type"] == "company" else 0
    if not company_id and event["full"] and not event["coming"]:
        raise CompanyError("school.error.event_full")
    with connect() as conn:
        if company_id:  # a colleague may have done it
            conn.execute(
                adapt_sql("DELETE FROM school_event_people WHERE event_id = ? AND company_id = ? AND user_id <> ?"),
                (int(event_id), company_id, int(user["id"])),
            )
        conn.execute(
            adapt_sql(
                """
                INSERT INTO school_event_people (event_id, user_id, company_id, message, created_at)
                VALUES (?, ?, ?, ?, ?) ON CONFLICT (event_id, user_id) DO UPDATE SET message = excluded.message
                """
            ),
            (int(event_id), int(user["id"]), company_id, message.replace("\x00", "").strip()[:500], now_iso()),
        )
    return event


def withdraw(user: dict[str, Any], event_id: int) -> None:
    column = "company_id" if user["account_type"] == "company" else "user_id"
    with connect() as conn:
        conn.execute(
            adapt_sql(f"DELETE FROM school_event_people WHERE event_id = ? AND {column} = ?"),
            (int(event_id), int(user["company_id"] if column == "company_id" else user["id"])),
        )


def events_of_person(user: dict[str, Any]) -> list[dict[str, Any]]:
    """For the calendar and the copy of the data."""
    if user["account_type"] == "school":
        return [event for event in events_of_school(int(user["school_id"])) if not event["over"]]
    return [event for event in upcoming(user) if event["coming"]]


def run_due_event_reminders(now: datetime | None = None) -> dict[str, int]:
    """The day before, once each. One failure never stops the others."""
    from services.interviews import format_moment

    now, counts = now or datetime.now(timezone.utc), {"sent": 0, "failed": 0}
    with connect() as conn:
        due = conn.execute(
            adapt_sql(
                """
                SELECT p.event_id, p.user_id, e.title, e.starts_at, e.place, s.name, s.country, u.preferred_language
                FROM school_event_people p JOIN school_events e ON e.id = p.event_id
                JOIN schools s ON s.user_id = e.school_id JOIN users u ON u.id = p.user_id
                WHERE p.reminded_at = '' AND e.cancelled_at = '' AND e.starts_at > ? AND e.starts_at <= ?
                """
            ),
            (now.isoformat(), (now + timedelta(hours=24)).isoformat()),
        ).fetchall()
    for row in due:
        with connect() as conn:
            conn.execute(
                adapt_sql("UPDATE school_event_people SET reminded_at = ? WHERE event_id = ? AND user_id = ?"),
                (now_iso(), row["event_id"], row["user_id"]),
            )
        when = format_moment(row["starts_at"], zone_of(row["country"]), str(row["preferred_language"] or "fr"))
        sent = companies.notify(
            int(row["user_id"]), "event_reminder", "/rencontres",
            company=row["name"], title=row["title"], date=when, place=row["place"],
        )
        counts["sent" if sent else "failed"] += 1
    return counts
