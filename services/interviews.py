"""Interview of an applicant: the company proposes dates, the candidate picks one, both are reminded.

One interview per application; a new proposal replaces the previous one. Moments are kept in UTC,
with the time zone of the company, which the e-mails use.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from config import get_app_base_url
from database import adapt_sql, connect
from email_layout import Item
from email_service import email_configured
from i18n import t
from observability import get_logger
from persistence import init_persistence_tables
from services import companies, video_rooms
from services.companies import CompanyError, now_iso
from services.company_team import notify_team

logger = get_logger(__name__)

MODES = ("onsite", "video", "phone")
MAX_SLOTS = 3
MAX_DAYS_AHEAD = 365
MAX_PLACE = 300
MAX_NOTE = 1000
REMINDER_HOURS = 24
# Someone who has just agreed on a date does not need to hear about it again.
_QUIET_HOURS = 3

# Still shown after its start: the link of the video call is needed when someone is late.
_AGENDA_HOURS = 2
_AGENDA_LIMIT = 20
# How long the company is asked what comes next after an interview.
_OUTCOME_DAYS = 30

_OPEN = ("proposed", "accepted")
_SIDES = {"candidate": ("user_id", "/candidatures"), "company": ("company_id", "/offres/{offer_id}")}


def _moment(value: Any) -> datetime:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if moment.tzinfo is None:
            raise ValueError("no time zone")
        return moment.astimezone(timezone.utc).replace(second=0, microsecond=0)
    except (ValueError, OverflowError) as exc:
        raise CompanyError("company.error.interview_date") from exc


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(str(name))
    except Exception:  # noqa: BLE001 - unknown name, or one that is not a name at all
        return ZoneInfo("UTC")


def format_moment(iso: str, zone: str, locale: str) -> str:
    """"mardi 5 janvier 2027 à 10:00 (Europe/Paris)"."""
    place = _zone(zone)
    moment = datetime.fromisoformat(iso).astimezone(place)
    return t(
        "interview.date",
        locale=locale,
        weekday=t("interview.weekdays", locale=locale).split(",")[moment.weekday()],
        day=moment.day,
        month=t("interview.months", locale=locale).split(",")[moment.month - 1],
        year=moment.year,
        time=f"{moment:%H:%M}",
        zone=place.key.replace("_", " "),
    )


def _view(row: Any) -> dict[str, Any]:
    return {
        "status": row["status"],
        "slots": json.loads(row["slots_json"]),
        "starts_at": row["starts_at"],
        "duration": int(row["duration"]),
        "mode": row["mode"],
        "place": row["place"],
        "note": row["note"],
        "answer": row["answer"],
    }


def attach_interviews(owner: str, owner_id: int, applications: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds ``interview`` (or None) to the applications of one ``user_id`` or ``company_id``."""
    if owner not in ("user_id", "company_id"):
        raise ValueError(owner)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(f"SELECT * FROM company_interviews WHERE {owner} = ?"), (int(owner_id),)
        ).fetchall()
    found = {int(row["application_id"]): _view(row) for row in rows}
    return [{**application, "interview": found.get(int(application["id"]))} for application in applications]


def _over_between(now: datetime) -> tuple[str, str]:
    """An interview is over when it started before the first moment; it is forgotten before the second."""
    now = now.astimezone(timezone.utc).replace(microsecond=0)
    return (now - timedelta(hours=_AGENDA_HOURS)).isoformat(), (now - timedelta(days=_OUTCOME_DAYS)).isoformat()


