"""Private notes of a company on the applications it received.

The candidate never sees them on the site, but gets them with a copy of their
data (see gdpr_export): the recruiter is told so where the notes are written.
"""

from __future__ import annotations

from typing import Any

from database import adapt_sql, connect
from services.companies import CompanyError, now_iso

MAX_NOTE = 2000
MAX_NOTES_PER_APPLICATION = 100


def _clean(body: str) -> str:
    text = body.replace("\x00", "").strip()[:MAX_NOTE]
    if not text:
        raise CompanyError("company.error.note_empty")
    return text


def attach_notes(company_id: int, reader_id: int, applications: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds ``notes``, oldest first. ``mine``: written by the reader, who alone can change them."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT n.*, u.full_name AS author FROM company_application_notes n
                LEFT JOIN users u ON u.id = n.author_id
                WHERE n.company_id = ? ORDER BY n.id
                """
            ),
            (int(company_id),),
        ).fetchall()
    found: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        found.setdefault(int(row["application_id"]), []).append(
            {
                "id": int(row["id"]),
                "author": row["author"] or "",
                "mine": row["author_id"] == int(reader_id),
                "body": row["body"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        )
    return [{**application, "notes": found.get(int(application["id"]), [])} for application in applications]


def notes_about_candidate(user_id: int) -> dict[int, list[dict[str, Any]]]:
    """For the copy of their data: by application, without the name of the recruiter."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT application_id, body, created_at, updated_at FROM company_application_notes
                WHERE user_id = ? ORDER BY id
                """
            ),
            (int(user_id),),
        ).fetchall()
    found: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        note = dict(row)
        found.setdefault(int(note.pop("application_id")), []).append(note)
    return found


def notes_of_company(company_id: int) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT n.application_id, u.full_name AS author, n.body, n.created_at, n.updated_at
                FROM company_application_notes n LEFT JOIN users u ON u.id = n.author_id
                WHERE n.company_id = ? ORDER BY n.id
                """
            ),
            (int(company_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def add_note(company_id: int, author_id: int, application_id: int, body: str) -> None:
    body = _clean(body)
    with connect() as conn:
        application = conn.execute(
            adapt_sql(
                """
                SELECT a.user_id,
                    (SELECT COUNT(*) FROM company_application_notes n WHERE n.application_id = a.id) AS notes
                FROM company_applications a WHERE a.id = ? AND a.company_id = ?
                """
            ),
            (int(application_id), int(company_id)),
        ).fetchone()
        if not application:
            raise CompanyError("company.error.application", status=404)
        if application["notes"] >= MAX_NOTES_PER_APPLICATION:
            raise CompanyError("company.error.too_many_notes")
        now = now_iso()
        conn.execute(
            adapt_sql(
                """
                INSERT INTO company_application_notes
                    (application_id, user_id, company_id, author_id, body, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """
            ),
            (int(application_id), application["user_id"], int(company_id), int(author_id), body, now, now),
        )


def update_note(company_id: int, author_id: int, note_id: int, body: str) -> None:
    _change(
        "UPDATE company_application_notes SET body = ?, updated_at = ?",
        (_clean(body), now_iso()), company_id, author_id, note_id,
    )


def delete_note(company_id: int, author_id: int, note_id: int) -> None:
    _change("DELETE FROM company_application_notes", (), company_id, author_id, note_id)


def _change(sql: str, values: tuple[Any, ...], company_id: int, author_id: int, note_id: int) -> None:
    with connect() as conn:
        changed = conn.execute(
            adapt_sql(f"{sql} WHERE id = ? AND company_id = ? AND author_id = ?"),
            (*values, int(note_id), int(company_id), int(author_id)),
        ).rowcount
    if not changed:
        raise CompanyError("company.error.note", status=404)
