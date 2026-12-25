"""E-mail to the candidates when a company posts an offer that matches their profile.

Each offer is announced once, in one e-mail a day at most per candidate.
"""

from __future__ import annotations

import html
from datetime import datetime, timedelta, timezone
from typing import Any

from auth import _USER_SELECT_SQL, _row_to_user
from config import get_app_base_url
from database import adapt_sql, connect
from email_service import email_configured, send_alert_email
from i18n import t
from observability import get_logger
from persistence import init_persistence_tables
from services.ats_match import build_candidate, evaluate, refused_wishes
from services.companies import now_iso
from services.company_offers import active_cvs, open_offers

logger = get_logger(__name__)

HOURS_BETWEEN_EMAILS = 24
MAX_OFFERS_PER_EMAIL = 10


def set_enabled(user_id: int, enabled: bool) -> None:
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO user_notification_settings (user_id, company_offers_enabled) VALUES (?, ?)
                ON CONFLICT (user_id) DO UPDATE SET company_offers_enabled = EXCLUDED.company_offers_enabled
                """
            ),
            (int(user_id), int(enabled)),
        )


def _claim_offers() -> list[dict[str, Any]]:
    """Open offers never announced, marked at once: a stopped run must not write twice to anyone."""
    since = datetime.now(timezone.utc) - timedelta(hours=HOURS_BETWEEN_EMAILS)
    with connect() as conn:
        last = conn.execute("SELECT MAX(announced_at) AS last FROM company_offers").fetchone()["last"]
        if last and last > since.replace(microsecond=0).isoformat():
            return []
        now = now_iso()
        return [
            offer
            for offer in open_offers()
            if conn.execute(
                adapt_sql("UPDATE company_offers SET announced_at = ? WHERE id = ? AND announced_at IS NULL"),
                (now, offer["id"]),
            ).rowcount
        ]


def _release_offers(offers: list[dict[str, Any]]) -> None:
    with connect() as conn:
        for offer in offers:
            conn.execute(adapt_sql("UPDATE company_offers SET announced_at = NULL WHERE id = ?"), (offer["id"],))


def _subscribers() -> list[dict[str, Any]]:
    columns = ", ".join(f"u.{name.strip()}" for name in _USER_SELECT_SQL.split(","))
    with connect() as conn:
        rows = conn.execute(
            f"""
            SELECT {columns} FROM users u
            JOIN user_notification_settings s ON s.user_id = u.id
            WHERE s.company_offers_enabled = 1 AND u.account_type = 'candidate' AND u.email_verified = 1
            ORDER BY u.id
            """
        ).fetchall()
    return [_row_to_user(row) for row in rows]


def _hidden_offers(user_id: int) -> set[int]:
    """Already applied, already invited by e-mail, or posted by a company the candidate blocked."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT offer_id AS id FROM company_applications WHERE user_id = ?
                UNION
                SELECT offer_id FROM company_invitations WHERE user_id = ?
                UNION
                SELECT o.id FROM company_offers o
                JOIN company_conversations k ON k.company_id = o.user_id
                WHERE k.user_id = ? AND k.blocked = 1
                """
            ),
            (user_id, user_id, user_id),
        ).fetchall()
    return {int(row["id"]) for row in rows}


def _matches(user: dict[str, Any], offers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    user_id = int(user["id"])
    wanted = [offer for offer in offers if not refused_wishes(offer, user)]
    if not wanted:
        return []
    hidden = _hidden_offers(user_id)
    candidate = build_candidate(user, active_cvs([user_id]).get(user_id))
    found = []
    for offer in wanted:
        match = evaluate(offer, candidate)
        if match["eligible"] and offer["id"] not in hidden:
            found.append({**offer, "score": match["score"]})
    return sorted(found, key=lambda offer: offer["score"], reverse=True)


def _send(user: dict[str, Any], offers: list[dict[str, Any]]) -> bool:
    locale = str(user.get("preferred_language") or "fr")
    base = get_app_base_url()
    shown = [
        (
            f"{offer['title']} · {offer['company']['name']} · {offer['score']}/100",
            f"{base}/offres/{offer['id']}",
        )
        for offer in offers[:MAX_OFFERS_PER_EMAIL]
    ]
    greeting = t("email.greeting", locale=locale, name=str(user.get("full_name") or ""))
    intro = t("email.company_offers_intro", locale=locale, count=len(offers))
    all_offers, stop = (t(f"email.company_offers_{key}", locale=locale) for key in ("link", "stop"))
    items = "".join(f'<li><a href="{html.escape(url)}">{html.escape(text)}</a></li>' for text, url in shown)
    sent, detail = send_alert_email(
        str(user["email"]),
        t("email.company_offers_subject", locale=locale, count=len(offers)),
        f"<html><body><p>{html.escape(greeting)}</p><p>{html.escape(intro)}</p><ul>{items}</ul>"
        f'<p><a href="{html.escape(base)}/offres">{html.escape(all_offers)}</a></p>'
        f'<p><small><a href="{html.escape(base)}/alertes">{html.escape(stop)}</a></small></p></body></html>',
        text_body="\n\n".join(
            [greeting, intro, *(f"{text}\n{url}" for text, url in shown), f"{stop} : {base}/alertes"]
        ),
        locale=locale,
    )
    if not sent:
        logger.warning("Company offers e-mail not sent to user %s: %s", user["id"], detail)
    return sent


def run_due_company_offer_alerts() -> dict[str, int]:
    """Every candidate who asked for it. One failure never stops the others."""
    counts = {"offers": 0, "sent": 0, "failed": 0}
    if not email_configured():
        logger.warning("Company offers e-mail skipped: no e-mail service configured")
        return counts
    offers = _claim_offers()
    if not offers:
        return counts
    counts["offers"] = len(offers)
    for user in _subscribers():
        try:
            found = _matches(user, offers)
            if found:
                counts["sent" if _send(user, found) else "failed"] += 1
        except Exception:  # noqa: BLE001
            logger.exception("Company offers e-mail failed for user %s", user["id"])
            counts["failed"] += 1
    if counts["failed"] and not counts["sent"]:
        _release_offers(offers)  # the e-mail service is down: all of it is tried again
    return counts
