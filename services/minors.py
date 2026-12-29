"""Age of the candidates, agreement of a parent, and what both change for the AI.

The site is open from 16. Under 18, the AI stays closed until a parent agrees, then only Mistral is used: its terms
accept minors with this agreement. An account without a date of birth is asked for it first, and nothing of it goes to
an AI in the meantime. Everything is worked out from the date at each call: at 18, the account changes by itself.

The parent answers from a link sent to their own address. The same link takes the agreement back.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect, database_backend
from i18n import get_locale, t
from observability import get_logger
from services.companies import CompanyError, now_iso, send_mail

logger = get_logger(__name__)

MIN_AGE = 16
ADULT_AGE = 18
MINOR_SERVICE = "mistral"
LINK_DAYS = 14
# Change it with the text read by the parent (ParentalConsentPage.tsx): it says what each one agreed to.
TEXT_VERSION = "2026-12"
# After the 18th birthday, the proof of the agreement is kept this long.
PROOF_YEARS = 1

OPEN, ASK_AGE, TOO_YOUNG, ASK_PARENT, WAITING, REFUSED, WITHDRAWN = (
    "open", "ask_age", "too_young", "ask_parent", "waiting", "refused", "withdrawn",
)
# An account that has not said its age. Only the tests that are not about the age change it (tests/conftest.py).
WITHOUT_DATE = ASK_AGE


class AiClosed(CompanyError):
    """No AI for this account, for now. The message is for the candidate."""

    def __init__(self, state: str) -> None:
        super().__init__(f"minor.closed.{state}", status=403)
        self.state = state


def ensure_consent_table(conn: Any) -> None:
    number = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS parental_consents (
            id {number},
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            parent_email TEXT NOT NULL,
            parent_name TEXT NOT NULL DEFAULT '',
            token_hash TEXT NOT NULL UNIQUE,
            language TEXT NOT NULL DEFAULT 'fr',
            text_version TEXT NOT NULL DEFAULT '',
            asked_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            granted_at TEXT NOT NULL DEFAULT '',
            ended_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS parental_consents_user_idx ON parental_consents (user_id, id)")


# --- Age -------------------------------------------------------------------------------------------------------------


def _today() -> date:
    return datetime.now(timezone.utc).date()


def age_on(born: date, day: date) -> int:
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def read_birth_date(value: str) -> date:
    """The date of birth typed by the candidate."""
    try:
        born = date.fromisoformat(str(value or "").strip())
    except ValueError:
        raise CompanyError("minor.error.date") from None
    if not 0 <= age_on(born, _today()) <= 110:
        raise CompanyError("minor.error.date")
    return born


def birth_date_to_register(value: str) -> str:
    """For a new account: refused under ``MIN_AGE``. Empty: asked after the sign-in."""
    if not str(value or "").strip():
        return ""
    born = read_birth_date(value)
    if age_on(born, _today()) < MIN_AGE:
        raise CompanyError("minor.error.too_young", age=MIN_AGE)
    return born.isoformat()


def _account(conn: Any, user_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        adapt_sql("SELECT id, account_type, birth_date, email, full_name, preferred_language FROM users WHERE id = ?"),
        (int(user_id),),
    ).fetchone()
    return dict(row) if row else None


def set_birth_date(user_id: int, value: str) -> None:
    """Said once by the candidate: afterwards only an administrator corrects it, or a minor would just grow up."""
    born = read_birth_date(value).isoformat()
    with connect() as conn:
        changed = conn.execute(
            adapt_sql("UPDATE users SET birth_date = ? WHERE id = ? AND birth_date = '' AND account_type = 'candidate'"),
            (born, int(user_id)),
        ).rowcount
    if not changed:
        raise CompanyError("minor.error.already_said", status=409)


def correct_birth_date(user_id: int, value: str) -> None:
    """By an administrator."""
    born = read_birth_date(value).isoformat()
    with connect() as conn:
        changed = conn.execute(
            adapt_sql("UPDATE users SET birth_date = ? WHERE id = ? AND account_type = 'candidate'"), (born, int(user_id))
        ).rowcount
    if not changed:
        raise CompanyError("auth.profile.not_found", status=404)


# --- What the account may use ----------------------------------------------------------------------------------------


def _last_request(conn: Any, user_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        adapt_sql("SELECT * FROM parental_consents WHERE user_id = ? ORDER BY id DESC LIMIT 1"), (int(user_id),)
    ).fetchone()
    return dict(row) if row else None


def _state_of_request(request: dict[str, Any] | None) -> str:
    if not request:
        return ASK_PARENT
    if request["ended_at"]:
        return WITHDRAWN if request["granted_at"] else REFUSED
    if request["granted_at"]:
        return OPEN
    return WAITING if request["expires_at"] > now_iso() else ASK_PARENT


def _read(user_id: int) -> tuple[str, bool, dict[str, Any] | None]:
    """State of the AI, whether the person is a minor, and the last request sent to a parent."""
    with connect() as conn:
        account = _account(conn, user_id)
        if not account or account["account_type"] != "candidate":
            return OPEN, False, None
        if not account["birth_date"]:
            return WITHOUT_DATE, False, None
        age = age_on(date.fromisoformat(account["birth_date"]), _today())
        if age >= ADULT_AGE:
            return OPEN, False, None
        if age < MIN_AGE:
            return TOO_YOUNG, True, None
        request = _last_request(conn, user_id)
    return _state_of_request(request), True, request


def ai_access(user_id: int) -> dict[str, Any]:
    """For the interface."""
    state, minor, request = _read(user_id)
    shown = request or {}
    return {
        "state": state,
        "minor": minor,
        "parent_email": shown.get("parent_email", ""),
        "asked_at": shown.get("asked_at", ""),
        "granted_at": shown.get("granted_at", ""),
    }


def is_adult(user_id: int) -> bool:
    """False too for a candidate who has not said their age. Companies and schools are run by adults."""
    with connect() as conn:
        account = _account(conn, user_id)
    if not account or account["account_type"] != "candidate":
        return True
    born = account["birth_date"]
    return bool(born) and age_on(date.fromisoformat(born), _today()) >= ADULT_AGE


def require_ai(user_id: int) -> None:
    """Before anything of this account goes to an AI."""
    state = _read(user_id)[0]
    if state != OPEN:
        raise AiClosed(state)


def ai_allowed(user_id: int) -> bool:
    return _read(user_id)[0] == OPEN


def service_for(user_id: int | None) -> str:
    """The only AI service this account may use, or "" for the one chosen by the administrator.

    Raises ``AiClosed`` when none may be used: the last guard, after ``require_ai``.
    """
    if user_id is None:
        return ""
    state, minor, _ = _read(user_id)
    if state != OPEN:
        raise AiClosed(state)
    return MINOR_SERVICE if minor else ""


# --- The parent ------------------------------------------------------------------------------------------------------


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _mailbox(email: str) -> str:
    """The same mailbox written otherwise: "me+parent@…", or dots at Gmail."""
    name, _, host = email.strip().lower().partition("@")
    name = name.partition("+")[0]
    if host in ("gmail.com", "googlemail.com"):
        name, host = name.replace(".", ""), "gmail.com"
    return f"{name}@{host}"


def ask_parent(user_id: int, parent_email: str) -> None:
    """Sends the link to the parent. The candidate never sees it: it proves that the parent reads this mailbox."""
    from email_service import email_configured

    parent_email = parent_email.strip().lower()
    state, minor, _ = _read(user_id)
    if state in (ASK_AGE, TOO_YOUNG):
        raise AiClosed(state)
    if not minor or state == OPEN:
        raise CompanyError("minor.error.not_needed", status=409)
    if not email_configured():
        raise CompanyError("email.service_not_configured")
    token, now = secrets.token_urlsafe(32), datetime.now(timezone.utc).replace(microsecond=0)
    language = get_locale()
    with connect() as conn:
        account = _account(conn, user_id) or {}
        if _mailbox(parent_email) == _mailbox(account["email"]):
            raise CompanyError("minor.error.own_email")
        conn.execute(
            adapt_sql(
                "INSERT INTO parental_consents (user_id, parent_email, token_hash, language, asked_at, expires_at)"
                " VALUES (?, ?, ?, ?, ?, ?)"
            ),
            (
                int(user_id), parent_email, _hash(token), language, now.isoformat(),
                (now + timedelta(days=LINK_DAYS)).isoformat(),
            ),
        )
    values = {"name": account["full_name"], "days": LINK_DAYS}
    if not send_mail(parent_email, "", language, "parent_ask", f"/accord-parental#{token}", values, invited=True):
        with connect() as conn:
            conn.execute(adapt_sql("DELETE FROM parental_consents WHERE token_hash = ?"), (_hash(token),))
        raise CompanyError("minor.error.mail", status=502)
    with connect() as conn:
        # Only now: a request that never left must not cancel the one the parent already has.
        conn.execute(
            adapt_sql(
                "DELETE FROM parental_consents WHERE user_id = ? AND token_hash <> ? AND granted_at = '' AND ended_at = ''"
            ),
            (int(user_id), _hash(token)),
        )


def _request_of(conn: Any, token: str) -> tuple[dict[str, Any], dict[str, Any], str]:
    row = conn.execute(adapt_sql("SELECT * FROM parental_consents WHERE token_hash = ?"), (_hash(token),)).fetchone()
    request = dict(row) if row else None
    account = _account(conn, request["user_id"]) if request else None
    if not request or not account:
        raise CompanyError("minor.error.link", status=404)
    newest = _last_request(conn, account["id"])
    state = _state_of_request(request)
    # Expired, or replaced by a more recent request: another parent may have answered since.
    if state == ASK_PARENT or (newest and newest["id"] != request["id"]):
        raise CompanyError("minor.error.link", status=404)
    if not account["birth_date"] or age_on(date.fromisoformat(account["birth_date"]), _today()) >= ADULT_AGE:
        raise CompanyError("minor.error.adult", status=410)
    return request, account, state


def read_request(token: str) -> dict[str, Any]:
    """What the page of the parent shows."""
    with connect() as conn:
        request, account, state = _request_of(conn, token)
    return {
        "child": account["full_name"],
        "state": "granted" if state == OPEN else state,
        "parent_name": request["parent_name"],
        "granted_at": request["granted_at"],
        **service_facts(),
    }


def service_facts() -> dict[str, bool]:
    """Mistral reuses what it receives unless this is turned off in its console. The site cannot check it: the owner
    confirms it in the administration space, and meanwhile the parent reads that a reuse is possible."""
    from services.ai_services import saved

    return {"ai_training": not saved()["mistral_no_training"]}


def answer_request(token: str, agree: bool, parent_name: str = "") -> dict[str, Any]:
    parent_name = " ".join(parent_name.replace("\x00", "").split())
    if agree and len(parent_name) < 2:
        raise CompanyError("auth.name.min")
    now = now_iso()
    with connect() as conn:
        request, account, state = _request_of(conn, token)
        # The answer already given, sent twice: nothing changes and nobody is written to again.
        done = state == OPEN if agree else state in (REFUSED, WITHDRAWN)
        if not done and agree:
            conn.execute(
                adapt_sql(
                    "UPDATE parental_consents SET granted_at = ?, ended_at = '', parent_name = ?, text_version = ? WHERE id = ?"
                ),
                (now, parent_name, TEXT_VERSION, request["id"]),
            )
        elif not done:
            conn.execute(adapt_sql("UPDATE parental_consents SET ended_at = ? WHERE id = ?"), (now, request["id"]))
    if not done:
        kind = "granted" if agree else "withdrawn" if state == OPEN else "refused"
        child_language = str(account["preferred_language"] or "fr")
        send_mail(account["email"], account["full_name"], child_language, f"parent_{kind}", "/", {})
        if kind != "refused":
            # Keeps the link at hand to take the agreement back, or give it again.
            send_mail(
                request["parent_email"], parent_name or request["parent_name"], request["language"], f"parent_{kind}_copy",
                f"/accord-parental#{token}", {"name": account["full_name"]}, invited=True,
            )
    return read_request(token)


# --- Data ------------------------------------------------------------------------------------------------------------


def data_of(user_id: int) -> dict[str, Any]:
    """For the export of personal data."""
    with connect() as conn:
        account = _account(conn, user_id) or {}
        rows = conn.execute(
            adapt_sql(
                "SELECT parent_email, parent_name, asked_at, granted_at, ended_at FROM parental_consents"
                " WHERE user_id = ? ORDER BY id"
            ),
            (int(user_id),),
        ).fetchall()
    return {"birth_date": account.get("birth_date", ""), "parental_consents": [dict(row) for row in rows]}


def purge_consents(conn: Any, now: datetime) -> int:
    """Requests without an answer, once their link is dead, and the proofs of people who are adults for a while."""
    grown = now.date().replace(day=1)
    grown = grown.replace(year=grown.year - ADULT_AGE - PROOF_YEARS)
    unanswered = conn.execute(
        adapt_sql("DELETE FROM parental_consents WHERE granted_at = '' AND ended_at = '' AND expires_at < ?"),
        (now.isoformat(),),
    ).rowcount
    old = conn.execute(
        adapt_sql(
            "DELETE FROM parental_consents WHERE user_id IN (SELECT id FROM users WHERE birth_date <> '' AND birth_date < ?)"
        ),
        (grown.isoformat(),),
    ).rowcount
    return int(unanswered) + int(old)
