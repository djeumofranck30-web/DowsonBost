"""Tell the administrators about pages that broke for an account, failed analyses, exhausted AI quota, failed backups,
lost e-mails and a collection of offers that stopped.

One grouped e-mail. When it cannot leave either, a notification goes to ALERT_PUSH_URL (ntfy).
"""

from __future__ import annotations

import os
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from config import get_admin_accounts, get_app_base_url, get_secret
from email_layout import Item, Link, render_email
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

INCIDENT_KINDS = ("account.failed", "analysis.failed", "llm.quota", "backup.failed", "email.failed", "collect.failed")
# At most one e-mail per period, whatever the number of incidents.
MIN_HOURS_BETWEEN_EMAILS = 6
# Sooner after a lost e-mail: this one also tells whether the service works again.
MIN_HOURS_AFTER_LOST_EMAIL = 1
# Older incidents are not announced (first start on an existing database).
MAX_AGE_HOURS = 24
# A backup is made every day (deploy/backup.sh).
BACKUP_MAX_AGE_HOURS = 36


def _hours_ago(hours: int) -> str:
    moment = datetime.now(timezone.utc) - timedelta(hours=hours)
    return moment.replace(microsecond=0).isoformat()


def backup_problem() -> str:
    """What is wrong with the files of deploy/backup.sh, or "". A new server has none yet."""
    named = os.getenv("BACKUP_DIR", "").strip()
    if not named:
        return ""
    folder = Path(named)
    if (folder / "ECHEC").exists():
        return "La dernière sauvegarde de la base a échoué. Détail : docker compose logs backup"
    if (folder / "ECHEC_RESTAURATION").exists():
        return "La dernière sauvegarde de la base ne peut pas être restaurée. Détail : docker compose logs backup"
    if (folder / "ECHEC_COPIE").exists():
        return "Les sauvegardes ne partent plus hors du serveur. Détail : docker compose logs offsite"
    times = [path.stat().st_mtime for path in folder.glob("dowsonbost-*.sql.gz")]
    if times and time.time() - max(times) > BACKUP_MAX_AGE_HOURS * 3600:
        return f"Aucune sauvegarde de la base depuis plus de {BACKUP_MAX_AGE_HOURS} heures."
    return ""


def record_backup_incident() -> bool:
    """One incident per day while the backups fail. True when one was recorded."""
    problem = backup_problem()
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


def record_email_failure(detail: str) -> None:
    """At most one incident per hour, until an e-mail to the administrators goes through."""
    try:
        with connect() as conn:
            known = conn.execute(
                adapt_sql(
                    "SELECT 1 FROM admin_events WHERE kind = 'email.failed' AND notified_at IS NULL"
                    " AND created_at > ? LIMIT 1"
                ),
                (_hours_ago(1),),
            ).fetchone()
    except Exception:  # noqa: BLE001 — the caller only wants to know that its e-mail did not leave
        logger.warning("Could not read the e-mail incidents", exc_info=True)
        return
    if known:
        return
    record_admin_event(
        "email.failed",
        message="Si cela dure, personne ne peut confirmer son inscription ni retrouver son mot de passe."
        f" Vérifiez les réglages e-mail du serveur. Réponse du service : {detail}",
        severity=SEVERITY_ERROR,
        source="email",
    )


def _push_outage() -> None:
    """Notification outside e-mail, once per ``MIN_HOURS_BETWEEN_EMAILS``. It names nobody."""
    url = get_secret("ALERT_PUSH_URL", "").strip()
    if not url:
        return
    with connect() as conn:
        known = conn.execute(
            adapt_sql("SELECT 1 FROM admin_events WHERE kind = 'email.outage' AND created_at > ? LIMIT 1"),
            (_hours_ago(MIN_HOURS_BETWEEN_EMAILS),),
        ).fetchone()
    if known:
        return
    text = (
        "DowsonBost : les e-mails ne partent plus. Les nouveaux inscrits ne peuvent pas confirmer leur adresse."
        f" Détail : {get_app_base_url()}/dashboard"
    )
    try:
        requests.post(url, data=text.encode(), timeout=10).raise_for_status()
    except requests.RequestException as exc:
        # The address is a secret: it stays out of the logs.
        logger.error("Outage notification not sent: %s", type(exc).__name__)
        return
    record_admin_event("email.outage", message="Notification envoyée hors e-mail.", source="email")


def _incident_email(subject: str, events: list[dict[str, str]]) -> tuple[str, str]:
    """(HTML, text): one line per kind of incident, with its count and its latest message."""
    counts = Counter(event["title"] for event in events)
    latest = {event["title"]: event["message"] for event in events}
    return render_email(
        locale="fr",
        heading=subject.removeprefix("[DowsonBost]").strip(),
        intro=["DowsonBost a rencontré des problèmes récemment :"],
        items=[Item(f"{title} ({count} fois)", latest[title][:300]) for title, count in counts.most_common()],
        button=Link("Ouvrir l'espace administrateur", f"{get_app_base_url()}/dashboard"),
        note="Cet e-mail est groupé : vous n'en recevez pas un par problème.",
    )


def run_due_incident_alerts() -> str:
    """Returns ``sent``, ``nothing``, ``waiting``, ``skipped`` or ``failed``."""
    recipients = [email for email, _password in get_admin_accounts()]
    if not recipients or not email_configured():
        logger.warning("Incident e-mail skipped: no administrator or no e-mail service configured")
        return "skipped"
    events = unnotified_admin_events(INCIDENT_KINDS, since=_hours_ago(MAX_AGE_HOURS))
    if not events:
        return "nothing"
    lost_email = any(event["kind"] == "email.failed" for event in events)
    wait = MIN_HOURS_AFTER_LOST_EMAIL if lost_email else MIN_HOURS_BETWEEN_EMAILS
    if last_admin_notification_at() > _hours_ago(wait):
        return "waiting"

    failures = sum(event["kind"] == "analysis.failed" for event in events)
    broken = sum(event["kind"] == "account.failed" for event in events)
    if any(event["kind"] == "backup.failed" for event in events):
        subject = "[DowsonBost] Sauvegarde de la base en échec"
    elif lost_email:
        subject = "[DowsonBost] Un e-mail n'est pas parti"
    elif broken:
        subject = f"[DowsonBost] {broken} panne(s) rencontrée(s) sur le site"
    elif failures:
        subject = f"[DowsonBost] {failures} analyse(s) en échec"
    elif any(event["kind"] == "collect.failed" for event in events):
        subject = "[DowsonBost] La collecte des offres est arrêtée"
    else:
        subject = "[DowsonBost] Limite de l'IA atteinte"
    html_body, text_body = _incident_email(subject, events)
    delivered = False
    for email in recipients:
        sent, message = send_alert_email(email, subject, html_body, text_body=text_body, locale="fr")
        delivered = delivered or sent
        if not sent:
            logger.error("Incident e-mail not sent: %s", message)
    if not delivered:
        _push_outage()
        return "failed"
    mark_admin_events_notified([int(event["id"]) for event in events])
    return "sent"
