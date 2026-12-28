"""Candidates a company keeps in mind for later, with a note and a date to write to them again.

The candidate knows: they are told, see which companies keep them, and leave with one button. Two years at most.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from database import adapt_sql, connect
from observability import get_logger
from persistence import _json_dumps, _json_loads, init_persistence_tables
from services import companies
from services.companies import CompanyError, now_iso
from services.company_offers import candidate_reachable, short_name

logger = get_logger(__name__)

MAX_PEOPLE = 1000
MAX_NOTE = 1000
MAX_TAGS = 8


def ensure_pool_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS company_pool (
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            note TEXT NOT NULL DEFAULT '',
            tags_json TEXT NOT NULL DEFAULT '[]',
            remind_on TEXT NOT NULL DEFAULT '',
            added_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (company_id, user_id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS company_pool_user_idx ON company_pool (user_id)")


def list_pool(company_id: int) -> list[dict[str, Any]]:
    """Those to write to first. The full name comes with an application, as everywhere."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT p.*, u.full_name, u.target_job_title, u.search_status, u.blocked_at, u.visible_to_companies,
                    a.full_name AS author, k.id AS conversation_id,
                    (SELECT MAX(id) FROM company_applications x
                     WHERE x.user_id = p.user_id AND x.company_id = p.company_id) AS application_id,
                    (SELECT x.offer_id FROM company_applications x
                     WHERE x.user_id = p.user_id AND x.company_id = p.company_id ORDER BY x.id DESC LIMIT 1) AS offer_id,
                    (SELECT MAX(m.created_at) FROM company_messages m WHERE m.conversation_id = k.id) AS last_message_at
                FROM company_pool p JOIN users u ON u.id = p.user_id
                LEFT JOIN users a ON a.id = p.added_by
                LEFT JOIN company_conversations k ON k.user_id = p.user_id AND k.company_id = p.company_id
                WHERE p.company_id = ?
                ORDER BY CASE WHEN p.remind_on = '' THEN 1 ELSE 0 END, p.remind_on, p.created_at DESC
                """
            ),
            (int(company_id),),
        ).fetchall()
    today = date.today().isoformat()
    return [
        {
            "id": int(row["user_id"]),
            "name": row["full_name"] if row["application_id"] else short_name(row["full_name"]),
            "title": row["target_job_title"] or "",
            "search_status": row["search_status"],
            "note": row["note"],
            "tags": _json_loads(row["tags_json"], []),
            "remind_on": row["remind_on"],
            "due": bool(row["remind_on"]) and row["remind_on"] <= today,
            "author": row["author"] or "",
            "added_at": row["created_at"],
            "conversation_id": row["conversation_id"],
            "application_id": row["application_id"],
            "offer_id": row["offer_id"],
            "last_message_at": row["last_message_at"] or "",
            # They no longer want to be found, and never applied: nobody can write to them.
            "reachable": not row["blocked_at"]
            and bool(row["application_id"] or (row["visible_to_companies"] and row["search_status"] != "closed")),
        }
        for row in rows
    ]


def keep(
    company_id: int, author_id: int, candidate_id: int, *, note: str = "", tags: list[str] | None = None,
    remind_on: str = "",
) -> bool:
    """Adds or changes. True when the candidate was not in the pool: they are told."""
    candidate_reachable(company_id, candidate_id)
    if remind_on:
        try:
            remind_on = date.fromisoformat(remind_on).isoformat()
        except ValueError as exc:
            raise CompanyError("company.error.pool_date") from exc
    clean = list(dict.fromkeys(filter(None, (" ".join(str(tag).replace("\x00", "").split())[:30] for tag in tags or []))))
    note, now = note.replace("\x00", "").strip()[:MAX_NOTE], now_iso()
    with connect() as conn:
        known = conn.execute(
            adapt_sql("SELECT 1 FROM company_pool WHERE company_id = ? AND user_id = ?"),
            (int(company_id), int(candidate_id)),
        ).fetchone()
        count = conn.execute(
            adapt_sql("SELECT COUNT(*) AS n FROM company_pool WHERE company_id = ?"), (int(company_id),)
        ).fetchone()
        if not known and int(count["n"]) >= MAX_PEOPLE:
            raise CompanyError("company.error.pool_full", count=MAX_PEOPLE)
        conn.execute(
            adapt_sql(
                """
                INSERT INTO company_pool
                    (company_id, user_id, note, tags_json, remind_on, added_by, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (company_id, user_id) DO UPDATE SET note = EXCLUDED.note, tags_json = EXCLUDED.tags_json,
                    remind_on = EXCLUDED.remind_on, updated_at = EXCLUDED.updated_at
                """
            ),
            (
                int(company_id), int(candidate_id), note, _json_dumps(clean[:MAX_TAGS]), remind_on, int(author_id),
                now, now,
            ),
        )
    return not known


def remove(company_id: int, candidate_id: int) -> bool:
    with connect() as conn:
        return bool(
            conn.execute(
                adapt_sql("DELETE FROM company_pool WHERE company_id = ? AND user_id = ?"),
                (int(company_id), int(candidate_id)),
            ).rowcount
        )


def companies_keeping(user_id: int) -> list[dict[str, Any]]:
    """For the candidate, who also reads the note: it is about them."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT p.company_id AS id, c.name, p.note, p.tags_json, p.created_at
                FROM company_pool p JOIN companies c ON c.user_id = p.company_id WHERE p.user_id = ? ORDER BY c.name
                """
            ),
            (int(user_id),),
        ).fetchall()
    return [{**dict(row), "tags": _json_loads(row["tags_json"], [])} for row in rows]


def run_due_pool_reminders(today: date | None = None) -> dict[str, int]:
    """One e-mail to the recruiter when their dates come, with how many people to write to."""
    init_persistence_tables()
    day, counts = (today or date.today()).isoformat(), {"sent": 0, "failed": 0}
    with connect() as conn:
        due = conn.execute(
            adapt_sql(
                """
                SELECT COALESCE(p.added_by, p.company_id) AS reader, COUNT(*) AS n FROM company_pool p
                LEFT JOIN user_notification_settings s ON s.user_id = COALESCE(p.added_by, p.company_id)
                WHERE p.remind_on <> '' AND p.remind_on <= ? AND p.remind_on > COALESCE(s.pool_told_on, '')
                GROUP BY COALESCE(p.added_by, p.company_id)
                """
            ),
            (day,),
        ).fetchall()
    for row in due:
        if _told_today(int(row["reader"]), day):
            continue
        sent = companies.notify(int(row["reader"]), "pool_reminder", "/vivier", count=int(row["n"]))
        counts["sent" if sent else "failed"] += 1
    return counts


def _told_today(user_id: int, day: str) -> bool:
    """Marks the day; True when it was already marked. A stopped run must not write twice."""
    with connect() as conn:
        conn.execute(
            adapt_sql("INSERT INTO user_notification_settings (user_id) VALUES (?) ON CONFLICT DO NOTHING"), (user_id,)
        )
        return not conn.execute(
            adapt_sql(
                "UPDATE user_notification_settings SET pool_told_on = ? WHERE user_id = ? AND COALESCE(pool_told_on, '') <> ?"
            ),
            (day, user_id, day),
        ).rowcount
