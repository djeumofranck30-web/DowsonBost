"""E-mail to the administrators: failed analyses and exhausted AI quota, grouped."""

from __future__ import annotations

import html
from collections import Counter
from datetime import datetime, timedelta, timezone

from config import get_admin_accounts, get_app_base_url
from email_service import email_configured, send_alert_email
from observability import get_logger
from services.admin_events import (
    last_admin_notification_at,
    mark_admin_events_notified,
    unnotified_admin_events,
)

logger = get_logger(__name__)

INCIDENT_KINDS = ("analysis.failed", "llm.quota")
# At most one e-mail per period, whatever the number of incidents.
MIN_HOURS_BETWEEN_EMAILS = 6
# Older incidents are not announced (first start on an existing database).
MAX_AGE_HOURS = 24


def _hours_ago(hours: int) -> str:
    moment = datetime.now(timezone.utc) - timedelta(hours=hours)
    return moment.replace(microsecond=0).isoformat()


def _incident_html(events: list[dict[str, str]]) -> str:
    """One line per kind of incident, with its count and its latest message."""
    counts = Counter(event["title"] for event in events)
    latest = {event["title"]: event["message"] for event in events}
    rows = "".join(
        f"<li><strong>{html.escape(title)}</strong> ({count} fois)<br>"
        f"{html.escape(latest[title][:300])}</li>"
        for title, count in counts.most_common()
    )
    return f"""
    <html><body>
    <p>DowsonBost a rencontré des problèmes récemment :</p>
    <ul>{rows}</ul>
    <p><a href="{html.escape(get_app_base_url())}/dashboard">Ouvrir l'espace administrateur</a></p>
    <p>Vous recevez au plus un e-mail toutes les {MIN_HOURS_BETWEEN_EMAILS} heures.</p>
    </body></html>
    """


def run_due_incident_alerts() -> str:
    """Returns ``sent``, ``nothing``, ``waiting``, ``skipped`` or ``failed``."""
    recipients = [email for email, _password in get_admin_accounts()]
    if not recipients or not email_configured():
        logger.warning("Incident e-mail skipped: no administrator or no e-mail service configured")
        return "skipped"
    events = unnotified_admin_events(INCIDENT_KINDS, since=_hours_ago(MAX_AGE_HOURS))
    if not events:
        return "nothing"
    if last_admin_notification_at() > _hours_ago(MIN_HOURS_BETWEEN_EMAILS):
        return "waiting"

    failures = sum(event["kind"] == "analysis.failed" for event in events)
    subject = (
        f"[DowsonBost] {failures} analyse(s) en échec"
        if failures
        else "[DowsonBost] Limite de l'IA atteinte"
    )
    body = _incident_html(events)
    delivered = False
    for email in recipients:
        sent, message = send_alert_email(email, subject, body, locale="fr")
        delivered = delivered or sent
        if not sent:
            logger.error("Incident e-mail not sent: %s", message)
    if not delivered:
        return "failed"
    mark_admin_events_notified([int(event["id"]) for event in events])
    return "sent"
