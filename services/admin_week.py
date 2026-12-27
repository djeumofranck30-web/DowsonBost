"""E-mail of Monday for the administrators: what waits for them, and what the last seven days brought."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from config import get_admin_emails, get_app_base_url
from database import adapt_sql, connect
from email_layout import Item, Link, render_email
from email_service import email_configured, send_alert_email
from observability import get_logger
from persistence import init_persistence_tables
from services.admin_events import record_admin_event
from services.my_week import SUMMARY_HOUR, ZONE, week_start
from services.organisation_stats import count_quiet
from services.support import admin_support_unread

logger = get_logger(__name__)

KIND = "admin.week"
# (one, several)
_WAITING = {
    "reports": ("signalement à traiter", "signalements à traiter"),
    "companies": ("entreprise à valider", "entreprises à valider"),
    "schools": ("école à valider", "écoles à valider"),
    "messages": ("message non lu", "messages non lus"),
    "quiet": ("entreprise ou école à relancer", "entreprises et écoles à relancer"),
}
_NEW = {
    "candidates": "Nouveaux candidats",
    "organisations": "Nouvelles entreprises et écoles",
    "offers": "Offres publiées par les entreprises",
    "applications": "Candidatures reçues par les entreprises",
}


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _figures(now: datetime) -> tuple[dict[str, int], dict[str, int]]:
    """What waits, and what is new."""
    since = _iso(now - timedelta(days=7))
    with connect() as conn:
        def count(sql: str, *values: str) -> int:
            return int(conn.execute(adapt_sql(f"SELECT COUNT(*) AS n FROM {sql}"), values).fetchone()["n"])

        waiting = {
            "reports": count("content_reports WHERE status = 'open'"),
            "companies": count("companies WHERE status = 'pending'"),
            "schools": count("schools WHERE status = 'pending'"),
        }
        new = {
            "candidates": count("users WHERE account_type = 'candidate' AND created_at >= ?", since),
            "organisations": count("companies WHERE created_at >= ?", since) + count("schools WHERE created_at >= ?", since),
            "offers": count("company_offers WHERE published_at >= ?", since),
            "applications": count("company_applications WHERE created_at >= ?", since),
        }
    return {**waiting, "messages": admin_support_unread(), "quiet": count_quiet()}, new


def _already_sent(now: datetime) -> bool:
    with connect() as conn:
        return bool(conn.execute(
            adapt_sql("SELECT 1 FROM admin_events WHERE kind = ? AND created_at >= ? LIMIT 1"),
            (KIND, _iso(week_start(now))),
        ).fetchone())


def run_due_admin_week(now: datetime | None = None) -> str:
    """On Monday, once. Returns ``sent``, ``nothing``, ``waiting`` or ``failed``."""
    init_persistence_tables()
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(ZONE)
    emails = sorted(get_admin_emails())
    if local.weekday() != 0 or local.hour < SUMMARY_HOUR or not emails or not email_configured() or _already_sent(now):
        return "waiting"
    waiting, new = _figures(now)
    if not any(waiting.values()) and not any(new.values()):
        return "nothing"
    news = [f"{label} : {new[kind]}" for kind, label in _NEW.items() if new[kind]]
    todo = [Item(f"{waiting[kind]} {names[waiting[kind] > 1]}") for kind, names in _WAITING.items() if waiting[kind]]
    html_body, text_body = render_email(
        locale="fr",
        heading="Votre semaine d'administrateur",
        intro=[
            *(["\n".join(["Ces 7 derniers jours :", *news])] if news else []),
            "Voici ce qui vous attend :" if todo else "Rien ne vous attend. Tout est à jour.",
        ],
        items=todo or None,
        button=Link("Ouvrir l'espace administrateur", f"{get_app_base_url()}/dashboard"),
    )
    sent = 0
    for email in emails:
        ok, detail = send_alert_email(
            email, "[DowsonBost] Votre semaine d'administrateur", html_body, text_body=text_body, locale="fr"
        )
        sent += ok
        if not ok:
            logger.warning("Week of the administrators not sent: %s", detail)
    if not sent:
        return "failed"
    record_admin_event(KIND, message="Résumé envoyé par e-mail.", source="email", dedupe=False)
    return "sent"
