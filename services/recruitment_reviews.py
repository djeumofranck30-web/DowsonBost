"""What candidates say about the way a company recruits: the offer, the answers, the welcome. Never about its people.

Only those who applied on DowsonBost, once each, after an answer, an interview or three weeks of silence. Nothing is
shown under ``MIN_SHOWN`` reviews, to the company neither, so that nobody can tell who wrote. The company can answer,
and anybody can report a review (``services.reports``). French consumer code, article D111-17: the page says where the
reviews come from, in which order they are, and when each one was written.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect, database_backend
from services.companies import STATUS_APPROVED, CompanyError, now_iso

NOTES = ("clarity", "speed", "respect")
MIN_SHOWN = 3
SILENCE_DAYS = 21
MAX_COMMENT = 1000
MAX_SHOWN = 50


def ensure_review_table(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS recruitment_reviews (
            id {pk},
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            {", ".join(f"{name} INTEGER NOT NULL" for name in NOTES)},
            comment TEXT NOT NULL DEFAULT '',
            reply TEXT NOT NULL DEFAULT '',
            removed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (user_id, company_id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS recruitment_reviews_company_idx ON recruitment_reviews (company_id, id)")


# --- The candidate --------------------------------------------------------


def _reviewable(conn: Any, user_id: int) -> set[int]:
    """Companies whose recruitment this candidate has seen enough of."""
    silent_since = (datetime.now(timezone.utc) - timedelta(days=SILENCE_DAYS)).replace(microsecond=0).isoformat()
    rows = conn.execute(
        adapt_sql(
            """
            SELECT DISTINCT a.company_id FROM company_applications a
            LEFT JOIN company_interviews i ON i.application_id = a.id
            WHERE a.user_id = ? AND (a.status IN ('hired', 'rejected') OR a.created_at < ?
                OR (i.status = 'accepted' AND i.starts_at < ?))
            """
        ),
        (int(user_id), silent_since, now_iso()),
    ).fetchall()
    return {int(row["company_id"]) for row in rows}


def _own(row: Any) -> dict[str, Any]:
    return {**{key: row[key] for key in (*NOTES, "comment", "reply", "created_at")}, "removed": bool(row["removed"])}


def attach_reviews(user_id: int, applications: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds ``review`` (or None) and ``can_review``, on the latest application to each company only."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT * FROM recruitment_reviews WHERE user_id = ?"), (int(user_id),)
        ).fetchall()
        open_to = _reviewable(conn, user_id) if applications else set()
    written = {int(row["company_id"]): _own(row) for row in rows}
    done: set[int] = set()
    answer = []
    for application in applications:
        company_id = int(application["company_id"])
        first = company_id not in done
        done.add(company_id)
        review = written.get(company_id) if first else None
        answer.append({**application, "review": review, "can_review": first and (review is not None or company_id in open_to)})
    return answer


def write(user_id: int, company_id: int, notes: dict[str, int], comment: str) -> None:
    """Add or change one's review. A review taken down by the administrator cannot be put back."""
    if any(not 1 <= int(notes[name]) <= 5 for name in NOTES):
        raise CompanyError("review.error.notes")
    comment = comment.replace("\x00", "").strip()[:MAX_COMMENT]
    now = now_iso()
    with connect() as conn:
        known = conn.execute(
            adapt_sql("SELECT removed FROM recruitment_reviews WHERE user_id = ? AND company_id = ?"),
            (int(user_id), int(company_id)),
        ).fetchone()
        if known and known["removed"]:
            raise CompanyError("review.error.removed", status=403)
        if not known and int(company_id) not in _reviewable(conn, user_id):
            raise CompanyError("review.error.early", status=403)
        conn.execute(
            adapt_sql(
                f"""
                INSERT INTO recruitment_reviews (user_id, company_id, {", ".join(NOTES)}, comment, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (user_id, company_id) DO UPDATE SET {", ".join(f"{name} = excluded.{name}" for name in NOTES)},
                    comment = excluded.comment, updated_at = excluded.updated_at,
                    reply = CASE WHEN recruitment_reviews.comment = excluded.comment THEN recruitment_reviews.reply ELSE '' END
                """
            ),
            (int(user_id), int(company_id), *(int(notes[name]) for name in NOTES), comment, now, now),
        )


def delete(user_id: int, company_id: int) -> None:
    """The row of a review taken down stays: it would otherwise be written again."""
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM recruitment_reviews WHERE user_id = ? AND company_id = ? AND removed = 0"),
            (int(user_id), int(company_id)),
        )


def reviews_of(user_id: int) -> list[dict[str, Any]]:
    """For the copy of their data."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                "SELECT r.*, c.name FROM recruitment_reviews r JOIN companies c ON c.user_id = r.company_id"
                " WHERE r.user_id = ? ORDER BY r.id"
            ),
            (int(user_id),),
        ).fetchall()
    return [{"company_id": int(row["company_id"]), "company": row["name"], **_own(row)} for row in rows]


# --- The company, and everybody -------------------------------------------


def reviews_about(company_id: int) -> dict[str, Any]:
    """The same for the company and for the visitors. Under ``MIN_SHOWN``: not even how many there are."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT * FROM recruitment_reviews WHERE company_id = ? AND removed = 0 ORDER BY created_at DESC, id DESC"),
            (int(company_id),),
        ).fetchall()
    if len(rows) < MIN_SHOWN:
        return {"count": 0, "least": MIN_SHOWN, "average": None, "notes": {}, "reviews": []}
    notes = {name: round(sum(int(row[name]) for row in rows) / len(rows), 1) for name in NOTES}
    return {
        "count": len(rows),
        "least": MIN_SHOWN,
        "average": round(sum(int(row[name]) for row in rows for name in NOTES) / (len(rows) * len(NOTES)), 1),
        "notes": notes,
        "reviews": [
            {
                "id": int(row["id"]),
                "average": round(sum(int(row[name]) for name in NOTES) / len(NOTES), 1),
                "comment": row["comment"],
                "reply": row["reply"],
                # The day would help to guess who wrote.
                "month": row["created_at"][:7],
            }
            for row in rows if row["comment"]
        ][:MAX_SHOWN],
    }


def reply(company_id: int, review_id: int, text: str) -> None:
    """Public. Empty: taken back."""
    if review_id not in {review["id"] for review in reviews_about(company_id)["reviews"]}:
        raise CompanyError("review.error.missing", status=404)
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE recruitment_reviews SET reply = ? WHERE id = ? AND company_id = ?"),
            (text.replace("\x00", "").strip()[:MAX_COMMENT], int(review_id), int(company_id)),
        )


# --- Reports --------------------------------------------------------------


def shown(review_id: int) -> dict[str, Any] | None:
    """A review anybody can read, with its author: for the administrator alone."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT r.user_id, r.company_id, r.comment, c.name, u.full_name FROM recruitment_reviews r
                JOIN companies c ON c.user_id = r.company_id AND c.status = '{STATUS_APPROVED}'
                JOIN users u ON u.id = r.user_id WHERE r.id = ? AND r.removed = 0
                """
            ),
            (int(review_id),),
        ).fetchone()
    if not row or int(review_id) not in {review["id"] for review in reviews_about(int(row["company_id"]))["reviews"]}:
        return None
    return dict(row)


def set_removed(review_id: int, removed: bool) -> bool:
    with connect() as conn:
        return bool(
            conn.execute(
                adapt_sql("UPDATE recruitment_reviews SET removed = ? WHERE id = ? AND removed = ?"),
                (int(removed), int(review_id), int(not removed)),
            ).rowcount
        )
