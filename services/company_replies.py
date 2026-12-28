"""Messages a company keeps to write faster to candidates. Shared by its recruiters.

``{prenom}`` stands for the first name of the candidate: the interface fills it in.
"""

from __future__ import annotations

from typing import Any

from database import adapt_sql, connect
from services.companies import CompanyError, now_iso

MAX_REPLIES = 20
MAX_NAME = 60
MAX_BODY = 4000  # as long as a message


def list_replies(company_id: int) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT id, name, body FROM company_replies WHERE company_id = ? ORDER BY LOWER(name), id"),
            (int(company_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def add_reply(company_id: int, name: str, body: str) -> list[dict[str, Any]]:
    name = " ".join(name.replace("\x00", "").split())[:MAX_NAME]
    body = body.replace("\x00", "").strip()[:MAX_BODY]
    if not name or not body:
        raise CompanyError("company.error.reply_empty")
    if len(list_replies(company_id)) >= MAX_REPLIES:
        raise CompanyError("company.error.reply_limit")
    with connect() as conn:
        conn.execute(
            adapt_sql("INSERT INTO company_replies (company_id, name, body, created_at) VALUES (?, ?, ?, ?)"),
            (int(company_id), name, body, now_iso()),
        )
    return list_replies(company_id)


def delete_reply(company_id: int, reply_id: int) -> list[dict[str, Any]]:
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM company_replies WHERE id = ? AND company_id = ?"), (int(reply_id), int(company_id))
        )
    return list_replies(company_id)