def count_to_decide(company_id: int, now: datetime) -> int:
    """Interviews that took place, for candidates the company has not decided about."""
    since, oldest = _over_between(now)
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT COUNT(*) AS n
                FROM company_interviews i JOIN company_applications a ON a.id = i.application_id
                WHERE i.company_id = ? AND i.status = 'accepted' AND a.status = 'interview'
                    AND i.starts_at <= ? AND i.starts_at > ?
                """
            ),
            (int(company_id), since, oldest),
        ).fetchone()
    return int(row["n"])


def agenda(company_id: int) -> list[dict[str, Any]]:
    """For all the offers: interviews that are ``over`` and wait for a decision, those to come, then the
    candidates to whom new dates must be proposed."""
    since, oldest = _over_between(datetime.now(timezone.utc))
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT i.*, a.offer_id, o.title, u.full_name AS candidate
                FROM company_interviews i
                JOIN company_applications a ON a.id = i.application_id
                JOIN company_offers o ON o.id = a.offer_id
                JOIN users u ON u.id = a.user_id
                WHERE i.company_id = ? AND a.status NOT IN ('hired', 'rejected')
                    AND ((i.status = 'accepted' AND i.starts_at > ?)
                    OR (i.status = 'accepted' AND i.starts_at > ? AND a.status = 'interview')
                    OR i.status = 'declined')
                ORDER BY CASE WHEN i.status = 'accepted' THEN 0 ELSE 1 END, i.starts_at, i.application_id
                LIMIT ?
                """
            ),
            (int(company_id), since, oldest, _AGENDA_LIMIT),
        ).fetchall()
    return [
        {
            "id": int(row["application_id"]),
            "offer_id": int(row["offer_id"]),
            "title": row["title"],
            "candidate": row["candidate"],
            "over": row["status"] == "accepted" and row["starts_at"] <= since,
            "interview": _view(row),
        }
        for row in rows
    ]


def _load(owner: str, owner_id: int, application_id: int) -> dict[str, Any]:
    """The application, with its interview when there is one."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT a.id, a.user_id, a.company_id, a.offer_id, a.status AS application_status,
                    o.title, c.name AS company, u.full_name AS candidate, COALESCE(k.blocked, 0) AS blocked,
                    i.status, i.slots_json, i.starts_at, i.duration, i.mode, i.place, i.note, i.answer, i.timezone
                FROM company_applications a
                JOIN company_offers o ON o.id = a.offer_id
                JOIN companies c ON c.user_id = a.company_id
                JOIN users u ON u.id = a.user_id
                LEFT JOIN company_conversations k ON k.user_id = a.user_id AND k.company_id = a.company_id
                LEFT JOIN company_interviews i ON i.application_id = a.id
                WHERE a.id = ? AND a.{owner} = ?
                """
            ),
            (int(application_id), int(owner_id)),
        ).fetchone()
    if not row:
        raise CompanyError("company.error.application", status=404)
    return dict(row)


def propose(company_id: int, application_id: int, data: dict[str, Any]) -> dict[str, Any]:
    """New dates for an applicant. Their application moves to the interview step."""
    application = _load("company_id", company_id, application_id)
    if application["blocked"]:
        raise CompanyError("company.error.blocked", status=403)
    if application["application_status"] in ("hired", "rejected"):
        raise CompanyError("company.error.interview_closed")
    now = datetime.now(timezone.utc)
    slots = sorted({_moment(slot) for slot in data["slots"]})
    if not 1 <= len(slots) <= MAX_SLOTS or slots[0] <= now or slots[-1] > now + timedelta(days=MAX_DAYS_AHEAD):
        raise CompanyError("company.error.interview_date")
    mode = data["mode"]
    place = " ".join(str(data["place"]).replace("\x00", "").split())[:MAX_PLACE]
    if mode not in MODES or (mode == "onsite" and not place):
        raise CompanyError("company.error.interview_place")
    if mode == "video" and data.get("in_site"):
        if not video_rooms.available():
            raise CompanyError("company.error.no_video")
        place = video_rooms.IN_SITE
    elif mode == "video" and not place.lower().startswith(("https://", "http://")):
        raise CompanyError("company.error.interview_link")
    values = {
        "status": "proposed",
        "slots_json": json.dumps([slot.isoformat() for slot in slots]),
        "starts_at": None,
        "duration": int(data["duration"]),
        "mode": mode,
        "place": place,
        "note": str(data["note"]).replace("\x00", "").strip()[:MAX_NOTE],
        "answer": "",
        "timezone": _zone(data["timezone"]).key,
        "answered_at": None,
        "candidate_reminded_at": None,
        "company_reminded_at": None,
        "updated_at": now_iso(),
    }
    with connect() as conn:
        conn.execute(
            adapt_sql(
                f"""
                INSERT INTO company_interviews (application_id, user_id, company_id, {", ".join(values)})
                VALUES ({", ".join("?" for _ in range(len(values) + 3))})
                ON CONFLICT (application_id) DO UPDATE SET
                    {", ".join(f"{name} = EXCLUDED.{name}" for name in values)}
                """
            ),
            (int(application_id), application["user_id"], int(company_id), *values.values()),
        )
        conn.execute(
            adapt_sql("UPDATE company_applications SET status = 'interview', updated_at = ? WHERE id = ?"),
            (now_iso(), int(application_id)),
        )
    return _load("company_id", company_id, application_id)


