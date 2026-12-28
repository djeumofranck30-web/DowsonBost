"""What a company has to do this week and what it got: on its home page, and by e-mail on Monday when there is something."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from config import get_app_base_url
from database import adapt_sql, connect
from email_layout import Item, Link, render_email
from email_service import email_configured, send_alert_email
from i18n import t
from observability import get_logger
from persistence import init_persistence_tables
from services.companies import STATUS_APPROVED
from services.company_chat import COMPANY, unread_count
from services.company_offers import count_to_invite, list_offers
from services.company_roles import OFFERS, entrusted
from services.interviews import agenda, count_to_decide
from services.my_week import SUMMARY_HOUR, ZONE, week_start

logger = get_logger(__name__)

# Reading every profile for every offer would be slow: the latest offers are enough.
_OFFERS_READ = 5
# Nobody came for that long: the e-mails stop.
_ASLEEP_DAYS = 90


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat()


# --- What there is to do --------------------------------------------------


def read_tasks(company_id: int, now: datetime | None = None) -> list[dict[str, Any]]:
    """``kind``, ``count`` and the offer, the most urgent first. Empty before the approval."""
    now = now or datetime.now(timezone.utc)
    with connect() as conn:
        company = conn.execute(
            adapt_sql("SELECT status FROM companies WHERE user_id = ?"), (int(company_id),)
        ).fetchone()
        if not company or company["status"] != STATUS_APPROVED:
            return []
        waiting = conn.execute(
            adapt_sql(
                """
                SELECT a.offer_id, o.title, COUNT(*) AS n, MIN(a.created_at) AS oldest
                FROM company_applications a JOIN company_offers o ON o.id = a.offer_id
                WHERE a.company_id = ? AND a.status = 'received'
                GROUP BY a.offer_id, o.title ORDER BY MIN(a.created_at)
                """
            ),
            (int(company_id),),
        ).fetchall()
        interviews = conn.execute(
            adapt_sql(
                """
                SELECT a.offer_id, o.title, COUNT(*) AS n
                FROM company_interviews i JOIN company_applications a ON a.id = i.application_id
                JOIN company_offers o ON o.id = a.offer_id
                WHERE i.company_id = ? AND i.status = 'accepted' AND i.starts_at > ? AND i.starts_at <= ?
                GROUP BY a.offer_id, o.title ORDER BY MIN(i.starts_at)
                """
            ),
            (int(company_id), _iso(now), _iso(now + timedelta(days=7))),
        ).fetchall()

    def task(kind: str, count: int, offer: Any = None, days: int = 0) -> dict[str, Any]:
        number = offer and int(offer["offer_id"] if "offer_id" in offer.keys() else offer["id"])
        return {"kind": kind, "count": int(count), "offer_id": number, "title": offer["title"] if offer else "", "days": days}

    tasks = [task("interviews", row["n"], row) for row in interviews]
    if decisions := count_to_decide(company_id, now):
        tasks.append(task("decide", decisions))
    tasks += [
        task("waiting", row["n"], row, max(0, (now - datetime.fromisoformat(row["oldest"])).days)) for row in waiting
    ]
    if messages := unread_count(COMPANY, company_id):
        tasks.append(task("messages", messages))
    offers = [offer for offer in list_offers(company_id) if offer["published_at"] and offer["status"] != "removed"]
    online = [offer for offer in offers if offer["status"] == "published" and not offer["expired"]]
    soon = (date.today() + timedelta(days=7)).isoformat()
    for offer in online:
        if offer["closing_soon"] or (offer["closes_on"] and offer["closes_on"] <= soon):
            tasks.append(task("closing", 1, offer))
    read = online[:_OFFERS_READ]
    for offer, found in zip(read, count_to_invite(company_id, read)):
        if found:
            tasks.append(task("invite", found, offer))
    if offers and not online:  # nothing online any more: the latest offer can start again
        tasks.append(task("restart", count_to_invite(company_id, offers[:1])[0], offers[0]))
    return tasks


def tasks_of(
    offers: set[int], tasks: list[dict[str, Any]], agenda_: list[dict[str, Any]], unread: int
) -> list[dict[str, Any]]:
    """For a recruiter limited to some offers."""
    kept = [task for task in tasks if task["offer_id"] in offers]
    common = {task["kind"]: task for task in tasks if task["offer_id"] is None}
    if "decide" in common and (over := sum(1 for one in agenda_ if one["over"])):
        kept.append({**common["decide"], "count": over})
    if unread:
        kept.append({"kind": "messages", "count": unread, "offer_id": None, "title": "", "days": 0})
    return kept


def read_results(
    company_id: int, now: datetime | None = None, *, offers: set[int] | None = None
) -> dict[str, int]:
    """What the last seven days brought, whoever did it: numbers only. ``offers``: applications to these alone."""
    since = _iso((now or datetime.now(timezone.utc)) - timedelta(days=7))
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT
                    (SELECT COUNT(*) FROM company_applications WHERE company_id = ? AND created_at >= ?) AS applications,
                    (SELECT COUNT(*) FROM company_applications
                     WHERE company_id = ? AND created_at >= ? AND from_school = 1) AS from_schools,
                    (SELECT COUNT(*) FROM company_follows WHERE company_id = ? AND created_at >= ?) AS followers,
                    (SELECT COUNT(DISTINCT h.user_id) FROM school_shares h
                     JOIN company_offers o ON o.id = h.offer_id JOIN schools s ON s.user_id = h.user_id
                     WHERE o.user_id = ? AND h.shared_at >= ? AND s.status = '{STATUS_APPROVED}') AS schools
                """
            ),
            (int(company_id), since) * 4,
        ).fetchone()
        if offers is not None:
            rows = conn.execute(
                adapt_sql(
                    "SELECT offer_id, from_school FROM company_applications WHERE company_id = ? AND created_at >= ?"
                ),
                (int(company_id), since),
            ).fetchall()
            mine = [one for one in rows if one["offer_id"] in offers]
            return {
                "applications": len(mine), "from_schools": sum(int(one["from_school"]) for one in mine),
                "followers": 0, "schools": 0,
            }
    return {kind: int(row[kind]) for kind in ("applications", "from_schools", "followers", "schools")}


