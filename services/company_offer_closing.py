"""Offers of companies without a closing date: closed after 60 days online.

The company is always told first. The offer closes a week after that e-mail, never
without it, so offers that were already old get their week too. « Garder en ligne »
gives 60 more days.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from constants import COMPANY_OFFER_MAX_DAYS, COMPANY_OFFER_NOTICE_DAYS
from database import adapt_sql, connect
from email_service import email_configured
from observability import get_logger
from persistence import init_persistence_tables
from services.companies import STATUS_APPROVED, CompanyError, now_iso
from services.company_offers import get_offer
from services.company_team import notify_team

logger = get_logger(__name__)

_CONCERNED = f"""
    status = 'published' AND closes_on = ''
    AND user_id IN (SELECT user_id FROM companies WHERE status = '{STATUS_APPROVED}')
"""


def _ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()


def renew_offer(company_id: int, offer_id: int) -> dict[str, Any]:
    """Online for 60 more days, without changing its publication date."""
    if get_offer(company_id, offer_id)["status"] != "published":
        raise CompanyError("company.error.status")
    with connect() as conn:
        conn.execute(
            adapt_sql(
                "UPDATE company_offers SET renewed_at = ?, closing_notice_at = '' WHERE id = ? AND user_id = ?"
            ),
            (now_iso(), int(offer_id), int(company_id)),
        )
    return get_offer(company_id, offer_id)


def _close_expired() -> int:
    with connect() as conn:
        return int(
            conn.execute(
                adapt_sql(
                    f"""
                    UPDATE company_offers SET status = 'closed', updated_at = ?
                    WHERE {_CONCERNED} AND closing_notice_at <> '' AND closing_notice_at <= ?
                    """
                ),
                (now_iso(), _ago(COMPANY_OFFER_NOTICE_DAYS)),
            ).rowcount
        )


def _offers_to_announce() -> list[dict[str, Any]]:
    since = _ago(COMPANY_OFFER_MAX_DAYS - COMPANY_OFFER_NOTICE_DAYS)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT id, user_id, title FROM company_offers
                WHERE {_CONCERNED} AND closing_notice_at = '' AND published_at <= ? AND renewed_at <= ?
                ORDER BY id
                """
            ),
            (since, since),
        ).fetchall()
    return [dict(row) for row in rows]


def run_due_company_offer_closings() -> dict[str, int]:
    """Close the offers whose week has passed, then write about the next ones."""
    init_persistence_tables()
    counts = {"closed": _close_expired(), "told": 0}
    if not email_configured():
        logger.warning("Closing of old company offers skipped: no e-mail service configured")
        return counts
    for offer in _offers_to_announce():
        told = notify_team(
            offer["user_id"], "offer_closing", f"/offres/{offer['id']}",
            offers={int(offer["id"])}, title=offer["title"], days=COMPANY_OFFER_NOTICE_DAYS,
        )
        if not told:
            continue  # tried again at the next run
        with connect() as conn:
            conn.execute(
                adapt_sql("UPDATE company_offers SET closing_notice_at = ? WHERE id = ?"), (now_iso(), offer["id"])
            )
        counts["told"] += 1
    return counts


def closes_automatically_on(row: Any) -> str:
    """Day an offer without a closing date goes offline, or empty."""
    if row["status"] != "published" or row["closes_on"]:
        return ""
    start = max(row["published_at"], row["renewed_at"])[:10]
    closing = date.fromisoformat(start) + timedelta(days=COMPANY_OFFER_MAX_DAYS)
    if row["closing_notice_at"]:
        told = date.fromisoformat(row["closing_notice_at"][:10])
        closing = told + timedelta(days=COMPANY_OFFER_NOTICE_DAYS)
    # An older offer still gets its week.
    elif closing < date.today() + timedelta(days=COMPANY_OFFER_NOTICE_DAYS):
        closing = date.today() + timedelta(days=COMPANY_OFFER_NOTICE_DAYS)
    return closing.isoformat()
