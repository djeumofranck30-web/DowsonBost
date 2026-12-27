"""« Ma semaine » : the goal of the candidate, what they sent, what is new, and the summary of every Monday.

The summary leaves on Monday morning, by e-mail or as a notification for those who asked for it, and only
when there is something new: an offer, an answer, or an application that has just become due for a follow-up.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from config import get_app_base_url
from database import adapt_sql, connect
from email_layout import Item, Link, render_email
from email_service import email_configured, send_alert_email, stop_link
from i18n import t
from observability import get_logger
from persistence import (
    FOLLOWUP_AFTER_DAYS,
    applications_needing_followup,
    best_open_offers,
    get_notification_settings,
    init_persistence_tables,
)
from services import push
from services.company_offer_alerts import new_matches

logger = get_logger(__name__)

# One week for everybody: most candidates live at this hour or close to it.
ZONE = ZoneInfo("Europe/Paris")
SUMMARY_HOUR = 7
MAX_GOAL = 50
# Under this score, an offer is not worth a notice.
GOOD_SCORE = 60
_OFFERS_COUNTED = 200
_OFFERS_IN_SUMMARY = 5
_FOLLOWUPS_IN_SUMMARY = 3


def week_start(now: datetime) -> datetime:
    """Monday, midnight in ``ZONE``."""
    local = now.astimezone(ZONE)
    return (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def progress(user_id: int, since: str, until: str) -> dict[str, int]:
    """Applications sent, answers received and interviews obtained between two moments."""
    with connect() as conn:
        # Followed by the candidate, then sent to the companies of DowsonBost.
        found = conn.execute(
            adapt_sql(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN applied_at >= ? AND applied_at < ? THEN 1 ELSE 0 END), 0) AS sent,
                    COALESCE(SUM(CASE WHEN application_status IN ('interview', 'offer', 'rejected')
                        AND status_updated_at >= ? AND status_updated_at < ? THEN 1 ELSE 0 END), 0) AS answers,
                    COALESCE(SUM(CASE WHEN application_status = 'interview'
                        AND status_updated_at >= ? AND status_updated_at < ? THEN 1 ELSE 0 END), 0) AS interviews
                FROM analysis_results
                WHERE user_id = ? AND (applied_at IS NOT NULL OR application_method IS NOT NULL)
                """
            ),
            (since, until) * 3 + (user_id,),
        ).fetchone()
        company = conn.execute(
            adapt_sql(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN created_at >= ? AND created_at < ? THEN 1 ELSE 0 END), 0) AS sent,
                    COALESCE(SUM(CASE WHEN status IN ('interview', 'hired', 'rejected')
                        AND updated_at >= ? AND updated_at < ? THEN 1 ELSE 0 END), 0) AS answers,
                    COALESCE(SUM(CASE WHEN status = 'interview'
                        AND updated_at >= ? AND updated_at < ? THEN 1 ELSE 0 END), 0) AS interviews
                FROM company_applications
                WHERE user_id = ?
                """
            ),
            (since, until) * 3 + (user_id,),
        ).fetchone()
    return {name: int(found[name]) + int(company[name]) for name in ("sent", "answers", "interviews")}


def _found_offers(user_id: int, since: datetime) -> list[dict[str, Any]]:
    """Good offers of the analyses made since then, that no earlier analysis showed and still to deal with."""
    return [
        row
        for row in best_open_offers(user_id, limit=_OFFERS_COUNTED, since=since)
        if row["score"] >= GOOD_SCORE and not row["job"]["already_seen"]
    ]


def read_week(user: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """The card of the home page."""
    now = now or datetime.now(timezone.utc)
    user_id, monday = int(user["id"]), week_start(now)
    settings = get_notification_settings(user_id)
    return {
        "goal": settings["weekly_goal"],
        "summary": settings["week_summary_enabled"],
        "email": email_configured(),
        **progress(user_id, _iso(monday), _iso(now + timedelta(seconds=1))),
        "found_offers": len(_found_offers(user_id, monday)),
        "company_offers": len(new_matches(user, _iso(monday))),
        "followups": len(applications_needing_followup(user_id)),
    }


def save_week(user_id: int, *, goal: int | None = None, summary: bool | None = None) -> None:
    """Changes only what is given."""
    init_persistence_tables()
    changes = {
        "weekly_goal": None if goal is None else max(0, min(MAX_GOAL, goal)),
        "week_summary_enabled": None if summary is None else int(summary),
    }
    with connect() as conn:
        for column, value in changes.items():
            if value is not None:
                _set(conn, user_id, column, value)


def _set(conn: Any, user_id: int, column: str, value: int | str) -> None:
    conn.execute(
        adapt_sql(
            f"""
            INSERT INTO user_notification_settings (user_id, {column}) VALUES (?, ?)
            ON CONFLICT (user_id) DO UPDATE SET {column} = EXCLUDED.{column}
            """
        ),
        (int(user_id), value),
    )


# --- Summary of Monday ----------------------------------------------------


def users_due_for_summary(now: datetime) -> list[tuple[int, bool, bool]]:
    """(candidate, wants the e-mail, wants the notification) not written to since this Monday."""
    init_persistence_tables()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT * FROM (
                    SELECT u.id, COALESCE(s.week_summary_enabled, 0) AS wants_email,
                        CASE WHEN EXISTS (SELECT 1 FROM push_devices p WHERE p.user_id = u.id AND p.week = 1)
                            THEN 1 ELSE 0 END AS wants_push
                    FROM users u
                    LEFT JOIN user_notification_settings s ON s.user_id = u.id
                    WHERE u.account_type = 'candidate' AND u.blocked_at = ''
                        AND COALESCE(s.last_week_summary_at, '') < ?
                ) AS candidates
                WHERE wants_email = 1 OR wants_push = 1
                ORDER BY id
                """
            ),
            (_iso(week_start(now)),),
        ).fetchall()
    return [(int(row["id"]), bool(row["wants_email"]), bool(row["wants_push"])) for row in rows]


