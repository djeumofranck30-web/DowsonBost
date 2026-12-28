"""Candidates who invite their friends, with one link each.

The candidate sends the link: the site writes to nobody. The friend is told, before signing up, that their first
name and the date will be shown, and can refuse. Nothing is paid or promised: the friends count, that is all.
"""

from __future__ import annotations

import secrets
from typing import Any

from database import adapt_sql, connect
from observability import get_logger
from services.companies import CompanyError, now_iso

logger = get_logger(__name__)

MAX_LISTED = 100


def ensure_referral_tables(conn: Any) -> None:
    for sql in (
        # ``seen``: friends already announced to the person.
        """
        CREATE TABLE IF NOT EXISTS referral_links (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            code TEXT NOT NULL UNIQUE,
            seen INTEGER NOT NULL DEFAULT 0
        )
        """,
        # ``user_id`` is the friend.
        """
        CREATE TABLE IF NOT EXISTS referrals (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            referrer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS referrals_referrer_idx ON referrals (referrer_id)",
    ):
        conn.execute(sql)


def _first_name(full_name: Any) -> str:
    return (str(full_name or "").split() or [""])[0][:40]


def _referrer(conn: Any, code: str) -> Any:
    return conn.execute(
        adapt_sql(
            """
            SELECT u.id, u.full_name FROM referral_links l JOIN users u ON u.id = l.user_id
            WHERE l.code = ? AND u.blocked_at = ''
            """
        ),
        (code,),
    ).fetchone()


def read_link(code: str) -> dict[str, str]:
    """Open to visitors: the first name of the one who invites."""
    with connect() as conn:
        found = _referrer(conn, code)
    if not found:
        raise CompanyError("referral.error.link", status=404)
    return {"name": _first_name(found["full_name"])}


def _friends(conn: Any, user_id: int) -> list[dict[str, Any]]:
    """An address not confirmed yet may be anyone's: the name waits."""
    rows = conn.execute(
        adapt_sql(
            """
            SELECT u.full_name, u.email_verified, r.created_at FROM referrals r JOIN users u ON u.id = r.user_id
            WHERE r.referrer_id = ? AND u.blocked_at = '' ORDER BY r.created_at DESC, r.user_id DESC
            """
        ),
        (user_id,),
    ).fetchall()
    return [
        {
            "name": _first_name(row["full_name"]) if row["email_verified"] else "",
            "confirmed": bool(row["email_verified"]),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def home(user_id: int) -> dict[str, Any]:
    """The link, made the first time it is asked for, and the friends that came."""
    with connect() as conn:
        conn.execute(
            adapt_sql("INSERT INTO referral_links (user_id, code) VALUES (?, ?) ON CONFLICT (user_id) DO NOTHING"),
            (user_id, secrets.token_urlsafe(9)),
        )
        link = conn.execute(adapt_sql("SELECT code, seen FROM referral_links WHERE user_id = ?"), (user_id,)).fetchone()
        friends = _friends(conn, user_id)
    count = sum(friend["confirmed"] for friend in friends)
    return {"code": link["code"], "count": count, "news": max(0, count - int(link["seen"])), "friends": friends[:MAX_LISTED]}


def mark_seen(user_id: int, count: int) -> None:
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE referral_links SET seen = ? WHERE user_id = ?"), (count, user_id))


def remember(email: str, code: str) -> None:
    """After the sign-up of a new account. A link that stopped working never prevents it. Never raises."""
    if not code:
        return
    try:
        with connect() as conn:
            referrer = _referrer(conn, code)
            if referrer:
                conn.execute(
                    adapt_sql(
                        """
                        INSERT INTO referrals (user_id, referrer_id, created_at)
                        SELECT id, ?, ? FROM users WHERE email = ? AND id <> ? ON CONFLICT (user_id) DO NOTHING
                        """
                    ),
                    (int(referrer["id"]), now_iso(), email.strip().lower(), int(referrer["id"])),
                )
    except Exception:  # noqa: BLE001
        logger.exception("Referral not kept")


def referral_data(user_id: int) -> dict[str, Any]:
    """For the copy of their data that a person asks for."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT u.full_name FROM referrals r JOIN users u ON u.id = r.referrer_id WHERE r.user_id = ?"),
            (user_id,),
        ).fetchone()
        return {"invited_by": _first_name(row["full_name"]) if row else "", "invited_friends": _friends(conn, user_id)}
