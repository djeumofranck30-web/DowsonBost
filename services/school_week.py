"""What changed for a school in seven days: on its home page, and by e-mail on Monday morning when there is news.

Numbers only about the students: no name leaves by e-mail.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from config import get_app_base_url
from database import adapt_sql, connect
from email_layout import Item, Link, render_email
from email_service import email_configured, send_alert_email
from france_geo import find_region_for_department_code
from i18n import t
from observability import get_logger
from persistence import init_persistence_tables
from services import student_offers
from services.companies import STATUS_APPROVED
from services.company_week import _ASLEEP_DAYS, _iso, _set, _wants_email, set_company_summary
from services.my_week import SUMMARY_HOUR, ZONE, week_start
from services.schools import _known_school

logger = get_logger(__name__)

WEEK_DAYS = 7
# In the e-mail; the page of the offers has them all.
_OFFERS_SHOWN = 3

# The same box as for a recruiter: an account is one or the other.
set_school_summary = set_company_summary


def region_of(postal_code: str) -> str:
    """« 69002 » -> « Auvergne-Rhône-Alpes ». Empty when unknown."""
    code = postal_code.replace(" ", "")
    if code.startswith("20"):  # Corsica: 2A and 2B
        return find_region_for_department_code("2A")
    return find_region_for_department_code(code[: 3 if code.startswith("97") else 2])


def _news(school_id: int, region: str, now: datetime) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """The numbers, and the first offers of the region."""
    since = _iso(now - timedelta(days=WEEK_DAYS))
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT COALESCE(SUM(CASE WHEN joined_at >= ? THEN 1 ELSE 0 END), 0) AS joined,
                    COALESCE(SUM(CASE WHEN found_at >= ? THEN 1 ELSE 0 END), 0) AS found
                FROM school_students WHERE school_id = ?
                """
            ),
            (since, since, int(school_id)),
        ).fetchone()
    filters = student_offers.Filters(title="", place=region, domain="", days=WEEK_DAYS, page=1, contract=[])
    page = student_offers.browse(filters)
    return {"joined": int(row["joined"]), "found": int(row["found"]), "offers": page["total"]}, page["offers"]


def read_school_week(school_id: int) -> dict[str, Any]:
    """The card of the home page."""
    school = _known_school(school_id)
    region = region_of(school["postal_code"])
    numbers = {"joined": 0, "found": 0, "offers": 0}
    if school["status"] == STATUS_APPROVED:
        numbers = _news(school_id, region, datetime.now(timezone.utc))[0]
    return {"region": region, **numbers, "summary": _wants_email(school_id), "email": email_configured()}


# --- The e-mail of Monday -------------------------------------------------


def _schools_due(now: datetime) -> list[dict[str, Any]]:
    """Those who came lately, not written to since this Monday."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT u.id, u.email, u.full_name, u.preferred_language, c.name AS school, c.postal_code
                FROM schools c JOIN users u ON u.id = c.user_id
                LEFT JOIN user_notification_settings s ON s.user_id = u.id
                WHERE u.blocked_at = '' AND u.email_verified = 1
                    AND c.status = '{STATUS_APPROVED}' AND u.last_login_at >= ?
                    AND COALESCE(s.company_week_off, 0) = 0 AND COALESCE(s.last_week_summary_at, '') < ?
                ORDER BY u.id
                """
            ),
            (_iso(now - timedelta(days=_ASLEEP_DAYS)), _iso(week_start(now))),
        ).fetchall()
    return [dict(row) for row in rows]


def _item(offer: dict[str, Any], base: str, locale: str) -> Item:
    ours = "url" not in offer
    contract = str(offer["contract_type"] or "")
    parts = (
        offer["company"]["name"] if ours else offer["company"],
        offer["city"] if ours else offer["location"],
        t(f"contract.{contract}", locale=locale) if contract else "",
    )
    return Item(
        offer["title"],
        " · ".join(part for part in parts if part),
        "",
        Link(t("company.week.open", locale=locale), f"{base}/emplois/{offer['id']}" if ours else offer["url"]),
    )


def _write(school: dict[str, Any], region: str, numbers: dict[str, int], offers: list[dict[str, Any]]) -> None:
    locale, base = str(school["preferred_language"] or "fr"), get_app_base_url()
    lines = [t(f"school.week.{kind}", locale=locale, count=numbers[kind]) for kind in ("offers", "joined", "found") if numbers[kind]]
    search = urlencode({"days": WEEK_DAYS, **({"place": region} if region else {})})
    html_body, text_body = render_email(
        locale=locale,
        heading=t("school.week.heading", locale=locale),
        name=str(school["full_name"] or ""),
        intro=[t("school.week.intro", locale=locale, school=school["school"]), "\n".join(lines)],
        items=[_item(offer, base, locale) for offer in offers[:_OFFERS_SHOWN]],
        button=Link(t("school.week.button", locale=locale), f"{base}/offres?{search}")
        if numbers["offers"]
        else Link(t("company.mail.open", locale=locale), base),
        # The box to untick is on the home page of the school.
        stop=Link(t("email.company_offers_stop", locale=locale), base),
    )
    sent, detail = send_alert_email(
        str(school["email"]), t("school.week.subject", locale=locale), html_body, text_body=text_body, locale=locale
    )
    if not sent:
        raise RuntimeError(f"E-mail non envoyé : {detail}")


def run_due_school_weeks(now: datetime | None = None) -> dict[str, int]:
    """On Monday only, once for each school. One failure never stops the others."""
    init_persistence_tables()
    now = now or datetime.now(timezone.utc)
    counts = {"sent": 0, "nothing": 0, "failed": 0}
    local = now.astimezone(ZONE)
    if local.weekday() != 0 or local.hour < SUMMARY_HOUR or not email_configured():
        return counts
    for school in _schools_due(now):
        try:
            region = region_of(school["postal_code"])
            numbers, offers = _news(int(school["id"]), region, now)
            news = any(numbers.values())
            if news:
                _write(school, region, numbers, offers)
            _set(int(school["id"]), "last_week_summary_at", _iso(now))
            counts["sent" if news else "nothing"] += 1
        except Exception:  # noqa: BLE001
            logger.exception("Week of school %s failed", school["id"])
            counts["failed"] += 1
    return counts
