"""E-mail and notification to the candidates when a company posts an offer that matches their profile, or when
a company they follow posts one.

Each offer is announced once, in one e-mail a day at most per candidate.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from auth import _USER_SELECT_SQL, _row_to_user
from config import get_app_base_url
from database import adapt_sql, connect
from email_layout import Item, Link, render_email
from email_service import email_configured, send_alert_email, stop_link
from i18n import t
from observability import get_logger
from persistence import init_persistence_tables
from services.ats_match import build_candidate, evaluate, refused_wishes
from services.companies import now_iso
from services.company_offers import active_cvs, open_offers
from services.offer_pages import offer_path
from services.push import tell_offers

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


def _subscribers() -> list[tuple[dict[str, Any], bool, set[int], bool]]:
    """(candidate, asked for the offers that match by e-mail, companies followed, asked for notifications)."""
    columns = ", ".join(f"u.{name.strip()}" for name in _USER_SELECT_SQL.split(","))
    with connect() as conn:
        rows = conn.execute(
            f"""
            SELECT {columns}, COALESCE(s.company_offers_enabled, 0) AS wants_matches,
                EXISTS (SELECT 1 FROM push_devices p WHERE p.user_id = u.id AND p.offers = 1) AS wants_push
            FROM users u
            LEFT JOIN user_notification_settings s ON s.user_id = u.id
            WHERE u.account_type = 'candidate' AND u.email_verified = 1 AND u.blocked_at = ''
                AND (s.company_offers_enabled = 1 OR EXISTS (SELECT 1 FROM company_follows f WHERE f.user_id = u.id)
                    OR EXISTS (SELECT 1 FROM push_devices p WHERE p.user_id = u.id AND p.offers = 1))
            ORDER BY u.id
            """
        ).fetchall()
        follows = conn.execute("SELECT user_id, company_id FROM company_follows").fetchall()
    followed: dict[int, set[int]] = {}
    for row in follows:
        followed.setdefault(int(row["user_id"]), set()).add(int(row["company_id"]))
    return [
        (_row_to_user(row), bool(row["wants_matches"]), followed.get(int(row["id"]), set()), bool(row["wants_push"]))
        for row in rows
    ]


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


def _matches(user: dict[str, Any], offers: list[dict[str, Any]], hidden: set[int]) -> list[dict[str, Any]]:
    user_id = int(user["id"])
    wanted = [offer for offer in offers if not refused_wishes(offer, user)]
    if not wanted:
        return []
    candidate = build_candidate(user, active_cvs([user_id]).get(user_id))
    found = []
    for offer in wanted:
        match = evaluate(offer, candidate)
        if match["eligible"] and offer["id"] not in hidden:
            found.append({**offer, "score": match["score"]})
    return sorted(found, key=lambda offer: offer["score"], reverse=True)


def new_matches(user: dict[str, Any], since: str) -> list[dict[str, Any]]:
    """Open offers posted since then that match the candidate and wait for them, best first, with their score."""
    offers = [offer for offer in open_offers() if str(offer["published_at"] or "") >= since]
    return _matches(user, offers, _hidden_offers(int(user["id"]))) if offers else []


def _offers_for(
    user: dict[str, Any], offers: list[dict[str, Any]], wants_matches: bool, followed: set[int]
) -> list[dict[str, Any]]:
    """Offers that match, with their score, then the others of the companies followed."""
    from_followed = [offer for offer in offers if offer["company_id"] in followed]
    if not (wants_matches or from_followed):
        return []
    hidden = _hidden_offers(int(user["id"]))
    found = _matches(user, offers, hidden) if wants_matches else []
    skipped = hidden | {offer["id"] for offer in found}
    return [*found, *(offer for offer in from_followed if offer["id"] not in skipped)]


def _item(offer: dict[str, Any], locale: str) -> Item:
    # Someone whose profile does not match can only open the public page of the offer.
    matches = "score" in offer
    return Item(
        offer["title"],
        offer["company"]["name"],
        f"{offer['score']}/100" if matches else t("email.followed_company", locale=locale),
        Link(t("email.view_offer", locale=locale), get_app_base_url() + _path(offer)),
    )


def _path(offer: dict[str, Any]) -> str:
    return f"/offres/{offer['id']}" if "score" in offer else offer_path(offer)


def _subject(offers: list[dict[str, Any]], locale: str) -> str:
    kind = "company_offers" if "score" in offers[0] else "followed_offers"
    return t(f"email.{kind}_subject", locale=locale, count=len(offers))


def _push(user: dict[str, Any], offers: list[dict[str, Any]]) -> None:
    tell_offers(
        user,
        _subject(offers, str(user.get("preferred_language") or "fr")),
        [(offer["title"], offer["company"]["name"]) for offer in offers],
        _path(offers[0]) if len(offers) == 1 else "/offres",
    )


def _send(user: dict[str, Any], offers: list[dict[str, Any]]) -> bool:
    kind = "company_offers" if "score" in offers[0] else "followed_offers"
    locale = str(user.get("preferred_language") or "fr")
    html_body, text_body = render_email(
        locale=locale,
        heading=t("email.alert_heading", locale=locale),
        name=str(user.get("full_name") or ""),
        intro=[t(f"email.{kind}_intro", locale=locale, count=len(offers))],
        items=[_item(offer, locale) for offer in offers[:MAX_OFFERS_PER_EMAIL]],
        button=Link(t("email.company_offers_link", locale=locale), f"{get_app_base_url()}/offres"),
        stop=stop_link(locale),
    )
    sent, detail = send_alert_email(
        str(user["email"]),
        _subject(offers, locale),
        html_body,
        text_body=text_body,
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
    to_push = []
    for user, wants_matches, followed, wants_push in _subscribers():
        try:
            found = _offers_for(user, offers, wants_matches, followed)
            if wants_push:
                to_push.append((user, found if wants_matches else _offers_for(user, offers, True, followed)))
            if found:
                counts["sent" if _send(user, found) else "failed"] += 1
        except Exception:  # noqa: BLE001
            logger.exception("Company offers e-mail failed for user %s", user["id"])
            counts["failed"] += 1
    if counts["failed"] and not counts["sent"]:
        _release_offers(offers)  # the e-mail service is down: all of it is tried again
        return counts
    for user, found in to_push:
        if found:
            _push(user, found)
    return counts
