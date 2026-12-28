"""A company proposes its offer to the schools; each school sends it to its students, or puts it aside.

Every school of the country of the offer, never a choice of places: where a student lives must not decide who hears of a job.
One click for all of them: the company reads how many schools there are, never which ones. A school receives
nothing by e-mail for it, only a line in its summary of Monday.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect
from services.companies import STATUS_APPROVED, CompanyError, now_iso
from services.company_offers import open_offers, public_view
from services.schools import region_of

# Offers a company may propose in seven days: the schools must keep the wish to read them.
MAX_A_WEEK = 5
MAX_SHOWN = 20


def ensure_proposal_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS offer_proposals (
            offer_id INTEGER NOT NULL REFERENCES company_offers(id) ON DELETE CASCADE,
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            proposed_at TEXT NOT NULL,
            put_aside INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (offer_id, school_id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS offer_proposals_school_idx ON offer_proposals (school_id, proposed_at)")


def _week_ago() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=7)).replace(microsecond=0).isoformat()


def _online(company_id: int, offer_id: int) -> dict[str, Any] | None:
    return next(iter(open_offers(offer_id, company_id)), None)


def reach(company_id: int, offer_id: int) -> dict[str, int]:
    """Schools not asked yet, and how many were. Nobody to ask for an offer that is not online."""
    if not (offer := _online(company_id, offer_id)):
        return {"schools": 0, "proposed": 0}
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT COUNT(*) AS n, COUNT(p.school_id) AS proposed FROM schools s JOIN users u ON u.id = s.user_id
                LEFT JOIN offer_proposals p ON p.school_id = s.user_id AND p.offer_id = ?
                WHERE s.status = ? AND s.country = ? AND u.blocked_at = ''
                """
            ),
            (int(offer_id), STATUS_APPROVED, offer["country"]),
        ).fetchone()
    return {"schools": int(row["n"]) - int(row["proposed"]), "proposed": int(row["proposed"])}


def propose(company_id: int, offer_id: int) -> dict[str, int]:
    if not (offer := _online(company_id, offer_id)):
        raise CompanyError("api.offer_not_found", status=404)
    with connect() as conn:
        others = conn.execute(
            adapt_sql(
                """
                SELECT COUNT(DISTINCT p.offer_id) AS n FROM offer_proposals p
                JOIN company_offers o ON o.id = p.offer_id
                WHERE o.user_id = ? AND p.proposed_at >= ? AND p.offer_id <> ?
                """
            ),
            (int(company_id), _week_ago(), int(offer_id)),
        ).fetchone()
        if int(others["n"]) >= MAX_A_WEEK:
            raise CompanyError("company.error.proposal_limit", count=MAX_A_WEEK)
        conn.execute(
            adapt_sql(
                """
                INSERT INTO offer_proposals (offer_id, school_id, proposed_at)
                SELECT CAST(? AS INTEGER), s.user_id, CAST(? AS TEXT) FROM schools s JOIN users u ON u.id = s.user_id
                WHERE s.status = ? AND s.country = ? AND u.blocked_at = ''
                ON CONFLICT (offer_id, school_id) DO NOTHING
                """
            ),
            (int(offer_id), now_iso(), STATUS_APPROVED, offer["country"]),
        )
    return reach(company_id, offer_id)


# Not put aside, nor already shared by the school, and still online.
_WAITING = f"""
    FROM offer_proposals p
    JOIN company_offers o ON o.id = p.offer_id AND o.status = 'published' AND (o.closes_on = '' OR o.closes_on >= ?)
    JOIN companies c ON c.user_id = o.user_id AND c.status = '{STATUS_APPROVED}'
    WHERE p.school_id = ? AND p.put_aside = 0 AND p.proposed_at >= ? AND NOT EXISTS (
        SELECT 1 FROM school_shares h WHERE h.user_id = p.school_id AND h.offer_id = p.offer_id
    )
"""


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def waiting_for(school_id: int) -> list[dict[str, Any]]:
    """The offers of its region first, then the newest."""
    with connect() as conn:
        school = conn.execute(
            adapt_sql("SELECT postal_code FROM schools WHERE user_id = ?"), (int(school_id),)
        ).fetchone()
        rows = conn.execute(
            adapt_sql(f"SELECT p.offer_id {_WAITING} ORDER BY p.proposed_at DESC, p.offer_id DESC"),
            (_today(), int(school_id), ""),
        ).fetchall()
    if not rows:
        return []
    region = region_of(school["postal_code"]) if school else ""
    online = {int(offer["id"]): offer for offer in open_offers()}  # kept in memory between two reads
    found = [online[int(row["offer_id"])] for row in rows if int(row["offer_id"]) in online]
    found.sort(key=lambda offer: offer["region"] != region)
    return [
        {**public_view(offer), "company": offer["company"], "shared_at": "", "sent_at": ""}
        for offer in found[:MAX_SHOWN]
    ]


def count_waiting(school_id: int, since: str = "") -> int:
    with connect() as conn:
        row = conn.execute(
            adapt_sql(f"SELECT COUNT(*) AS n {_WAITING}"), (_today(), int(school_id), since)
        ).fetchone()
    return int(row["n"])


def put_aside(school_id: int, offer_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE offer_proposals SET put_aside = 1 WHERE school_id = ? AND offer_id = ?"),
            (int(school_id), int(offer_id)),
        )
