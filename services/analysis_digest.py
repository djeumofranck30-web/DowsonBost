"""Daily or weekly e-mail with the best offers of the candidate's analyses."""

from __future__ import annotations

from typing import Any

from email_service import email_configured, maybe_send_analysis_alert
from i18n import set_locale
from observability import get_logger
from persistence import (
    best_results_since,
    get_notification_settings,
    get_users_due_for_analysis_digest,
    mark_alert_sent,
    utc_now_iso,
)

logger = get_logger(__name__)


def send_digest(row: dict[str, Any]) -> str:
    """Returns ``sent`` or ``nothing``."""
    from auth import get_user_by_id

    user_id = int(row["user_id"])
    read_at = utc_now_iso()  # an analysis finished while sending goes in the next summary
    settings = get_notification_settings(user_id)
    offers = best_results_since(user_id, row["since"], int(settings["alert_min_score"]))
    user = get_user_by_id(user_id)
    if not offers or not user:
        return "nothing"
    sent, message = maybe_send_analysis_alert(
        str(user.get("email") or ""),
        str(user.get("full_name") or ""),
        str(user.get("target_job_title") or ""),
        offers,
        settings,
        locale=set_locale(str(user.get("preferred_language") or "fr")),
    )
    if not sent:
        raise RuntimeError(f"E-mail non envoyé : {message}")
    mark_alert_sent(user_id, read_at)
    return "sent"


def run_due_analysis_digests() -> dict[str, int]:
    """Every candidate whose summary is due. One failure never stops the others."""
    counts = {"sent": 0, "nothing": 0, "failed": 0}
    if not email_configured():
        logger.warning("Analysis summaries skipped: no e-mail service configured")
        return counts
    for row in get_users_due_for_analysis_digest():
        try:
            outcome = send_digest(row)
        except Exception:  # noqa: BLE001
            logger.exception("Analysis summary failed for user %s", row["user_id"])
            outcome = "failed"
        counts[outcome] += 1
    return counts
