"""Only the students of a school join it: they confirm an address of the school.

The school gives the end of its addresses (« cfa-ateliers.fr »). A student whose account already uses such an
address has nothing more to do. The others type a code sent to it. Without one: ``services.school_requests``.
The address is never shown to the school nor kept: only its fingerprint is, so that it serves for one account.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from auth import EMAIL_PATTERN, _generate_reset_code, _hash_reset_token, _normalize_reset_code, _parse_iso_datetime
from config import get_jwt_secret
from constants import (
    EMAIL_CONFIRM_CODE_TTL_SECONDS,
    PASSWORD_RESET_CODE_MAX_ATTEMPTS,
    PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS,
)
from database import adapt_sql, connect
from i18n import t
from services.companies import CompanyError, now_iso

MAX_DOMAINS = 5
_DOMAIN = re.compile(r"(?=.{4,100}$)(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24}")
# Anybody can open an address there: they prove nothing.
_PUBLIC = re.compile(
    r"(?:gmail|googlemail|outlook|hotmail|live|msn|yahoo|ymail|rocketmail|icloud|me|mac|aol|gmx|mail|email|zoho|yandex"
    r"|proton|protonmail|pm|tutanota|tuta|web|libero|virgilio|orange|wanadoo|free|sfr|neuf|cegetel|club-internet"
    r"|laposte|bbox|numericable|aliceadsl|voila|skynet|telenet|bluewin|yopmail|mailinator|t-online|sapo)"
    r"\.(?:co\.)?[a-z]{2,4}"
)


def ensure_join_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS school_join_codes (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            digest TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            sent_at TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS school_students_email_idx ON school_students (email_key) WHERE email_key <> ''"
    )


def domain_of(email: str) -> str:
    return email.strip().lower().rpartition("@")[2]


def read_domains(text: str) -> list[str]:
    return [name for name in str(text or "").split(",") if name]


def suggested(email: str) -> str:
    """The end of the address of the school account, when it is its own."""
    domain = domain_of(email)
    return domain if _DOMAIN.fullmatch(domain) and not _PUBLIC.fullmatch(domain) else ""


def save_domains(school_id: int, domains: list[str]) -> list[str]:
    """« @cfa.fr » or a whole address are understood too. None: every student asks."""
    clean = list(dict.fromkeys(domain_of(value) for value in domains if value.strip()))
    if len(clean) > MAX_DOMAINS:
        raise CompanyError("school.error.domain_limit")
    for domain in clean:
        if not _DOMAIN.fullmatch(domain):
            raise CompanyError("school.error.domain")
        if _PUBLIC.fullmatch(domain):
            raise CompanyError("school.error.domain_public")
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE schools SET email_domains = ?, updated_at = ? WHERE user_id = ?"),
            (",".join(clean), now_iso(), int(school_id)),
        )
    return clean


def _key(email: str) -> str:
    return hmac.new(get_jwt_secret().encode(), f"school-email:{email}".encode(), hashlib.sha256).hexdigest()


def _digest(school_id: int, email: str, code: str) -> str:
    """One value for the school, the address and the code, so that none can be swapped."""
    return _hash_reset_token(f"{int(school_id)}:{email}:{_normalize_reset_code(code)}")


def _checked(conn: Any, user_id: int, email: str, domains: list[str]) -> str:
    """The address, once it is one of the school that no other account used."""
    if not domains:
        raise CompanyError("school.error.no_domain")
    email = email.strip().lower()
    if not EMAIL_PATTERN.match(email) or domain_of(email) not in domains:
        raise CompanyError("school.error.other_email", domains=", ".join(f"@{name}" for name in domains))
    used = conn.execute(
        adapt_sql("SELECT 1 FROM school_students WHERE email_key = ? AND user_id <> ?"), (_key(email), int(user_id))
    ).fetchone()
    if used:
        raise CompanyError("school.error.email_used")
    return email


def send_code(user: dict[str, Any], school: dict[str, Any], email: str) -> str:
    """``school``: number, name and domains, from its link. Returns the message to show."""
    from email_service import email_configured, send_school_code

    user_id, now = int(user["id"]), datetime.now(timezone.utc)
    with connect() as conn:
        email = _checked(conn, user_id, email, read_domains(school["email_domains"]))
        row = conn.execute(
            adapt_sql("SELECT sent_at FROM school_join_codes WHERE user_id = ?"), (user_id,)
        ).fetchone()
    if not email_configured():
        raise CompanyError("email.service_not_configured")
    waited = (now - _parse_iso_datetime(row["sent_at"])).total_seconds() if row else None
    if waited is not None and waited < PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS:
        raise CompanyError(
            "auth.reset.code_wait", seconds=max(1, int(PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS - waited))
        )
    code = _generate_reset_code()
    sent, detail = send_school_code(email, code, locale=user["preferred_language"])
    if not sent:
        raise CompanyError("auth.confirm.send_failed", error=detail)
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO school_join_codes (user_id, digest, expires_at, sent_at) VALUES (?, ?, ?, ?)
                ON CONFLICT (user_id) DO UPDATE SET digest = excluded.digest, expires_at = excluded.expires_at,
                    sent_at = excluded.sent_at, attempts = 0
                """
            ),
            (
                user_id,
                _digest(school["user_id"], email, code),
                (now + timedelta(seconds=EMAIL_CONFIRM_CODE_TTL_SECONDS)).isoformat(),
                now.isoformat(),
            ),
        )
    return t("auth.confirm.sent", email=email)


def owns_one(user: dict[str, Any], school: dict[str, Any]) -> bool:
    """The account itself uses an address of the school, confirmed when it was opened."""
    return domain_of(str(user["email"])) in read_domains(school["email_domains"])


def confirmed(user: dict[str, Any], school: dict[str, Any], email: str, code: str) -> str:
    """The fingerprint of the address of the school this student proved to have, or an error."""
    user_id, domains = int(user["id"]), read_domains(school["email_domains"])
    with connect() as conn:
        if owns_one(user, school):
            return _key(_checked(conn, user_id, str(user["email"]), domains))
        email = _checked(conn, user_id, email, domains)
        # Counted before looking at the code, so parallel guesses cannot slip through.
        counted = conn.execute(
            adapt_sql("UPDATE school_join_codes SET attempts = attempts + 1 WHERE user_id = ? AND attempts < ?"),
            (user_id, PASSWORD_RESET_CODE_MAX_ATTEMPTS),
        ).rowcount
        row = conn.execute(
            adapt_sql("SELECT digest, expires_at FROM school_join_codes WHERE user_id = ?"), (user_id,)
        ).fetchone()
    if not row or _parse_iso_datetime(row["expires_at"]) <= datetime.now(timezone.utc):
        raise CompanyError("auth.reset.code_expired")
    if not counted:
        raise CompanyError("auth.reset.code_locked")
    if not hmac.compare_digest(str(row["digest"]), _digest(school["user_id"], email, code)):
        raise CompanyError("auth.reset.code_invalid")
    return _key(email)