def propose_several(
    company_id: int, offer_id: int, application_ids: list[int], data: dict[str, Any]
) -> list[dict[str, Any]]:
    """The same dates to several applicants of an offer.

    Skips those who already have dates, those already decided and those who blocked the company.
    """
    marks = ", ".join("?" for _ in application_ids)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT a.id FROM company_applications a
                LEFT JOIN company_interviews i ON i.application_id = a.id AND i.status IN ('proposed', 'accepted')
                WHERE a.company_id = ? AND a.offer_id = ? AND a.id IN ({marks})
                    AND a.status NOT IN ('hired', 'rejected') AND i.application_id IS NULL
                ORDER BY a.score DESC, a.id
                """
            ),
            (int(company_id), int(offer_id), *application_ids),
        ).fetchall()
    planned = []
    for row in rows:
        try:
            planned.append(propose(company_id, int(row["id"]), data))
        except CompanyError as exc:
            if exc.status != 403:  # blocked; anything else is a mistake in the dates or the place
                raise
    return planned


def answer(user_id: int, application_id: int, starts_at: str | None, message: str = "") -> dict[str, Any]:
    """The candidate picks one of the dates; None: no date suits them, or they can no longer come."""
    interview = _load("user_id", user_id, application_id)
    status, allowed, chosen = "declined", _OPEN, None
    if starts_at is not None:
        status, allowed = "accepted", ("proposed",)
        moment = _moment(starts_at)
        chosen = moment.isoformat()
        if moment <= datetime.now(timezone.utc):
            raise CompanyError("company.error.interview_changed")
    if interview["status"] not in allowed or (chosen and chosen not in json.loads(interview["slots_json"])):
        raise CompanyError("company.error.interview_changed")
    with connect() as conn:
        changed = conn.execute(
            adapt_sql(
                """
                UPDATE company_interviews SET status = ?, starts_at = ?, answer = ?, answered_at = ?, updated_at = ?
                WHERE application_id = ? AND status = ? AND slots_json = ?
                """
            ),
            (
                status, chosen, message.replace("\x00", "").strip()[:MAX_NOTE], now_iso(), now_iso(),
                int(application_id), interview["status"], interview["slots_json"],
            ),
        ).rowcount
        if not changed:  # the company proposed something else in the meantime
            raise CompanyError("company.error.interview_changed")
        conn.execute(
            adapt_sql("UPDATE company_applications SET updated_at = ? WHERE id = ?"), (now_iso(), int(application_id))
        )
    return _load("user_id", user_id, application_id)


def cancel(company_id: int, application_id: int) -> dict[str, Any]:
    interview = _load("company_id", company_id, application_id)
    if not close(application_id):
        raise CompanyError("company.error.interview_changed")
    return interview


def close(application_id: int) -> bool:
    """No interview any more, so no reminder either. False when none was planned.

    One that took place stays as it is.
    """
    marks = ", ".join("?" for _ in _OPEN)
    with connect() as conn:
        return bool(
            conn.execute(
                adapt_sql(
                    f"""
                    UPDATE company_interviews SET status = 'cancelled', updated_at = ?
                    WHERE application_id = ? AND status IN ({marks}) AND (starts_at IS NULL OR starts_at > ?)
                    """
                ),
                (now_iso(), int(application_id), *_OPEN, now_iso()),
            ).rowcount
        )


def agreed(user_id: int, application_id: int) -> dict[str, Any] | None:
    """The interview still to come that both sides agreed on."""
    interview = _load("user_id", user_id, application_id)
    return interview if interview["status"] == "accepted" and interview["starts_at"] > now_iso() else None


def _place(interview: dict[str, Any]) -> str:
    if interview["mode"] == "video" and interview["place"] == video_rooms.IN_SITE:
        return f"{get_app_base_url()}/entretien/{interview['id']}"
    return str(interview["place"])


def _details(interview: dict[str, Any], kind: str) -> Callable[[str], list[Item]]:
    """Dates and place, in the language of the person who reads the e-mail."""

    def items(locale: str) -> list[Item]:
        slots = [interview["starts_at"]] if interview["starts_at"] else json.loads(interview["slots_json"])
        if kind == "declined":
            return [Item(t("interview.answer", locale=locale), interview["answer"])] if interview["answer"] else []
        where = t(f"interview.mode.{interview['mode']}", locale=locale)
        lines = [
            Item(
                format_moment(slot, interview["timezone"], locale),
                " · ".join(
                    filter(
                        None,
                        (t("interview.minutes", locale=locale, count=interview["duration"]), where, _place(interview)),
                    )
                ),
            )
            for slot in slots
        ]
        if interview["note"] and kind in ("dates", "reminder"):
            lines.append(Item(t("interview.note", locale=locale), interview["note"]))
        if interview["answer"] and kind == "accepted":
            lines.append(Item(t("interview.answer", locale=locale), interview["answer"]))
        return lines

    return items


def tell(side: str, interview: dict[str, Any], kind: str) -> bool:
    """E-mail to one side about its interview. Never raises: run in background."""
    owner, path = _SIDES[side]
    # Every recruiter of the company hears about it.
    concerned = {"offers": {int(interview["offer_id"])}} if side == "company" else {}
    write = notify_team if side == "company" else companies.notify
    return write(
        interview[owner],
        f"interview_{kind}",
        path.format(offer_id=interview["offer_id"]),
        details=_details(interview, kind),
        **concerned,
        sender=interview["company" if side == "candidate" else "candidate"],
        title=interview["title"],
    )


def run_due_interview_reminders() -> dict[str, int]:
    """Both sides, once each, the day before. One failure never stops the others."""
    counts = {"sent": 0, "failed": 0}
    if not email_configured():
        logger.warning("Interview reminders skipped: no e-mail service configured")
        return counts
    init_persistence_tables()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    for side, (owner, _) in _SIDES.items():
        column = f"{side}_reminded_at"
        with connect() as conn:
            due = conn.execute(
                adapt_sql(
                    f"""
                    SELECT application_id, {owner} AS owner_id FROM company_interviews
                    WHERE status = 'accepted' AND {column} IS NULL
                        AND starts_at > ? AND starts_at <= ? AND answered_at <= ?
                    ORDER BY starts_at
                    """
                ),
                (
                    now.isoformat(),
                    (now + timedelta(hours=REMINDER_HOURS)).isoformat(),
                    (now - timedelta(hours=_QUIET_HOURS)).isoformat(),
                ),
            ).fetchall()
        for row in due:
            try:
                counts["sent" if _remind(side, owner, row, column) else "failed"] += 1
            except Exception:  # noqa: BLE001
                logger.exception("Interview reminder failed for application %s", row["application_id"])
                counts["failed"] += 1
    return counts


def _remind(side: str, owner: str, row: Any, column: str) -> bool:
    """Marked before sending: a stopped run must not write twice. Tried again when the e-mail did not leave."""
    mark = adapt_sql(f"UPDATE company_interviews SET {column} = ? WHERE application_id = ? AND status = 'accepted'")
    with connect() as conn:
        conn.execute(mark, (now_iso(), row["application_id"]))
    interview = _load(owner, row["owner_id"], row["application_id"])
    if interview["status"] != "accepted":
        raise CompanyError("company.error.interview_changed")  # cancelled since the list was read
    sent = tell(side, interview, "reminder")
    if not sent:
        with connect() as conn:
            conn.execute(mark, (None, row["application_id"]))
    return sent