# --- The page and the e-mail ----------------------------------------------


def _wants_email(user_id: int) -> bool:
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT company_week_off FROM user_notification_settings WHERE user_id = ?"), (int(user_id),)
        ).fetchone()
    return not (row and row["company_week_off"])


def _set(user_id: int, column: str, value: int | str) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql(
                f"""
                INSERT INTO user_notification_settings (user_id, {column}) VALUES (?, ?)
                ON CONFLICT (user_id) DO UPDATE SET {column} = EXCLUDED.{column}
                """
            ),
            (int(user_id), value),
        )


def read_company_week(company_id: int, user_id: int) -> dict[str, Any]:
    """The card of the home page. The e-mail is a choice of each recruiter."""
    return {
        "tasks": read_tasks(company_id),
        "agenda": agenda(company_id),
        "results": read_results(company_id),
        "summary": _wants_email(user_id),
        "email": email_configured(),
    }


def set_company_summary(user_id: int, wanted: bool) -> None:
    init_persistence_tables()
    _set(user_id, "company_week_off", int(not wanted))


def _path(task: dict[str, Any]) -> str:
    if task["kind"] == "messages":
        return "/messages"
    if task["kind"] == "restart":
        return f"/offres/{task['offer_id']}/modifier"
    return f"/offres/{task['offer_id']}" if task["offer_id"] else "/"


