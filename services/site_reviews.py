"""What people say about DowsonBost itself: a note out of five and, if they wish, a comment.

Only accounts that have used the site write one, once each. The administrators alone read them until one of them puts
the reviews online; the same switch takes them back. A comment is read before it shows. It is turned down only for
breaking the publication rules, never for its note: this goes through ``services.reports``, which tells the author why.

French consumer code, articles L111-7-2 and D111-17 to D111-19: next to the reviews, the page gives the date of each one
and of the use it speaks about, says that they are checked and in which order they are. It then explains how
(frontend/src/pages/ReviewsPage.tsx).

Nobody is named, and the comment of a minor stays private: only the note counts.
"""

from __future__ import annotations

import json
from typing import Any

from constants import COMPANY_RETENTION_MONTHS
from database import adapt_sql, connect, database_backend
from services import minors
from services.companies import CompanyError, now_iso

WAITING, ACCEPTED, REFUSED = "waiting", "accepted", "refused"
MAX_COMMENT = 1000
PER_PAGE = 20
ADMIN_ROWS = 300
# What the page promises: a comment is read within this time.
READ_WITHIN_DAYS = 7
_KEY = "site_reviews"
# A blocked account does not speak for the site.
_COUNTED = f"r.status = '{ACCEPTED}' AND u.blocked_at = ''"


def ensure_site_review_table(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS site_reviews (
            id {pk},
            user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
            note INTEGER NOT NULL,
            comment TEXT NOT NULL DEFAULT '',
            private INTEGER NOT NULL DEFAULT 0,
            locale TEXT NOT NULL DEFAULT 'fr',
            status TEXT NOT NULL,
            used_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            accepted_at TEXT NOT NULL DEFAULT ''
        )
        """
    )


# --- The person -----------------------------------------------------------


# Last thing done with the site, by kind of account.
_USES = {
    "candidate": (
        "SELECT MAX(created_at) AS day FROM analyses WHERE user_id = ?",
        "SELECT MAX(sent_at) AS day FROM application_sendings WHERE user_id = ?",
        "SELECT MAX(created_at) AS day FROM company_applications WHERE user_id = ?",
    ),
    "company": ("SELECT MAX(published_at) AS day FROM company_offers WHERE user_id = ?",),
    "school": (
        "SELECT MAX(joined_at) AS day FROM school_students WHERE school_id = ?",
        "SELECT MAX(shared_at) AS day FROM school_shares WHERE user_id = ?",
    ),
}


def _last_use(conn: Any, user: dict[str, Any]) -> str:
    """Empty for an account that has not used the site yet. Recruiters and advisers share the use of their team."""
    account = int(user.get("company_id") or user.get("school_id") or user["id"])
    if user["account_type"] == "candidate":
        account = int(user["id"])
    rows = [conn.execute(adapt_sql(sql), (account,)).fetchone() for sql in _USES[user["account_type"]]]
    return max(str(row["day"] or "") for row in rows)


def mine(user: dict[str, Any]) -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT * FROM site_reviews WHERE user_id = ?"), (int(user["id"]),)).fetchone()
        used = _last_use(conn, user)
    return {
        "review": {key: row[key] for key in ("note", "comment", "status", "created_at")} if row else None,
        "can_review": bool(row or used),
        "comment_private": not minors.is_adult(int(user["id"])),
    }


def write(user: dict[str, Any], note: int, comment: str) -> None:
    """Add or change one's review. A new comment is read before it shows; a note alone has nothing to read."""
    if not 1 <= int(note) <= 5:
        raise CompanyError("site_review.error.note")
    comment = comment.replace("\x00", "").strip()[:MAX_COMMENT]
    private = not minors.is_adult(int(user["id"]))
    now = now_iso()
    with connect() as conn:
        known = conn.execute(
            adapt_sql("SELECT * FROM site_reviews WHERE user_id = ?"), (int(user["id"]),)
        ).fetchone()
        used = _last_use(conn, user) or (known["used_at"] if known else "")
        if not used:
            raise CompanyError("site_review.error.early", status=403)
        status = WAITING if comment and not private else ACCEPTED
        accepted_at = "" if status == WAITING else now
        if known and known["comment"] == comment and bool(known["private"]) == private:
            status, accepted_at = known["status"], known["accepted_at"]
        conn.execute(
            adapt_sql(
                """
                INSERT INTO site_reviews
                    (user_id, note, comment, private, locale, status, used_at, created_at, updated_at, accepted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (user_id) DO UPDATE SET note = excluded.note, comment = excluded.comment,
                    private = excluded.private, locale = excluded.locale, status = excluded.status,
                    used_at = excluded.used_at, updated_at = excluded.updated_at, accepted_at = excluded.accepted_at
                """
            ),
            (
                int(user["id"]), int(note), comment, int(private), user.get("preferred_language") or "fr", status,
                used, now, now, accepted_at,
            ),
        )


def delete(user_id: int) -> None:
    with connect() as conn:
        conn.execute(adapt_sql("DELETE FROM site_reviews WHERE user_id = ?"), (int(user_id),))


def review_of(user_id: int) -> dict[str, Any] | None:
    """For the copy of their data."""
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT * FROM site_reviews WHERE user_id = ?"), (int(user_id),)).fetchone()
    return {key: value for key, value in dict(row).items() if key not in ("id", "user_id")} if row else None


# --- Everybody ------------------------------------------------------------


def _online_since(conn: Any) -> str:
    row = conn.execute(adapt_sql("SELECT value FROM admin_settings WHERE name = ?"), (_KEY,)).fetchone()
    return str(json.loads(row["value"]).get("since", "")) if row else ""


def _figures(conn: Any) -> dict[str, Any]:
    rows = conn.execute(
        f"SELECT r.note, COUNT(*) AS people FROM site_reviews r JOIN users u ON u.id = r.user_id WHERE {_COUNTED} GROUP BY r.note"
    ).fetchall()
    people = {int(row["note"]): int(row["people"]) for row in rows}
    count = sum(people.values())
    return {
        "count": count,
        "average": round(sum(note * many for note, many in people.items()) / count, 1) if count else None,
        "by_note": [people.get(note, 0) for note in (5, 4, 3, 2, 1)],
    }


def online(page: int = 0) -> dict[str, Any]:
    """The latest first, whatever their note. The average counts every review, with or without a comment."""
    answer: dict[str, Any] = {
        "online": False, "count": 0, "average": None, "reviews": [], "more": False,
        "months": COMPANY_RETENTION_MONTHS, "days": READ_WITHIN_DAYS,
    }
    with connect() as conn:
        since = _online_since(conn)
        if not since:
            return answer
        figures = _figures(conn)
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT r.*, u.account_type FROM site_reviews r JOIN users u ON u.id = r.user_id
                WHERE {_COUNTED} AND r.private = 0 AND r.comment <> ''
                ORDER BY r.created_at DESC, r.id DESC LIMIT ? OFFSET ?
                """
            ),
            (PER_PAGE + 1, page * PER_PAGE),
        ).fetchall()
    return {
        **answer, "online": True, "count": figures["count"], "average": figures["average"],
        "more": len(rows) > PER_PAGE,
        "reviews": [
            {
                "id": int(row["id"]), "note": int(row["note"]), "comment": row["comment"], "locale": row["locale"],
                "kind": row["account_type"], "used": row["used_at"][:7],
                "published_at": max(row["accepted_at"], since),
                "changed_at": row["updated_at"] if row["updated_at"] != row["created_at"] else "",
            }
            for row in rows[:PER_PAGE]
        ],
    }


# --- The administrators ---------------------------------------------------


def for_admin() -> dict[str, Any]:
    """Those that wait first, then the latest."""
    with connect() as conn:
        since, figures = _online_since(conn), _figures(conn)
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT r.*, u.full_name, u.email, u.account_type FROM site_reviews r JOIN users u ON u.id = r.user_id
                ORDER BY CASE WHEN r.status = '{WAITING}' THEN 0 ELSE 1 END, r.updated_at DESC, r.id DESC LIMIT ?
                """
            ),
            (ADMIN_ROWS,),
        ).fetchall()
    return {
        **figures, "online_since": since, "days": READ_WITHIN_DAYS,
        "reviews": [
            {
                **{key: row[key] for key in ("note", "comment", "status", "created_at", "updated_at", "email")},
                "id": int(row["id"]), "user_id": int(row["user_id"]), "private": bool(row["private"]),
                "name": row["full_name"], "kind": row["account_type"],
            }
            for row in rows
        ],
    }


