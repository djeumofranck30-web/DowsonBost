"""E-mail to the administrators: failed analyses, exhausted AI quota and failed backups, grouped."""

from __future__ import annotations

import html
import os
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import get_admin_accounts, get_app_base_url
from email_service import email_configured, send_alert_email
from database import adapt_sql, connect
from observability import get_logger
from services.admin_events import (
    SEVERITY_ERROR,
    last_admin_notification_at,
    mark_admin_events_notified,
    record_admin_event,
    unnotified_admin_events,
)

logger = get_logger(__name__)

INCIDENT_KINDS = ("analysis.failed", "llm.quota", "backup.failed")
# At most one e-mail per period, whatever the number of incidents.
MIN_HOURS_BETWEEN_EMAILS = 6
# Older incidents are not announced (first start on an existing database).
MAX_AGE_HOURS = 24
# A backup is made every day (deploy/backup.sh).
BACKUP_MAX_AGE_HOURS = 36


def _hours_ago(hours: int) -> str:
    moment = datetime.now(timezone.utc) - timedelta(hours=hours)
    return moment.replace(microsecond=0).isoformat()


def _backup_problem(folder: Path) -> str:
    """What is wrong with the files of deploy/backup.sh, or "". A new server has none yet."""
    if (folder / "ECHEC").exists():
        return "La dernière sauvegarde de la base a échoué. Détail : docker compose logs backup"
    times = [path.stat().st_mtime for path in folder.glob("dowsonbost-*.sql.gz")]
    if times and time.time() - max(times) > BACKUP_MAX_AGE_HOURS * 3600:
        return f"Aucune sauvegarde de la base depuis plus de {BACKUP_MAX_AGE_HOURS} heures."
    return ""


def record_backup_incident() -> bool:
    """One incident per day while the backups fail. True when one was recorded."""
    folder = os.getenv("BACKUP_DIR", "").strip()
    problem = _backup_problem(Path(folder)) if folder else ""
    if not problem:
        return False
    with connect() as conn:
        known = conn.execute(
            adapt_sql("SELECT 1 FROM admin_events WHERE kind = 'backup.failed' AND created_at > ? LIMIT 1"),
            (_hours_ago(24),),
        ).fetchone()
    if known:
        return False
    record_admin_event("backup.failed", message=problem, severity=SEVERITY_ERROR, source="backup")
    return True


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
    if any(event["kind"] == "backup.failed" for event in events):
        subject = "[DowsonBost] Sauvegarde de la base en échec"
    elif failures:
        subject = f"[DowsonBost] {failures} analyse(s) en échec"
    else:
        subject = "[DowsonBost] Limite de l'IA atteinte"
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
