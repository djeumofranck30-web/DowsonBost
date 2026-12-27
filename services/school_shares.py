"""Offers a school shared with its students: the school finds them again, a company reads how many schools did."""

from __future__ import annotations

from typing import Any

from database import adapt_sql, connect
from services.companies import CompanyError, now_iso
from services.company_offers import open_offers

MAX_SHARES = 2000


def _ref(offer: dict[str, Any]) -> str:
    """An offer of a career site is known by its address, one of DowsonBost by its number."""
    return offer.get("url") or f"#{offer['id']}"


def share(school_id: int, *, offer_id: int | None = None, url: str = "") -> str:
    """Returns when it was shared. Again: the last time counts."""
    if offer_id is not None:
        if not open_offers(offer_id):
            raise CompanyError("api.offer_not_found", status=404)
        ref = _ref({"id": int(offer_id)})
    elif url.startswith(("https://", "http://")):
        ref = url
    else:
        raise CompanyError("api.offer_not_found", status=404)
    now = now_iso()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO school_shares (user_id, offer_ref, offer_id, shared_at) VALUES (?, ?, ?, ?)
                ON CONFLICT (user_id, offer_ref) DO UPDATE SET shared_at = excluded.shared_at
                """
            ),
            (int(school_id), ref, offer_id, now),
        )
        # The oldest go: a school does not come back to them.
        conn.execute(
            adapt_sql(
                """
                DELETE FROM school_shares WHERE user_id = ? AND offer_ref NOT IN (
                    SELECT offer_ref FROM school_shares WHERE user_id = ? ORDER BY shared_at DESC, offer_ref LIMIT ?
                )
                """
            ),
            (int(school_id), int(school_id), MAX_SHARES),
        )
    return now


def mark_shared(school_id: int, offers: list[dict[str, Any]]) -> None:
    """Adds ``shared_at`` to each offer, empty when never shared."""
    refs = [_ref(offer) for offer in offers]
    if not refs:
        return
    marks = ", ".join("?" for _ in refs)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(f"SELECT offer_ref, shared_at FROM school_shares WHERE user_id = ? AND offer_ref IN ({marks})"),
            (int(school_id), *refs),
        ).fetchall()
    known = {row["offer_ref"]: row["shared_at"] for row in rows}
    for offer, ref in zip(offers, refs, strict=True):
        offer["shared_at"] = known.get(ref, "")


def shares_of(school_id: int) -> list[dict[str, Any]]:
    """For the export of the data of a school."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT offer_ref AS offer, shared_at FROM school_shares WHERE user_id = ? ORDER BY shared_at DESC"),
            (int(school_id),),
        ).fetchall()
    return [dict(row) for row in rows]