def accept(review_id: int) -> int:
    """Returns its author, for the journal."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"UPDATE site_reviews SET status = '{ACCEPTED}', accepted_at = ? WHERE id = ? AND status = '{WAITING}'"
                " RETURNING user_id"
            ),
            (now_iso(), int(review_id)),
        ).fetchone()
    if not row:
        raise CompanyError("Cet avis n'attend plus de réponse. Rechargez la page.", status=409)
    return int(row["user_id"])


def set_online(shown: bool) -> None:
    with connect() as conn:
        if shown and _online_since(conn):
            return  # the date of publication stays
        conn.execute(
            adapt_sql(
                "INSERT INTO admin_settings (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value"
            ),
            (_KEY, json.dumps({"since": now_iso() if shown else ""})),
        )


# --- Reports --------------------------------------------------------------


def reportable(review_id: int, *, by_account: bool) -> dict[str, Any] | None:
    """The review with its author. An account only reports what the site shows; the administrator turns any down."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                "SELECT r.*, u.full_name FROM site_reviews r JOIN users u ON u.id = r.user_id WHERE r.id = ? AND r.status <> ?"
            ),
            (int(review_id), REFUSED),
        ).fetchone()
        hidden = not row or row["private"] or row["status"] != ACCEPTED or not _online_since(conn)
    return None if not row or (by_account and hidden) else dict(row)


def refuse(review_id: int) -> bool:
    with connect() as conn:
        return bool(
            conn.execute(
                adapt_sql("UPDATE site_reviews SET status = ?, accepted_at = '' WHERE id = ? AND status <> ?"),
                (REFUSED, int(review_id), REFUSED),
            ).rowcount
        )


def put_back(review_id: int) -> bool:
    """After a complaint. A text changed in the meantime is read like any other."""
    with connect() as conn:
        return bool(
            conn.execute(
                adapt_sql("UPDATE site_reviews SET status = ?, accepted_at = ? WHERE id = ? AND status = ?"),
                (ACCEPTED, now_iso(), int(review_id), REFUSED),
            ).rowcount
        )
