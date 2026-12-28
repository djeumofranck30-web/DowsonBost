"""The interviews of one account as a calendar that Google, Outlook or Apple reads by itself.

The address is a secret: it holds a signature of the account and of a number that changes when the person asks for
another address. The calendar programs come back when they want (up to a day for Google): the date to trust is the
one of the site. Nothing is read from their calendar.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Any

from auth import get_user_by_id
from config import get_app_base_url, get_jwt_secret
from database import adapt_sql, connect
from i18n import t
from services.company_roles import only_theirs
from services.companies import CompanyError
from services.video_rooms import IN_SITE


def _signature(user_id: int, version: int) -> str:
    text = f"calendar:{int(user_id)}:{int(version)}".encode()
    return hmac.new(get_jwt_secret().encode(), text, hashlib.sha256).hexdigest()[:40]


def _version(user_id: int) -> int:
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT calendar_version FROM user_notification_settings WHERE user_id = ?"), (int(user_id),)
        ).fetchone()
    return int(row["calendar_version"] or 0) if row else 0


def _address(user_id: int, version: int) -> dict[str, str]:
    return {"url": f"{get_app_base_url()}/api/calendar/{int(user_id)}-{_signature(user_id, version)}.ics" if version > 0 else ""}


def read_address(user_id: int) -> dict[str, str]:
    return _address(user_id, _version(user_id))


def change_address(user_id: int, enabled: bool) -> dict[str, str]:
    """A new address each time; the previous one stops working. Turned off: the number stays, below zero."""
    version = abs(_version(user_id)) + 1
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO user_notification_settings (user_id, calendar_version) VALUES (?, ?)
                ON CONFLICT (user_id) DO UPDATE SET calendar_version = EXCLUDED.calendar_version
                """
            ),
            (int(user_id), version if enabled else -version),
        )
    return _address(user_id, version if enabled else 0)


def _reader(token: str) -> dict[str, Any]:
    number, _, signature = token.partition("-")
    user_id = int(number) if number.isdecimal() and len(number) < 10 else 0
    version = _version(user_id) if user_id else 0
    valid = hmac.compare_digest(signature.encode(), _signature(user_id, version).encode())
    user = get_user_by_id(user_id) if valid and version > 0 else None
    if not user or user["blocked_at"]:
        raise CompanyError("api.offer_not_found", status=404)
    return user


def _interviews(user: dict[str, Any]) -> list[dict[str, Any]]:
    company = user["account_type"] == "company"
    owner, owner_id = ("company_id", user.get("company_id")) if company else ("user_id", user["id"])
    since = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT i.*, a.offer_id, o.title, c.name AS company, u.full_name AS candidate
                FROM company_interviews i JOIN company_applications a ON a.id = i.application_id
                JOIN company_offers o ON o.id = a.offer_id JOIN companies c ON c.user_id = a.company_id
                JOIN users u ON u.id = a.user_id
                WHERE i.{owner} = ? AND i.status = 'accepted' AND i.starts_at > ? ORDER BY i.starts_at
                """
            ),
            (int(owner_id or 0), since),
        ).fetchall()
    found = [dict(row) for row in rows]
    return only_theirs(user, found, "offer_id") if company else found


def _text(value: str) -> str:
    for char, code in (("\\", "\\\\"), (";", "\\;"), (",", "\\,"), ("\r", ""), ("\n", "\\n")):
        value = value.replace(char, code)
    return value


def _fold(line: str) -> str:
    """75 bytes a line, as the format asks."""
    parts, part = [], ""
    for char in line:
        if len((part + char).encode()) > (73 if parts else 74):
            parts.append(part)
            part = ""
        part += char
    return "\r\n ".join([*parts, part])


def _event(uid: str, starts_at: str, minutes: int, updated: str, title: str, place: str, note: str) -> list[str]:
    start = datetime.fromisoformat(starts_at)
    day = "%Y%m%dT%H%M%SZ"
    stamp = datetime.fromisoformat(updated).astimezone(timezone.utc)
    return [
        "BEGIN:VEVENT", f"UID:{uid}@dowsonbost", f"DTSTAMP:{stamp:{day}}", f"DTSTART:{start:{day}}",
        f"DTEND:{start + timedelta(minutes=minutes):{day}}", f"SUMMARY:{_text(title)}",
        *([f"LOCATION:{_text(place)}"] if place else []), *([f"DESCRIPTION:{_text(note)}"] if note else []),
        "END:VEVENT",
    ]


def build(token: str) -> str:
    user = _reader(token)
    locale, base = str(user.get("preferred_language") or "fr"), get_app_base_url()
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//DowsonBost//FR", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        "X-WR-CALNAME:DowsonBost", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H",
    ]
    for row in _interviews(user):
        other = row["candidate"] if user["account_type"] == "company" else row["company"]
        in_site = row["mode"] == "video" and row["place"] == IN_SITE
        place = f"{base}/entretien/{row['application_id']}" if in_site else row["place"]
        title = t("calendar.interview", locale=locale, name=other, title=row["title"])
        lines += _event(
            f"entretien-{row['application_id']}", row["starts_at"], int(row["duration"]), row["updated_at"], title,
            place, row["note"],
        )
    from services.school_events import events_of_person
    from services.school_students import appointments_of

    for one in appointments_of(user):
        name = t("calendar.appointment", locale=locale, name=one["name"])
        lines += _event(one["uid"], one["starts_at"], 30, one["updated_at"], name, one["place"], "")
    for one in events_of_person(user):
        place = one["place"]
        lines += _event(
            f"rencontre-{one['id']}", one["starts_at"], int(one["duration"]), one["starts_at"], one["title"], place,
            one["school"],
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
