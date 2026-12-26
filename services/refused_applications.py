"""Applications sent by e-mail that the mail server of the recruiter refused.

The e-mail service accepts the message, then learns seconds or hours later that the address does
not exist. The scheduler asks it (Brevo or Resend), then the candidate is told and can apply
another way. With a plain SMTP server the refusal comes back to the sender mailbox: nothing to ask.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from config import get_app_base_url, get_secret
from database import adapt_sql, connect
from email_layout import Item, Link, render_email
from email_service import send_alert_email
from i18n import set_locale, t
from observability import get_logger
from persistence import init_persistence_tables, mark_application_refused, utc_now_iso

logger = get_logger(__name__)

BREVO_EVENTS_URL = "https://api.brevo.com/v3/smtp/statistics/events"
RESEND_EMAIL_URL = "https://api.resend.com/emails/"
# Final refusals only: after a "soft" one the service tries again by itself.
_BREVO_REFUSED = ("hardBounces", "blocked", "invalid")
_RESEND_REFUSED = {"bounced", "failed", "suppressed"}
_RESEND_ARRIVED = {"delivered", "opened", "clicked", "complained"}
# Mail servers give up after a few days at most.
_WATCHED_DAYS = 4
# Resend is asked message by message, and limits the requests per second.
_RESEND_PER_RUN = 60
_RESEND_PAUSE = 0.6
_TIMEOUT = 20


def _days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()


def watch_application(user_id: int, result_id: int, to_email: str, message_id: str) -> None:
    """``message_id``: « brevo:… » or « resend:… », empty when the service gave none. Never raises."""
    if not message_id:
        return
    try:
        init_persistence_tables()
        with connect() as conn:
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO application_emails (message_id, user_id, result_id, to_email, sent_at)
                    VALUES (?, ?, ?, ?, ?) ON CONFLICT (message_id) DO NOTHING
                    """
                ),
                (message_id, int(user_id), int(result_id), to_email.strip().lower(), utc_now_iso()),
            )
    except Exception:  # noqa: BLE001 - the application itself has left
        logger.exception("Application e-mail of result %s not watched", result_id)


def is_refused_address(email: str) -> bool:
    """An address that refused an application, whoever sent it."""
    init_persistence_tables()
    with connect() as conn:
        return bool(
            conn.execute(
                adapt_sql("SELECT 1 FROM application_emails WHERE to_email = ? AND state = 'refused' LIMIT 1"),
                (email.strip().lower(),),
            ).fetchone()
        )


def _watched(provider: str, limit: int) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT message_id, user_id, result_id, to_email FROM application_emails
                WHERE state = '' AND sent_at >= ? AND message_id LIKE ? ORDER BY checked_at, sent_at LIMIT ?
                """
            ),
            (_days_ago(_WATCHED_DAYS), f"{provider}:%", limit),
        ).fetchall()
    return [dict(row) for row in rows]


def _set_state(message_id: str, state: str) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE application_emails SET state = ?, checked_at = ? WHERE message_id = ?"),
            (state, utc_now_iso(), message_id),
        )


def _get(url: str, headers: dict[str, str], params: dict[str, Any] | None = None) -> dict[str, Any]:
    answer = requests.get(url, headers=headers, params=params, timeout=_TIMEOUT)
    answer.raise_for_status()
    return answer.json() or {}


def _refused_by_brevo(watched: list[dict[str, Any]]) -> list[dict[str, Any]]:
    headers = {"api-key": get_secret("BREVO_API_KEY", ""), "accept": "application/json"}
    refused: set[str] = set()
    for kind in _BREVO_REFUSED:
        params = {"event": kind, "days": _WATCHED_DAYS + 1, "limit": 2500}
        for event in _get(BREVO_EVENTS_URL, headers, params).get("events") or []:
            refused.add(f"brevo:{str(event.get('messageId') or '').strip()}")
    return [email for email in watched if email["message_id"] in refused]


def _refused_by_resend(watched: list[dict[str, Any]]) -> list[dict[str, Any]]:
    headers = {"Authorization": f"Bearer {get_secret('RESEND_API_KEY', '')}"}
    refused = []
    for number, email in enumerate(watched):
        if number:
            time.sleep(_RESEND_PAUSE)
        state = str(_get(RESEND_EMAIL_URL + email["message_id"].partition(":")[2], headers).get("last_event") or "")
        if state in _RESEND_REFUSED:
            refused.append(email)
        else:
            _set_state(email["message_id"], "arrived" if state in _RESEND_ARRIVED else "")
    return refused


def _tell_candidate(email: dict[str, Any]) -> bool:
    """False when the candidate has moved the application on meanwhile: nothing to say."""
    from auth import get_user_by_id

    user = get_user_by_id(int(email["user_id"]))
    if not user:
        return False
    locale = set_locale(str(user.get("preferred_language") or "fr"))
    note = t("api.refused_note", locale=locale, date=f"{datetime.now(timezone.utc):%d/%m/%Y}", email=email["to_email"])
    job = mark_application_refused(int(user["id"]), int(email["result_id"]), note)
    if job is None:
        return False
    html_body, text_body = render_email(
        locale=locale,
        heading=t("email.refused_heading", locale=locale),
        name=str(user.get("full_name") or ""),
        intro=[t("email.refused_intro", locale=locale, email=email["to_email"])],
        items=[Item(str(job.get("title") or t("email.default_job", locale=locale)), str(job.get("company") or ""))],
        after=[t("email.refused_next", locale=locale)],
        button=Link(t("email.followup_link", locale=locale), f"{get_app_base_url()}/candidatures"),
    )
    sent, detail = send_alert_email(
        str(user.get("email") or ""),
        t("email.refused_subject", locale=locale, title=str(job.get("title") or "")),
        html_body,
        text_body=text_body,
        locale=locale,
    )
    if not sent:  # the page « Candidatures » says it too
        logger.warning("Refused application of user %s not announced: %s", user["id"], detail)
    return True


def run_due_refused_applications() -> dict[str, int]:
    """Ask the e-mail service about the last applications. One failure never stops the others."""
    init_persistence_tables()
    counts = {"watched": 0, "refused": 0, "failed": 0}
    for provider, key, limit, find in (
        ("brevo", "BREVO_API_KEY", 5000, _refused_by_brevo),
        ("resend", "RESEND_API_KEY", _RESEND_PER_RUN, _refused_by_resend),
    ):
        watched = _watched(provider, limit) if get_secret(key, "") else []
        counts["watched"] += len(watched)
        try:
            refused = find(watched) if watched else []
        except (requests.RequestException, ValueError) as exc:
            # A key that may only send cannot read what happened to the messages.
            logger.warning("Refused applications not read from %s: %s", provider, type(exc).__name__)
            counts["failed"] += 1
            continue
        for email in refused:
            try:
                _set_state(email["message_id"], "refused")
                counts["refused"] += _tell_candidate(email)
            except Exception:  # noqa: BLE001
                logger.exception("Refused application of result %s not handled", email["result_id"])
                counts["failed"] += 1
    return counts
