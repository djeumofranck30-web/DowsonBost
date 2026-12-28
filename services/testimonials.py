"""Testimonials of the home page: written by the person, published after a look, taken back at any time.

Nobody writes in the name of somebody else: the text comes from the account it speaks for, with the agreement to show
the name. The administrator accepts or refuses it, and never changes a word.
"""

from __future__ import annotations

from typing import Any

from database import adapt_sql, connect
from services.companies import CompanyError, now_iso

WAITING, ONLINE, REFUSED = "waiting", "online", "refused"
MIN_TEXT, MAX_TEXT = 40, 600


def ensure_testimonials_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS testimonials (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            body TEXT NOT NULL,
            job TEXT NOT NULL DEFAULT '',
            locale TEXT NOT NULL DEFAULT 'fr',
            status TEXT NOT NULL,
            agreed_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )


def write(user: dict[str, Any], body: str, job: str, agreed: bool) -> None:
    """A changed text is looked at again before it shows."""
    body, job = body.replace("\x00", "").strip(), " ".join(job.replace("\x00", "").split())[:100]
    if not agreed:
        raise CompanyError("testimonial.error.agreement")
    if not MIN_TEXT <= len(body) <= MAX_TEXT:
        raise CompanyError("testimonial.error.length", least=MIN_TEXT, most=MAX_TEXT)
    now = now_iso()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO testimonials (user_id, body, job, locale, status, agreed_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (user_id) DO UPDATE SET body = excluded.body, job = excluded.job,
                    locale = excluded.locale, status = excluded.status, agreed_at = excluded.agreed_at
                """
            ),
            (int(user["id"]), body, job, user.get("preferred_language") or "fr", WAITING, now, now),
        )


def mine(user_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT body, job, status, created_at FROM testimonials WHERE user_id = ?"), (int(user_id),)
        ).fetchone()
    return dict(row) if row else None


def take_back(user_id: int) -> None:
    with connect() as conn:
        conn.execute(adapt_sql("DELETE FROM testimonials WHERE user_id = ?"), (int(user_id),))


def _read(status: str | None) -> list[dict[str, Any]]:
    clause, values = ("AND t.status = ?", (status,)) if status else ("", ())
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT t.*, u.full_name, u.account_type, COALESCE(c.name, s.name, '') AS organisation,
                    COALESCE(c.city, s.city, '') AS city
                FROM testimonials t JOIN users u ON u.id = t.user_id
                LEFT JOIN company_members m ON m.user_id = u.id
                LEFT JOIN companies c ON c.user_id = COALESCE(m.company_id, u.id)
                LEFT JOIN schools s ON s.user_id = COALESCE(m.company_id, u.id)
                WHERE u.blocked_at = '' {clause} ORDER BY t.created_at DESC LIMIT 100
                """
            ),
            values,
        ).fetchall()
    return [
        {
            **{key: row[key] for key in ("body", "job", "locale", "organisation", "city")},
            "name": row["full_name"], "kind": row["account_type"],
            **({} if status else {"id": int(row["user_id"]), "status": row["status"], "created_at": row["created_at"]}),
        }
        for row in rows
    ]


def online() -> list[dict[str, Any]]:
    return _read(ONLINE)[:12]


def to_look_at() -> list[dict[str, Any]]:
    """All of them, those that wait first."""
    return sorted(_read(None), key=lambda one: one["status"] != WAITING)


def decide(user_id: int, accepted: bool) -> None:
    with connect() as conn:
        if not conn.execute(
            adapt_sql("UPDATE testimonials SET status = ? WHERE user_id = ?"),
            (ONLINE if accepted else REFUSED, int(user_id)),
        ).rowcount:
            raise CompanyError("testimonial.error.not_found", status=404)
