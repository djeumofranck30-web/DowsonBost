"""Accounts that nobody opens any more: an e-mail first, then deletion after ``INACTIVE_ACCOUNT_MONTHS``."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from auth import delete_user_account, get_user_by_id
from config import get_admin_emails
from constants import INACTIVE_ACCOUNT_MONTHS, INACTIVE_WARNING_DAYS
from database import adapt_sql, connect
from observability import get_logger
from services.companies import send_mail
from services.data_retention import _months_before

logger = get_logger(__name__)

# The e-mail service only accepts so many messages a day: the others wait for the next run.
_PER_RUN = 50

# A company also lives through its colleagues and through its recruitment software.
_LAST_SEEN = """
    SELECT u.id, u.email, u.full_name, u.preferred_language, u.inactive_warned_at,
        u.created_at, u.last_login_at,
        (SELECT MAX(CASE WHEN p.last_login_at > p.created_at THEN p.last_login_at ELSE p.created_at END)
            FROM company_members m JOIN users p ON p.id = m.user_id WHERE m.company_id = u.id) AS colleague_seen,
        (SELECT MAX(k.last_used_at) FROM company_api_keys k WHERE k.company_id = u.id) AS software_seen
    FROM users u
    WHERE u.created_at < ? AND u.last_login_at < ? AND u.is_admin = 0 AND u.blocked_at = ''
"""


def _day(moment: str) -> str:
    """Older rows are written with a space, or without the time zone."""
    return moment[:10]


def _unused_since(before: datetime) -> list[dict[str, Any]]:
    """Accounts without any sign of life since this day. A blocked one stays, or its owner could come back."""
    limit = _day(before.isoformat())
    with connect() as conn:
        rows = [dict(row) for row in conn.execute(adapt_sql(_LAST_SEEN + " ORDER BY u.id"), (limit, limit)).fetchall()]
    admins = {email.lower() for email in get_admin_emails()}
    found = []
    for row in rows:
        signs = ("created_at", "last_login_at", "colleague_seen", "software_seen")
        row["seen"] = max(_day(str(row[name] or "")) for name in signs)
        if row["seen"] < limit and str(row["email"]).lower() not in admins:
            found.append(row)
    return found


def run_due_inactive_accounts(now: datetime | None = None) -> dict[str, int]:
    """Nobody is deleted without an e-mail that really left ``INACTIVE_WARNING_DAYS`` earlier."""
    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    counts = {"warned": 0, "deleted": 0, "failed": 0}
    delay = timedelta(days=INACTIVE_WARNING_DAYS)
    limit = _day(_months_before(now, INACTIVE_ACCOUNT_MONTHS).isoformat())
    for user in _unused_since(_months_before(now, INACTIVE_ACCOUNT_MONTHS) + delay):
        warned = _day(user["inactive_warned_at"])
        # A warning older than the last visit is worth nothing.
        if warned <= user["seen"]:
            if counts["warned"] + counts["failed"] < _PER_RUN:
                counts["warned" if _warn(user, now) else "failed"] += 1
        elif user["seen"] < limit and warned <= _day((now - delay).isoformat()):
            if not get_user_by_id(int(user["id"])):
                continue  # a recruiter just deleted with the company
            deleted, _ = delete_user_account(int(user["id"]))
            counts["deleted" if deleted else "failed"] += 1
            if not deleted:
                logger.error("Unused account %s not deleted", user["id"])
    return counts


def _warn(user: dict[str, Any], now: datetime) -> bool:
    end = now + timedelta(days=INACTIVE_WARNING_DAYS)
    language = str(user["preferred_language"] or "fr")
    date = end.strftime({"en": "%-d %B %Y", "de": "%d.%m.%Y"}.get(language, "%d/%m/%Y"))
    if not send_mail(user["email"], user["full_name"], language, "inactive_account", "/connexion", {"date": date}):
        return False
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE users SET inactive_warned_at = ? WHERE id = ?"), (now.isoformat(), user["id"]))
    return True
