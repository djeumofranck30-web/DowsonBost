"""Companies and schools that recommend DowsonBost to others, with one link each.

The organisation sends the link itself: the site writes to nobody who did not sign up. The one that comes is told,
before it signs up, that its name, its sign-up date and whether it is approved will be shown to the one that recommended it.
"""

from __future__ import annotations

import secrets
from typing import Any

from database import adapt_sql, connect
from observability import get_logger
from services.companies import STATUS_APPROVED, CompanyError, notify, now_iso

logger = get_logger(__name__)

_ORGANISATIONS = """
    (SELECT user_id, name, status, 'company' AS kind FROM companies
     UNION ALL
     SELECT user_id, name, status, 'school' AS kind FROM schools)
"""


def ensure_recommendation_tables(conn: Any) -> None:
    for sql in (
        """
        CREATE TABLE IF NOT EXISTS recommendation_links (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            code TEXT NOT NULL UNIQUE
        )
        """,
        # ``user_id`` is the one that came.
        """
        CREATE TABLE IF NOT EXISTS recommendations (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            recommender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            thanked_at TEXT NOT NULL DEFAULT ''
        )
        """,
        "CREATE INDEX IF NOT EXISTS recommendations_recommender_idx ON recommendations (recommender_id)",
    ):
        conn.execute(sql)


def _recommender(conn: Any, code: str) -> dict[str, Any] | None:
    row = conn.execute(
        adapt_sql(
            f"""
            SELECT o.user_id, o.name, o.kind FROM recommendation_links l JOIN {_ORGANISATIONS} o ON o.user_id = l.user_id
            WHERE l.code = ? AND o.status = ?
            """
        ),
        (code, STATUS_APPROVED),
    ).fetchone()
    return dict(row) if row else None


def read_link(code: str) -> dict[str, str]:
    """Open to visitors: who recommends the site."""
    with connect() as conn:
        found = _recommender(conn, code)
    if not found:
        raise CompanyError("recommendation.error.link", status=404)
    return {"name": found["name"], "kind": found["kind"]}


def recommended_by(organisation_id: int) -> list[dict[str, Any]]:
    """Those that came, the latest first."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT o.name, o.kind, o.status, r.created_at
                FROM recommendations r JOIN {_ORGANISATIONS} o ON o.user_id = r.user_id
                WHERE r.recommender_id = ? ORDER BY r.created_at DESC, r.user_id DESC
                """
            ),
            (int(organisation_id),),
        ).fetchall()
    # A refusal is between the administrator and that organisation.
    return [
        {
            "name": row["name"],
            "kind": row["kind"],
            "approved": row["status"] == STATUS_APPROVED,
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def recommendation_home(organisation_id: int) -> dict[str, Any]:
    """The link, made the first time it is asked for. None before the approval."""
    with connect() as conn:
        me = conn.execute(
            adapt_sql(f"SELECT o.name, o.kind, o.status FROM {_ORGANISATIONS} o WHERE o.user_id = ?"),
            (int(organisation_id),),
        ).fetchone()
        if not me:
            raise CompanyError("company.error.not_found", status=404)
        code = ""
        if me["status"] == STATUS_APPROVED:
            conn.execute(
                adapt_sql("INSERT INTO recommendation_links (user_id, code) VALUES (?, ?) ON CONFLICT (user_id) DO NOTHING"),
                (int(organisation_id), secrets.token_urlsafe(9)),
            )
            code = conn.execute(
                adapt_sql("SELECT code FROM recommendation_links WHERE user_id = ?"), (int(organisation_id),)
            ).fetchone()["code"]
    return {"name": me["name"], "kind": me["kind"], "code": code, "recommended": recommended_by(organisation_id)}


def remember(email: str, code: str) -> None:
    """After a sign-up. A link that stopped working never prevents it. Never raises."""
    if not code:
        return
    try:
        with connect() as conn:
            recommender = _recommender(conn, code)
            if recommender:
                conn.execute(
                    adapt_sql(
                        """
                        INSERT INTO recommendations (user_id, recommender_id, created_at)
                        SELECT id, ?, ? FROM users WHERE email = ? ON CONFLICT (user_id) DO NOTHING
                        """
                    ),
                    (int(recommender["user_id"]), now_iso(), email.strip().lower()),
                )
    except Exception:  # noqa: BLE001
        logger.exception("Recommendation not kept")


def recommenders() -> dict[int, str]:
    """Administration: who sent each organisation."""
    with connect() as conn:
        rows = conn.execute(
            f"SELECT r.user_id, o.name FROM recommendations r JOIN {_ORGANISATIONS} o ON o.user_id = r.recommender_id"
        ).fetchall()
    return {int(row["user_id"]): str(row["name"]) for row in rows}


def recommendation_data(user_id: int) -> dict[str, Any]:
    """For the copy of their data that an account asks for."""
    return {"recommended_by": recommenders().get(int(user_id), ""), "recommended": recommended_by(user_id)}


def thank(organisation_id: int, name: str) -> None:
    """Once, when the one that came is approved. Never raises: run in background."""
    try:
        with connect() as conn:
            row = conn.execute(
                adapt_sql(
                    f"""
                    SELECT r.recommender_id FROM recommendations r JOIN {_ORGANISATIONS} o ON o.user_id = r.recommender_id
                    WHERE r.user_id = ? AND r.thanked_at = '' AND o.status = ?
                    """
                ),
                (int(organisation_id), STATUS_APPROVED),
            ).fetchone()
            if not row:
                return
            conn.execute(
                adapt_sql("UPDATE recommendations SET thanked_at = ? WHERE user_id = ?"), (now_iso(), int(organisation_id))
            )
    except Exception:  # noqa: BLE001
        logger.exception("Recommendation of %s not announced", organisation_id)
        return
    notify(int(row["recommender_id"]), "recommended", "/recommander", company=name)
