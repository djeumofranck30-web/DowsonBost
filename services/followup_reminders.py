"""E-mail reminder: applications left without a reply, each announced once."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from config import get_app_base_url
from email_service import build_followup_email, email_configured, send_alert_email
from i18n import set_locale, t
from observability import get_logger
from persistence import (
    applications_needing_followup,
    get_users_due_for_followup_email,
    mark_followups_sent,
)

logger = get_logger(__name__)


def _days_since(entry: dict[str, Any]) -> int:
    stamp = str(entry.get("status_updated_at") or entry.get("analysis_created_at"))
    applied = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if applied.tzinfo is None:
        applied = applied.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - applied).days


def remind_user(user_id: int) -> str:
    """Returns ``sent`` or ``nothing``."""
    from auth import get_user_by_id

    due = [e for e in applications_needing_followup(user_id) if not e["followup_sent_at"]]
    user = get_user_by_id(user_id)
    if not due or not user:
        return "nothing"
    locale = set_locale(str(user.get("preferred_language") or "fr"))
    html_body, text_body = build_followup_email(
        str(user.get("full_name") or ""),
        [{"job": entry["job"], "days": _days_since(entry)} for entry in due],
        locale=locale,
        app_url=f"{get_app_base_url()}/candidatures",
    )
    sent, message = send_alert_email(
        str(user.get("email") or ""),
        t("email.followup_subject", locale=locale, count=len(due)),
        html_body,
        text_body=text_body,
        locale=locale,
    )
    if not sent:
        raise RuntimeError(f"E-mail non envoyé : {message}")
    mark_followups_sent(user_id, [int(entry["result_id"]) for entry in due])
    return "sent"


def run_due_followup_reminders() -> dict[str, int]:
    """Every candidate who asked for reminders. One failure never stops the others."""
    counts = {"sent": 0, "nothing": 0, "failed": 0}
    if not email_configured():
        logger.warning("Follow-up reminders skipped: no e-mail service configured")
        return counts
    for user_id in get_users_due_for_followup_email():
        try:
            outcome = remind_user(user_id)
        except Exception:  # noqa: BLE001
            logger.exception("Follow-up reminder failed for user %s", user_id)
            outcome = "failed"
        counts[outcome] += 1
    return counts