def _worth_writing(tasks: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Without an offer online: once a month, and only when candidates are there."""
    first_monday = now.astimezone(ZONE).day <= 7
    return [task for task in tasks if task["kind"] != "restart" or (task["count"] and first_monday)]


def _recruiters_due(now: datetime) -> list[dict[str, Any]]:
    """Owners and colleagues who came lately, not written to since this Monday."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT u.id, u.email, u.full_name, u.preferred_language, c.user_id AS company_id, c.name AS company,
                    m.role
                FROM users u
                LEFT JOIN company_members m ON m.user_id = u.id
                JOIN companies c ON c.user_id = COALESCE(m.company_id, u.id)
                LEFT JOIN user_notification_settings s ON s.user_id = u.id
                WHERE u.account_type = 'company' AND u.blocked_at = '' AND u.email_verified = 1
                    AND c.status = '{STATUS_APPROVED}' AND u.last_login_at >= ?
                    AND COALESCE(s.company_week_off, 0) = 0 AND COALESCE(s.last_week_summary_at, '') < ?
                ORDER BY c.user_id, u.id
                """
            ),
            (_iso(now - timedelta(days=_ASLEEP_DAYS)), _iso(week_start(now))),
        ).fetchall()
    return [dict(row) for row in rows]


def _write(person: dict[str, Any], tasks: list[dict[str, Any]], results: dict[str, int]) -> None:
    locale, base = str(person["preferred_language"] or "fr"), get_app_base_url()
    items = [
        Item(
            t(f"company.week.{task['kind']}", locale=locale, count=task["count"], days=task["days"]),
            task["title"],
            "",
            Link(t("company.week.open", locale=locale), f"{base}{_path(task)}"),
        )
        for task in tasks
    ]
    got = [t(f"company.week.got_{kind}", locale=locale, count=count) for kind, count in results.items() if count]
    intro = [t("company.week.intro" if tasks else "company.week.nothing", locale=locale, company=person["company"])]
    if got:  # before the list of what to do, which follows its own sentence
        intro.insert(0, "\n".join([t("company.week.results", locale=locale), *got]))
    html_body, text_body = render_email(
        locale=locale,
        heading=t("company.week.heading", locale=locale),
        name=str(person["full_name"] or ""),
        intro=intro,
        items=items,
        button=Link(t("company.mail.open", locale=locale), base),
        # The box to untick is on the home page of the company.
        stop=Link(t("email.company_offers_stop", locale=locale), base),
    )
    sent, detail = send_alert_email(
        str(person["email"]), t("company.week.subject", locale=locale, company=person["company"]), html_body,
        text_body=text_body, locale=locale,
    )
    if not sent:
        raise RuntimeError(f"E-mail non envoyé : {detail}")


def run_due_company_weeks(now: datetime | None = None) -> dict[str, int]:
    """On Monday only, once for each recruiter. One failure never stops the others."""
    init_persistence_tables()
    now = now or datetime.now(timezone.utc)
    counts = {"sent": 0, "nothing": 0, "failed": 0}
    local = now.astimezone(ZONE)
    if local.weekday() != 0 or local.hour < SUMMARY_HOUR or not email_configured():
        return counts
    known: dict[int, tuple[list[dict[str, Any]], dict[str, int]]] = {}
    for person in _recruiters_due(now):
        try:
            company_id = int(person["company_id"])
            if company_id not in known:
                known[company_id] = (_worth_writing(read_tasks(company_id, now), now), read_results(company_id, now))
            tasks, results = known[company_id]
            if person["role"] == OFFERS:
                offers = entrusted(int(person["id"]))
                tasks, results = tasks_of(offers, tasks, [], 0), read_results(company_id, now, offers=offers)
            news = bool(tasks) or any(results.values())
            if news:
                _write(person, tasks, results)
            _set(int(person["id"]), "last_week_summary_at", _iso(now))
            counts["sent" if news else "nothing"] += 1
        except Exception:  # noqa: BLE001
            logger.exception("Week of recruiter %s failed", person["id"])
            counts["failed"] += 1
    return counts