def _just_due(entry: dict[str, Any], now: datetime) -> bool:
    """Not yet waiting for a follow-up in the summary of the week before."""
    stamp = str(entry.get("status_updated_at") or entry.get("analysis_created_at") or "")
    return stamp > _iso(now - timedelta(days=FOLLOWUP_AFTER_DAYS + 7))


def _offers(user: dict[str, Any], since: datetime) -> list[dict[str, Any]]:
    """Both kinds of new offers, best first: title, company, score, link."""
    base = get_app_base_url()
    found = [
        {
            "title": row["job"].get("title") or "",
            "company": row["job"].get("company") or "",
            "score": int(row["score"]),
            "url": f"{base}/analyse/{row['analysis_id']}",
        }
        for row in _found_offers(int(user["id"]), since)
    ]
    posted = [
        {
            "title": offer["title"],
            "company": offer["company"]["name"],
            "score": int(offer["score"]),
            "url": f"{base}/offres/{offer['id']}",
        }
        for offer in new_matches(user, _iso(since))
    ]
    return sorted([*posted, *found], key=lambda offer: offer["score"], reverse=True)


def _last_week(done: dict[str, int], goal: int, locale: str) -> str:
    sent = (
        t("email.week_sent_goal", locale=locale, sent=done["sent"], goal=goal)
        if goal
        else t("email.week_sent", locale=locale, sent=done["sent"])
    )
    if not done["answers"]:
        return sent
    return f"{sent} {t('email.week_answers', locale=locale, count=done['answers'])}"


def send_summary(user_id: int, *, by_email: bool, by_push: bool, now: datetime) -> str:
    """Returns ``sent`` or ``nothing``."""
    from auth import get_user_by_id

    user = get_user_by_id(user_id)
    if not user:
        return "nothing"
    monday = week_start(now)
    since = monday - timedelta(days=7)
    done = progress(user_id, _iso(since), _iso(monday))
    offers = _offers(user, since)
    followups = applications_needing_followup(user_id)
    if not (offers or done["answers"] or any(_just_due(entry, now) for entry in followups)):
        return "nothing"
    locale = str(user.get("preferred_language") or "fr")
    news = [
        t(f"email.week_{name}", locale=locale, count=count)
        for name, count in (("offers", len(offers)), ("followups", len(followups)))
        if count
    ]
    if by_email:
        _send_email(user, locale, news, _last_week(done, get_notification_settings(user_id)["weekly_goal"], locale),
                    offers, followups)
    if by_push:
        text = " · ".join(news) or t("email.week_answers", locale=locale, count=done["answers"])
        push.send(user_id, "week", t("email.week_heading", locale=locale), text, "/")
    return "sent"


def _send_email(
    user: dict[str, Any], locale: str, news: list[str], last_week: str,
    offers: list[dict[str, Any]], followups: list[dict[str, Any]],
) -> None:
    items = [
        Item(offer["title"], offer["company"], f"{offer['score']}/100",
             Link(t("email.view_offer", locale=locale), offer["url"]))
        for offer in offers[:_OFFERS_IN_SUMMARY]
    ] + [
        Item(
            str(entry["job"].get("title") or t("email.default_job", locale=locale)),
            str(entry["job"].get("company") or ""),
            t("email.week_to_follow_up", locale=locale),
            Link(t("email.followup_link", locale=locale), f"{get_app_base_url()}/candidatures"),
        )
        for entry in followups[:_FOLLOWUPS_IN_SUMMARY]
    ]
    html_body, text_body = render_email(
        locale=locale,
        heading=t("email.week_heading", locale=locale),
        name=str(user.get("full_name") or ""),
        intro=[last_week, *([t("email.week_news", locale=locale, news=", ".join(news))] if news else [])],
        items=items,
        button=Link(t("email.week_button", locale=locale), get_app_base_url()),
        stop=stop_link(locale),
    )
    sent, detail = send_alert_email(
        str(user["email"]), t("email.week_subject", locale=locale), html_body, text_body=text_body, locale=locale
    )
    if not sent:
        raise RuntimeError(f"E-mail non envoyé : {detail}")


def run_due_week_summaries(now: datetime | None = None) -> dict[str, int]:
    """On Monday only, once for each candidate. One failure never stops the others."""
    now = now or datetime.now(timezone.utc)
    counts = {"sent": 0, "nothing": 0, "failed": 0}
    local = now.astimezone(ZONE)
    if local.weekday() != 0 or local.hour < SUMMARY_HOUR:
        return counts
    can_write = email_configured()
    for user_id, wants_email, wants_push in users_due_for_summary(now):
        by_email = wants_email and can_write
        if not (by_email or wants_push):
            continue
        try:
            outcome = send_summary(user_id, by_email=by_email, by_push=wants_push, now=now)
            # Even without news: an offer found this afternoon waits for the next summary.
            with connect() as conn:
                _set(conn, user_id, "last_week_summary_at", _iso(now))
        except Exception:  # noqa: BLE001
            logger.exception("Summary of the week failed for user %s", user_id)
            outcome = "failed"
        counts[outcome] += 1
    return counts
