"""Figures about companies and schools, for the administrator: what they do here, and who to write to again."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from auth import init_db
from database import adapt_sql, connect
from i18n import t
from services.admin import _day_counts, _fill_series
from services.companies import STATUS_APPROVED

PERIOD_DAYS = 30
# A new account has some time to start before it is listed.
_SETTLING_DAYS = 7
MAX_QUIET = 10


def _day(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).date().isoformat()


def _days_since(value: str) -> int:
    return max(0, (datetime.now(timezone.utc).date() - date.fromisoformat(value[:10])).days)


def _totals() -> dict[str, int]:
    since, today = _day(PERIOD_DAYS), date.today().isoformat()
    figures = {
        "companies": (f"SELECT COUNT(*) AS n FROM companies WHERE status = '{STATUS_APPROVED}'", ()),
        "schools": (f"SELECT COUNT(*) AS n FROM schools WHERE status = '{STATUS_APPROVED}'", ()),
        "offers": (
            f"""
            SELECT COUNT(*) AS n FROM company_offers o JOIN companies c ON c.user_id = o.user_id
            WHERE c.status = '{STATUS_APPROVED}' AND o.status = 'published' AND (o.closes_on = '' OR o.closes_on >= ?)
            """,
            (today,),
        ),
        "applications": ("SELECT COUNT(*) AS n FROM company_applications WHERE created_at >= ?", (since,)),
        "unanswered": (
            "SELECT COUNT(*) AS n FROM company_applications WHERE created_at >= ? AND status = 'received'", (since,)
        ),
        "hired": ("SELECT COUNT(*) AS n FROM company_applications WHERE status = 'hired'", ()),
        "students": ("SELECT COUNT(*) AS n FROM school_students", ()),
        "students_found": ("SELECT COUNT(*) AS n FROM school_students WHERE found_at <> ''", ()),
    }
    with connect() as conn:
        return {
            name: int(conn.execute(adapt_sql(sql), values).fetchone()["n"]) for name, (sql, values) in figures.items()
        }


def _accounts() -> list[dict[str, Any]]:
    """Approved companies and schools: ``last_seen`` is the latest sign-in of the owner or of a colleague,
    ``in_use`` counts the offers online of a company, or the students of a school."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT 'companies' AS kind, c.user_id, c.name, u.email, u.full_name, u.preferred_language,
                    (SELECT MAX(w.created_at) FROM support_messages w
                     WHERE w.user_id = u.id AND w.sender_role = 'admin') AS written_at, u.created_at, u.last_login_at,
                    (SELECT MAX(p.last_login_at) FROM company_members m JOIN users p ON p.id = m.user_id
                     WHERE m.company_id = c.user_id) AS colleague_seen,
                    (SELECT COUNT(*) FROM company_offers o WHERE o.user_id = c.user_id AND o.status = 'published'
                     AND (o.closes_on = '' OR o.closes_on >= ?)) AS in_use
                FROM companies c JOIN users u ON u.id = c.user_id WHERE c.status = '{STATUS_APPROVED}'
                UNION ALL
                SELECT 'schools', s.user_id, s.name, u.email, u.full_name, u.preferred_language,
                    (SELECT MAX(w.created_at) FROM support_messages w
                     WHERE w.user_id = u.id AND w.sender_role = 'admin'), u.created_at, u.last_login_at, NULL,
                    (SELECT COUNT(*) FROM school_students m WHERE m.school_id = s.user_id)
                FROM schools s JOIN users u ON u.id = s.user_id WHERE s.status = '{STATUS_APPROVED}'
                """
            ),
            (date.today().isoformat(),),
        ).fetchall()
    return [
        {
            "kind": row["kind"], "id": int(row["user_id"]), "name": row["name"], "email": row["email"],
            "contact": row["full_name"], "locale": row["preferred_language"] or "fr", "written_at": row["written_at"] or "",
            "created_at": row["created_at"], "in_use": int(row["in_use"]),
            "last_seen": max(row["last_login_at"] or "", row["colleague_seen"] or "") or row["created_at"],
        }
        for row in rows
    ]


def _message(account: dict[str, Any]) -> str:
    """What the administrator can send, in the language of the account. They change it before sending."""
    reason = "away" if account["in_use"] else "start"
    return t(
        f"admin.reminder.{account['kind']}_{reason}", locale=account["locale"],
        contact=account["contact"], name=account["name"],
    )


def _quiet(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Those who stopped coming, or who do nothing here yet.

    Those never written to first, then the longest absence.
    """
    found = [
        {**{key: account[key] for key in ("kind", "id", "name", "in_use", "written_at")},
         "days_away": _days_since(account["last_seen"]), "message": _message(account)}
        for account in accounts
        if account["created_at"][:10] <= _day(_SETTLING_DAYS)
        and (account["last_seen"][:10] < _day(PERIOD_DAYS) or not account["in_use"])
    ]
    return sorted(found, key=lambda account: (account["written_at"][:10], -account["days_away"], account["name"].lower()))


def count_quiet() -> int:
    return len(_quiet(_accounts()))


def _series(table: str, column: str = "created_at", where: str = "1 = 1") -> list[dict[str, Any]]:
    return _fill_series(
        _day_counts(f"SELECT substr({column}, 1, 10) AS day, COUNT(*) AS n FROM {table} WHERE {where} GROUP BY 1")
    )


def organisation_statistics() -> dict[str, Any]:
    init_db()
    accounts = _accounts()
    quiet = _quiet(accounts)
    came = [account["kind"] for account in accounts if account["last_seen"][:10] >= _day(PERIOD_DAYS)]
    return {
        "totals": {**_totals(), "companies_seen": came.count("companies"), "schools_seen": came.count("schools")},
        "quiet": quiet[:MAX_QUIET],
        "quiet_total": len(quiet),
        "series": {
            "signups": _series("users", where="account_type IN ('company', 'school')"),
            "offers": _series("company_offers", "published_at", "published_at <> ''"),
            "applications": _series("company_applications"),
        },
    }
