"""User authentication for DowsonBost — SQLite (local) or PostgreSQL (production)."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Iterator

import bcrypt

from config import get_jwt_secret, get_secret
from constants import (
    EMAIL_CONFIRM_CODE_TTL_SECONDS,
    PASSWORD_RESET_CODE_ALPHABET,
    PASSWORD_RESET_CODE_LENGTH,
    PASSWORD_RESET_CODE_MAX_ATTEMPTS,
    PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS,
    PASSWORD_RESET_CODE_TTL_SECONDS,
    PASSWORD_RESET_TOKEN_TTL_HOURS,
    PASSWORD_RESET_VERIFIED_TTL_SECONDS,
)
from currencies import clean_pay, known_currency
from database import adapt_sql, connect, database_backend, existing_columns, is_unique_violation, lock_schema_changes
from i18n import normalize_locale, t
from services.candidate_profile import clean_background, load_background, text_fields
from services.two_factor import TwoFactorError, check_code, is_enabled, user_account
from france_geo import (
    parse_admin_regions,
    parse_selected_cities,
    parse_selected_departments,
    profile_all_cities,
    resolve_selected_cities,
    serialize_admin_regions,
    serialize_selected_cities,
    serialize_selected_departments,
)
from job_filters import (
    CONTRACT_TYPES,
    EXPERIENCE_LEVELS,
    GEO_FILTER_MODES,
    SECTOR_OPTIONS,
    normalize_contract_type,
    normalize_geo_filter_mode,
    normalize_experience_level,
    normalize_job_max_age_days,
    normalize_salary_min,
    normalize_work_mode,
    parse_contracts,
    parse_target_sectors,
    serialize_target_sectors,
    wanted_contracts,
)
from world_geo import (
    COUNTRY_OPTIONS,
    merge_profile_geo,
    normalize_country_name,
    parse_geo_by_country,
    parse_selected_countries,
    profile_countries,
    profile_primary_country,
    serialize_geo_by_country,
    serialize_selected_countries,
    sync_france_legacy_fields,
    validate_profile_countries_geo,
)

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Of any country: letters in some.
POSTAL_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 -]{1,9}$")
MIN_PASSWORD_LENGTH = 8
# Of the four kinds: lower case, upper case, digits, signs (advice of the CNIL when attempts are limited).
MIN_PASSWORD_KINDS = 3
# The first ones tried by a thief, whatever is added at the end.
_COMMON_PASSWORDS = {
    "abc", "abcd", "abcdef", "admin", "administrateur", "administrator", "azerty", "azertyuiop", "bienvenue",
    "bonjour", "doudou", "dowsonbost", "football", "iloveyou", "jetaime", "loulou", "marseille", "motdepasse",
    "passw", "password", "qwerty", "qwertz", "soleil", "test", "welcome",
}

_USER_COLUMNS = [
    ("home_city", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("postal_code", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("region", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("contract_type", "TEXT NOT NULL DEFAULT 'CDI'", "TEXT NOT NULL DEFAULT 'CDI'"),
    ("search_radius_km", "INTEGER NOT NULL DEFAULT 20", "INTEGER NOT NULL DEFAULT 20"),
    ("geo_filter_mode", "TEXT NOT NULL DEFAULT 'departement'", "TEXT NOT NULL DEFAULT 'departement'"),
    ("experience_level", "TEXT NOT NULL DEFAULT 'confirme'", "TEXT NOT NULL DEFAULT 'confirme'"),
    ("target_sectors", "TEXT NOT NULL DEFAULT '[]'", "TEXT NOT NULL DEFAULT '[]'"),
    ("admin_region", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("department_code", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("department_name", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("country", "TEXT NOT NULL DEFAULT 'France'", "TEXT NOT NULL DEFAULT 'France'"),
    ("admin_regions", "TEXT NOT NULL DEFAULT '[]'", "TEXT NOT NULL DEFAULT '[]'"),
    ("selected_departments", "TEXT NOT NULL DEFAULT '[]'", "TEXT NOT NULL DEFAULT '[]'"),
    ("selected_cities", "TEXT NOT NULL DEFAULT '[]'", "TEXT NOT NULL DEFAULT '[]'"),
    ("all_cities", "INTEGER NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("selected_countries", "TEXT NOT NULL DEFAULT '[\"France\"]'", "TEXT NOT NULL DEFAULT '[\"France\"]'"),
    ("geo_by_country", "TEXT NOT NULL DEFAULT '{}'", "TEXT NOT NULL DEFAULT '{}'"),
    ("target_job_title", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("job_max_age_days", "INTEGER NOT NULL DEFAULT 7", "INTEGER NOT NULL DEFAULT 7"),
    ("preferred_language", "TEXT NOT NULL DEFAULT 'fr'", "TEXT NOT NULL DEFAULT 'fr'"),
    ("phone", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("is_admin", "INTEGER NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("last_login_at", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("work_mode", "TEXT NOT NULL DEFAULT 'tous'", "TEXT NOT NULL DEFAULT 'tous'"),
    # In euros per year. The next two: as the candidate wrote it, in another currency.
    ("salary_min", "INTEGER NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("pay_min", "INTEGER NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("pay_currency", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("skills_text", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("diplomas_text", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("experiences_text", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("daily_rate", "INTEGER NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("portfolio_url", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    # Accounts created before the confirmation step stay usable: default 1.
    ("email_verified", "INTEGER NOT NULL DEFAULT 1", "INTEGER NOT NULL DEFAULT 1"),
    ("confirm_code_hash", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("confirm_expires_at", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("confirm_sent_at", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("confirm_attempts", "INTEGER NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    # Address waiting for its code, see ``services.email_change`` ("" without one).
    ("new_email", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    # "candidate" or "company" (details in the ``companies`` table).
    ("account_type", "TEXT NOT NULL DEFAULT 'candidate'", "TEXT NOT NULL DEFAULT 'candidate'"),
    # Companies only find the candidates who said yes.
    ("visible_to_companies", "INTEGER NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    # Contracts accepted besides ``contract_type`` (JSON list).
    ("other_contracts", "TEXT NOT NULL DEFAULT '[]'", "TEXT NOT NULL DEFAULT '[]'"),
    # Said by the candidate: "" until then, or one of ``SEARCH_STATUSES``.
    ("search_status", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    # Google account linked to a candidate ("" without one).
    ("google_sub", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    # Detailed profile (see ``services.candidate_profile``), "" until it is saved once.
    ("background_json", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    # Look of the CVs and letters (``cv_layout.chosen_template``), "" for the usual one.
    ("cv_template", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("cv_color", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    # When the administrator blocked the account, "" otherwise (``services.reports``).
    ("blocked_at", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    # Last e-mail saying that the unused account will be deleted (``services.inactive_accounts``).
    ("inactive_warned_at", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    # "2009-05-31", "" until the candidate says it. Read by ``services.minors`` only: never sent to an AI.
    ("birth_date", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
]


# Looking for a job, has one but stays open to offers, not looking.
SEARCH_STATUSES = ("available", "open", "closed")


class EmailNotConfirmed(Exception):
    """Right password, but the address was never proven. The message is for the candidate."""


class AccountBlocked(Exception):
    """The person has proven who they are, but the administrator blocked the account."""

    # Not 403: the login page would ask for the code sent by e-mail.
    status = 401

    def __init__(self) -> None:
        contact = get_secret("PRIVACY_CONTACT_EMAIL")
        super().__init__(t("auth.blocked_contact", contact=contact) if contact else t("auth.blocked"))


def preserve_person_name(value: str) -> str:
    """Keep every capital and lowercase the user typed; only collapse spaces."""
    return " ".join((value or "").replace("\u00a0", " ").split())


def split_full_name(full_name: str) -> tuple[str, str]:
    """Split stored full name into first and last name."""
    normalized = preserve_person_name(full_name)
    if not normalized:
        return "", ""
    parts = normalized.split(" ", 1)
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], parts[1]


def join_full_name(first_name: str, last_name: str) -> str:
    """Combine first and last name for storage without changing case."""
    return preserve_person_name(f"{first_name} {last_name}")


@contextmanager
def _connect() -> Iterator[Any]:
    with connect() as conn:
        yield conn


def _create_users_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                home_city TEXT NOT NULL DEFAULT '',
                postal_code TEXT NOT NULL DEFAULT '',
                region TEXT NOT NULL DEFAULT '',
                contract_type TEXT NOT NULL DEFAULT 'CDI',
                search_radius_km INTEGER NOT NULL DEFAULT 20,
                geo_filter_mode TEXT NOT NULL DEFAULT 'departement',
                experience_level TEXT NOT NULL DEFAULT 'confirme',
                target_sectors TEXT NOT NULL DEFAULT '[]',
                admin_region TEXT NOT NULL DEFAULT '',
                department_code TEXT NOT NULL DEFAULT '',
                department_name TEXT NOT NULL DEFAULT '',
                country TEXT NOT NULL DEFAULT 'France',
                admin_regions TEXT NOT NULL DEFAULT '[]',
                selected_departments TEXT NOT NULL DEFAULT '[]',
                selected_cities TEXT NOT NULL DEFAULT '[]',
                all_cities INTEGER NOT NULL DEFAULT 0,
                target_job_title TEXT NOT NULL DEFAULT '',
                job_max_age_days INTEGER NOT NULL DEFAULT 7
            )
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS users_email_lower_idx
            ON users (LOWER(email))
            """
        )
        return

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            home_city TEXT NOT NULL DEFAULT '',
            postal_code TEXT NOT NULL DEFAULT '',
            region TEXT NOT NULL DEFAULT '',
            contract_type TEXT NOT NULL DEFAULT 'CDI',
            search_radius_km INTEGER NOT NULL DEFAULT 20,
            geo_filter_mode TEXT NOT NULL DEFAULT 'departement',
            experience_level TEXT NOT NULL DEFAULT 'confirme',
            target_sectors TEXT NOT NULL DEFAULT '[]',
            admin_region TEXT NOT NULL DEFAULT '',
            department_code TEXT NOT NULL DEFAULT '',
            department_name TEXT NOT NULL DEFAULT '',
            country TEXT NOT NULL DEFAULT 'France',
            admin_regions TEXT NOT NULL DEFAULT '[]',
            selected_departments TEXT NOT NULL DEFAULT '[]',
            selected_cities TEXT NOT NULL DEFAULT '[]',
            all_cities INTEGER NOT NULL DEFAULT 0,
            target_job_title TEXT NOT NULL DEFAULT '',
            job_max_age_days INTEGER NOT NULL DEFAULT 7
        )
        """
    )


def _migrate_users(conn: Any) -> None:
    """Add profile columns for job matching preferences."""
    cols = existing_columns(conn)
    for column, sqlite_type, postgres_type in _USER_COLUMNS:
        if column in cols:
            continue
        typedef = postgres_type if database_backend() == "postgres" else sqlite_type
        if database_backend() == "postgres":
            conn.execute(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {column} {typedef}")
        else:
            conn.execute(f"ALTER TABLE users ADD COLUMN {column} {typedef}")

    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_google_sub_idx ON users (google_sub) WHERE google_sub <> ''")
    _migrate_legacy_geo_to_multi(conn)
    _migrate_legacy_cities(conn)


def _migrate_legacy_cities(conn: Any) -> None:
    """Copy home_city into selected_cities when the list is empty."""
    rows = conn.execute(
        adapt_sql("SELECT id, home_city, selected_cities FROM users")
    ).fetchall()
    for row in rows:
        cities = parse_selected_cities(row["selected_cities"])
        if cities:
            continue
        home = (row["home_city"] or "").strip()
        if home:
            conn.execute(
                adapt_sql("UPDATE users SET selected_cities = ? WHERE id = ?"),
                (serialize_selected_cities([home]), row["id"]),
            )


def _migrate_legacy_geo_to_multi(conn: Any) -> None:
    """Copy single region/department into JSON lists when lists are empty."""
    rows = conn.execute(
        adapt_sql(
            """
            SELECT id, admin_region, region, department_code, department_name,
                   admin_regions, selected_departments
            FROM users
            """
        )
    ).fetchall()
    for row in rows:
        regions = parse_admin_regions(row["admin_regions"])
        departments = parse_selected_departments(row["selected_departments"])
        if regions and departments:
            continue

        legacy_region = (row["admin_region"] or row["region"] or "").strip()
        legacy_code = (row["department_code"] or "").strip().upper()
        legacy_name = (row["department_name"] or "").strip()

        if not regions and legacy_region:
            regions = [legacy_region]
        if not departments and legacy_code:
            departments = [
                {
                    "code": legacy_code,
                    "name": legacy_name,
                    "region": legacy_region or regions[0] if regions else "",
                }
            ]

        if regions or departments:
            conn.execute(
                adapt_sql(
                    """
                    UPDATE users
                    SET admin_regions = ?, selected_departments = ?
                    WHERE id = ?
                    """
                ),
                (
                    serialize_admin_regions(regions),
                    serialize_selected_departments(departments),
                    row["id"],
                ),
            )


_DB_SCHEMA_KEY: tuple[str, ...] = tuple(col[0] for col in _USER_COLUMNS)
_db_initialized_for: tuple[str, ...] | None = None


def _create_password_reset_tokens_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS password_reset_tokens (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS password_reset_tokens_user_idx
            ON password_reset_tokens (user_id)
            """
        )
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS password_reset_tokens_user_idx
        ON password_reset_tokens (user_id)
        """
    )


def _create_password_reset_codes_table(conn: Any) -> None:
    if database_backend() == "postgres":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS password_reset_codes (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                code_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                verified_at TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS password_reset_codes_user_idx
            ON password_reset_codes (user_id)
            """
        )
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS password_reset_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            code_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            verified_at TEXT,
            attempts INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS password_reset_codes_user_idx
        ON password_reset_codes (user_id)
        """
    )


def _hash_reset_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _issue_reset_token(conn: Any, user_id: int, ttl: timedelta) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    conn.execute(
        adapt_sql(
            """
            INSERT INTO password_reset_tokens (user_id, token_hash, expires_at, created_at)
            VALUES (?, ?, ?, ?)
            """
        ),
        (user_id, _hash_reset_token(token), (now + ttl).isoformat(), now.isoformat()),
    )
    return token


def create_password_reset_token(email: str) -> tuple[bool, str, str]:
    """Create a single-use password reset token for a registered e-mail."""
    email = email.strip().lower()
    if not EMAIL_PATTERN.match(email):
        return False, t("auth.email.invalid"), ""
    init_db()
    with _connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT id FROM users WHERE email = ?"),
            (email,),
        ).fetchone()
    if not row:
        return False, t("auth.reset.not_found"), ""

    with _connect() as conn:
        token = _issue_reset_token(
            conn, int(row["id"]), timedelta(hours=PASSWORD_RESET_TOKEN_TTL_HOURS)
        )
    return True, t("auth.reset.token_created"), token


def reset_password_with_token(token: str, new_password: str) -> tuple[bool, str]:
    """Reset password using a valid e-mail token."""
    token = token.strip()
    new_password = new_password.strip()
    valid_pw, pw_msg = _validate_password(new_password)
    if not valid_pw:
        return False, pw_msg
    if not token:
        return False, t("auth.reset.token_invalid")

    init_db()
    token_hash = _hash_reset_token(token)
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT id, user_id, expires_at, used_at
                FROM password_reset_tokens
                WHERE token_hash = ?
                """
            ),
            (token_hash,),
        ).fetchone()
        if not row:
            return False, t("auth.reset.token_invalid")
        if row["used_at"]:
            return False, t("auth.reset.token_used")
        if str(row["expires_at"]) < now:
            return False, t("auth.reset.token_expired")
        conn.execute(
            # The token was e-mailed, or given against an e-mailed code: the address is proven.
            adapt_sql("UPDATE users SET password_hash = ?, email_verified = 1 WHERE id = ?"),
            (_hash_password(new_password), int(row["user_id"])),
        )
        conn.execute(
            adapt_sql(
                "UPDATE password_reset_tokens SET used_at = ? WHERE user_id = ? AND used_at IS NULL"
            ),
            (now, int(row["user_id"])),
        )
    return True, t("auth.reset.success")


def request_password_reset_email(email: str) -> tuple[bool, str]:
    """Create a reset token and send the recovery link by e-mail when configured."""
    ok, message, token = create_password_reset_token(email)
    if not ok or not token:
        return ok, message

    from config import get_app_base_url
    from email_service import send_password_reset_email

    reset_url = f"{get_app_base_url()}/mot-de-passe-oublie?reset_token={token}"
    sent, send_msg = send_password_reset_email(email, reset_url)
    if sent:
        return True, t("auth.reset.email_sent")
    return True, message


def _parse_iso_datetime(value: str) -> datetime:
    raw = str(value or "").strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _generate_reset_code() -> str:
    return "".join(
        secrets.choice(PASSWORD_RESET_CODE_ALPHABET)
        for _ in range(PASSWORD_RESET_CODE_LENGTH)
    )


def _normalize_reset_code(code: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(code or "")).upper()


def reset_code_seconds_remaining(expires_at: str) -> int:
    """Seconds left before an issued reset code expires."""
    try:
        remaining = int(
            (_parse_iso_datetime(expires_at) - datetime.now(timezone.utc)).total_seconds()
        )
    except ValueError:
        return 0
    return max(0, remaining)


def _latest_reset_code_row(conn: Any, user_id: int):
    return conn.execute(
        adapt_sql(
            """
            SELECT id, code_hash, expires_at, used_at, verified_at, attempts, created_at
            FROM password_reset_codes
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 1
            """
        ),
        (user_id,),
    ).fetchone()


def request_password_reset_code(email: str, full_name: str) -> tuple[bool, str, str]:
    """Verify identity, e-mail an 8-character code that expires in two minutes."""
    email = email.strip().lower()
    full_name_norm = _normalize_name(full_name)
    if not EMAIL_PATTERN.match(email):
        return False, t("auth.email.invalid"), ""
    if len(full_name_norm) < 2:
        return False, t("auth.name.min"), ""

    from email_service import email_configured, send_password_reset_code_email

    if not email_configured():
        return False, t("email.service_not_configured"), ""

    init_db()
    with _connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT id, full_name FROM users WHERE email = ?"),
            (email,),
        ).fetchone()
    if not row:
        return False, t("auth.reset.not_found"), ""
    if _normalize_name(row["full_name"]) != full_name_norm:
        return False, t("auth.reset.name_mismatch"), ""

    user_id = int(row["id"])
    now = datetime.now(timezone.utc)
    with _connect() as conn:
        latest = _latest_reset_code_row(conn, user_id)
        if latest and not latest["used_at"]:
            created = _parse_iso_datetime(str(latest["created_at"]))
            expires = _parse_iso_datetime(str(latest["expires_at"]))
            wait = PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS - (now - created).total_seconds()
            if expires > now and wait > 0:
                return False, t("auth.reset.code_wait", seconds=max(1, int(wait))), ""
        conn.execute(
            adapt_sql(
                """
                UPDATE password_reset_codes
                SET used_at = ?
                WHERE user_id = ? AND used_at IS NULL
                """
            ),
            (now.isoformat(), user_id),
        )
        code = _normalize_reset_code(_generate_reset_code())
        expires = now + timedelta(seconds=PASSWORD_RESET_CODE_TTL_SECONDS)
        conn.execute(
            adapt_sql(
                """
                INSERT INTO password_reset_codes
                    (user_id, code_hash, expires_at, created_at, attempts)
                VALUES (?, ?, ?, ?, 0)
                """
            ),
            (
                user_id,
                _hash_reset_token(code),
                expires.isoformat(),
                now.isoformat(),
            ),
        )

    sent, send_msg = send_password_reset_code_email(email, code)
    if not sent:
        with _connect() as conn:
            conn.execute(
                adapt_sql(
                    """
                    UPDATE password_reset_codes
                    SET used_at = ?
                    WHERE user_id = ? AND used_at IS NULL
                    """
                ),
                (datetime.now(timezone.utc).isoformat(), user_id),
            )
        return False, send_msg or t("email.service_not_configured"), ""
    return True, t("auth.reset.code_sent"), expires.isoformat()


def verify_password_reset_code(email: str, code: str) -> tuple[bool, str, str | None]:
    """Exchange the e-mailed code, once, for the token that allows a new password."""
    email = email.strip().lower()
    normalized = _normalize_reset_code(code)
    if not EMAIL_PATTERN.match(email):
        return False, t("auth.email.invalid"), None
    if len(normalized) != PASSWORD_RESET_CODE_LENGTH:
        return False, t("auth.reset.code_invalid"), None

    init_db()
    now = datetime.now(timezone.utc)
    with _connect() as conn:
        user = conn.execute(
            adapt_sql("SELECT id FROM users WHERE email = ?"),
            (email,),
        ).fetchone()
        if not user:
            return False, t("auth.reset.code_invalid"), None
        row = _latest_reset_code_row(conn, int(user["id"]))
        if not row or row["used_at"]:
            return False, t("auth.reset.code_invalid"), None
        if _parse_iso_datetime(str(row["expires_at"])) <= now:
            return False, t("auth.reset.code_expired"), None
        attempts = int(row["attempts"] or 0)
        if attempts >= PASSWORD_RESET_CODE_MAX_ATTEMPTS:
            return False, t("auth.reset.code_locked"), None
        expected = str(row["code_hash"] or "")
        given = _hash_reset_token(normalized)
        if not hmac.compare_digest(expected, given):
            conn.execute(
                adapt_sql("UPDATE password_reset_codes SET attempts = ? WHERE id = ?"),
                (attempts + 1, int(row["id"])),
            )
            remaining = PASSWORD_RESET_CODE_MAX_ATTEMPTS - attempts - 1
            if remaining <= 0:
                return False, t("auth.reset.code_locked"), None
            return False, t("auth.reset.code_invalid"), None
        conn.execute(
            adapt_sql("UPDATE password_reset_codes SET verified_at = ?, used_at = ? WHERE id = ?"),
            (now.isoformat(), now.isoformat(), int(row["id"])),
        )
        token = _issue_reset_token(
            conn, int(user["id"]), timedelta(seconds=PASSWORD_RESET_VERIFIED_TTL_SECONDS)
        )
    return True, t("auth.reset.code_ok"), token


def _create_signup_echoes_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS signup_echoes (
            email TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            language TEXT NOT NULL,
            created_at TEXT NOT NULL,
            sent_at TEXT NOT NULL DEFAULT '',
            attempts INTEGER NOT NULL DEFAULT 0
        )
        """
    )


def account_exists(email: str) -> bool:
    """With an address already proven, or blocked: a new sign-up does not replace it."""
    init_db()
    with _connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT 1 FROM users WHERE LOWER(email) = ? AND (email_verified = 1 OR blocked_at <> '')"),
            (email.strip().lower(),),
        ).fetchone()
    return bool(row)


def remember_signup(email: str, password: str, language: str) -> bool:
    """Somebody signs up with the address of an existing account.

    The site answers as for a new account, up to the code: nobody learns who is registered. Only the owner
    of the mailbox is told, see ``_answer_echo``. False when no e-mail can be sent: the account is then named.
    """
    from email_service import email_configured

    if not email_configured():
        return False
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with _connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO signup_echoes (email, password_hash, language, created_at) VALUES (?, ?, ?, ?)
                ON CONFLICT (email) DO UPDATE SET password_hash = excluded.password_hash,
                    language = excluded.language, created_at = excluded.created_at, attempts = 0
                """
            ),
            (email.strip().lower(), _hash_password(password.strip()), language, now),
        )
    return True


def _answer_echo(email: str, password: str, code: str) -> str:
    """The words of ``_confirm_email`` for somebody who signed up with an address already taken, or ""."""
    now = datetime.now(timezone.utc)
    with _connect() as conn:
        row = conn.execute(adapt_sql("SELECT * FROM signup_echoes WHERE email = ?"), (email,)).fetchone()
        if not row or not _verify_password(password, str(row["password_hash"])):
            return ""
        locale = str(row["language"])
        waited = (now - _parse_iso_datetime(row["sent_at"])).total_seconds() if row["sent_at"] else None
        if _normalize_reset_code(code):
            if waited is None or waited >= EMAIL_CONFIRM_CODE_TTL_SECONDS:
                return t("auth.reset.code_expired", locale=locale)
            if int(row["attempts"]) >= PASSWORD_RESET_CODE_MAX_ATTEMPTS:
                return t("auth.reset.code_locked", locale=locale)
            conn.execute(adapt_sql("UPDATE signup_echoes SET attempts = attempts + 1 WHERE email = ?"), (email,))
            return t("auth.reset.code_invalid", locale=locale)
        if waited is None or waited >= PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS:
            from services.companies import send_mail

            send_mail(email, "", locale, "account_exists", "/mot-de-passe-oublie", {})
            conn.execute(
                adapt_sql("UPDATE signup_echoes SET sent_at = ?, attempts = 0 WHERE email = ?"), (now.isoformat(), email)
            )
    return t("auth.confirm.sent", locale=locale, email=email)


def _confirm_email(conn: Any, row: Any, code: str, locale: str) -> str:
    """Check the code typed at login, or e-mail one. Returns "" once the address is proven."""
    from email_service import send_email_confirmation_code

    user_id = int(row["id"])
    now = datetime.now(timezone.utc)
    code = _normalize_reset_code(code)
    live = bool(row["confirm_code_hash"]) and _parse_iso_datetime(row["confirm_expires_at"]) > now
    if code:
        if not live:
            return t("auth.reset.code_expired", locale=locale)
        if int(row["confirm_attempts"]) >= PASSWORD_RESET_CODE_MAX_ATTEMPTS:
            return t("auth.reset.code_locked", locale=locale)
        if hmac.compare_digest(str(row["confirm_code_hash"]), _hash_reset_token(code)):
            conn.execute(
                adapt_sql("UPDATE users SET email_verified = 1, confirm_code_hash = '' WHERE id = ?"),
                (user_id,),
            )
            return ""
        conn.execute(
            adapt_sql("UPDATE users SET confirm_attempts = confirm_attempts + 1 WHERE id = ?"),
            (user_id,),
        )
        return t("auth.reset.code_invalid", locale=locale)

    if live:
        waited = (now - _parse_iso_datetime(row["confirm_sent_at"])).total_seconds()
        wait = PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS - waited
        if wait > 0:
            return t("auth.confirm.sent", locale=locale, email=row["email"])
    new_code = _generate_reset_code()
    sent, detail = send_email_confirmation_code(str(row["email"]), new_code, locale=locale)
    if not sent:
        return t("auth.confirm.send_failed", locale=locale, error=detail)
    conn.execute(
        adapt_sql(
            """
            UPDATE users
            SET confirm_code_hash = ?, confirm_expires_at = ?, confirm_sent_at = ?, confirm_attempts = 0
            WHERE id = ?
            """
        ),
        (
            _hash_reset_token(new_code),
            (now + timedelta(seconds=EMAIL_CONFIRM_CODE_TTL_SECONDS)).isoformat(),
            now.isoformat(),
            user_id,
        ),
    )
    return t("auth.confirm.sent", locale=locale, email=row["email"])


def init_db() -> None:
    """Create users table if it does not exist (once per process / schema version)."""
    global _db_initialized_for
    if _db_initialized_for == _DB_SCHEMA_KEY:
        return
    with _connect() as conn:
        lock_schema_changes(conn)
        _create_users_table(conn)
        _migrate_users(conn)
        _create_password_reset_tokens_table(conn)
        _create_password_reset_codes_table(conn)
        _create_signup_echoes_table(conn)
    from persistence import init_persistence_tables

    init_persistence_tables()
    try:
        from migrations.runner import run_migrations

        run_migrations()
    except Exception:  # noqa: BLE001 — migrations optional on first boot
        pass
    _db_initialized_for = _DB_SCHEMA_KEY


def _bcrypt_input(password: str) -> bytes:
    """bcrypt reads 72 bytes at most. Since version 5, it raises an error for a longer password."""
    return password.encode("utf-8")[:72]


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(_bcrypt_input(password), bcrypt.gensalt()).decode("utf-8")


def _password_mark(password_hash: str) -> str:
    """Changes with the password. Sessions carry it, so a new password closes the ones opened before."""
    return hmac.new(get_jwt_secret().encode(), password_hash.encode(), hashlib.sha256).hexdigest()[:16]


def _verify_password(password: str, password_hash: str) -> bool:
    # Accounts opened with Google have no password.
    return bool(password_hash) and bcrypt.checkpw(_bcrypt_input(password), password_hash.encode("utf-8"))


def user_password_matches(user_id: int, password: str) -> bool:
    with _connect() as conn:
        row = conn.execute(adapt_sql("SELECT password_hash FROM users WHERE id = ?"), (user_id,)).fetchone()
    return bool(row) and _verify_password(password.strip(), row["password_hash"])


def _validate_password(password: str) -> tuple[bool, str]:
    """For a new password only: the older ones keep opening their account."""
    password = password.strip()
    kinds = {"a" if c.islower() else "A" if c.isupper() else "0" if c.isdigit() else "!" for c in password}
    if len(password) < MIN_PASSWORD_LENGTH or len(kinds) < MIN_PASSWORD_KINDS:
        return False, t("auth.password.min", min=MIN_PASSWORD_LENGTH, kinds=MIN_PASSWORD_KINDS)
    # "P@ssw0rd2026!" is "password".
    word = re.sub(r"[\W\d_]+$", "", password.lower()).translate(str.maketrans("@40315$", "aaoeiss"))
    if word in _COMMON_PASSWORDS:
        return False, t("auth.password.common")
    return True, ""


def _normalize_name(name: str) -> str:
    return " ".join(name.strip().split()).lower()


def _validate_profile_fields(
    home_city: str,
    postal_code: str,
    contract_type: str,
    geo_filter_mode: str,
    search_radius_km: int,
    experience_level: str = "",
    target_sectors: list[str] | None = None,
    admin_regions: list[str] | None = None,
    selected_departments: list[dict[str, str]] | None = None,
    selected_cities: list[str] | None = None,
    all_cities: bool = False,
    admin_region: str = "",
    department_code: str = "",
    target_job_title: str = "",
    selected_countries: list[str] | None = None,
    geo_by_country: dict[str, dict[str, Any]] | None = None,
) -> tuple[bool, str]:
    """Everything can be left empty: the search is only needed for an analysis
    (``job_filters.profile_ready_for_matching``). What is filled in must be right.
    """
    title = " ".join(target_job_title.strip().split())
    if title and len(title) < 2:
        return False, t("auth.validation.job_title")
    if home_city.strip() and len(home_city.strip()) < 2:
        return False, t("auth.validation.home_city")
    postal = postal_code.strip()
    if postal and not POSTAL_CODE_PATTERN.match(postal):
        return False, t("auth.validation.postal")

    countries = [
        normalize_country_name(c)
        for c in (selected_countries or ["France"])
        if str(c).strip()
    ]
    geo_map = geo_by_country or {}
    no_place = not (
        admin_regions or admin_region.strip() or selected_departments or department_code.strip()
        or selected_cities or home_city.strip() or all_cities
        or any(any(places.values()) for places in geo_map.values() if isinstance(places, dict))
    )
    if no_place:
        pass
    elif geo_map and countries:
        ok, msg = validate_profile_countries_geo(countries, geo_map)
        if not ok:
            return False, msg
    elif "France" in countries or not countries:
        regions = admin_regions or []
        if not regions and admin_region.strip():
            regions = [admin_region.strip()]
        if not regions:
            return False, t("auth.validation.region_fr")

        departments = selected_departments or []
        if not departments and department_code.strip():
            departments = [{"code": department_code.strip().upper(), "name": "", "region": regions[0]}]
        if not departments:
            return False, t("auth.validation.dept_fr")

        cities = selected_cities or []
        if not all_cities:
            if not cities:
                cities = resolve_selected_cities({"home_city": home_city, "selected_cities": []})
            if not cities:
                return False, t("auth.validation.city_fr")
    normalized_contract = normalize_contract_type(contract_type)
    if normalized_contract not in CONTRACT_TYPES:
        return False, t("auth.validation.contract")
    if normalize_geo_filter_mode(geo_filter_mode) not in GEO_FILTER_MODES:
        return False, t("auth.validation.geo_mode")
    level = normalize_experience_level(experience_level)
    if level and level not in EXPERIENCE_LEVELS:
        return False, t("auth.validation.experience")
    if target_sectors:
        invalid = [s for s in target_sectors if s not in SECTOR_OPTIONS]
        if invalid:
            return False, t("auth.validation.sectors", sectors=", ".join(invalid))
    return True, ""


_USER_SELECT_SQL = """
    id, full_name, email, created_at, home_city, postal_code, region,
    admin_region, department_code, department_name,
    contract_type, search_radius_km, geo_filter_mode,
    experience_level, target_sectors, country,
    admin_regions, selected_departments, selected_cities, all_cities,
    selected_countries, geo_by_country,
    target_job_title, job_max_age_days, preferred_language, phone,
    is_admin, last_login_at, work_mode, salary_min, pay_min, pay_currency, skills_text,
    diplomas_text, experiences_text, daily_rate, portfolio_url,
    account_type, visible_to_companies, background_json, cv_template, cv_color,
    other_contracts, search_status
"""

# How the person signs in: for one account at a time, not for lists of candidates.
_ACCOUNT_SELECT_SQL = f"""
    {_USER_SELECT_SQL}, password_hash, blocked_at,
    CASE WHEN password_hash = '' THEN 0 ELSE 1 END AS has_password,
    CASE WHEN google_sub = '' THEN 0 ELSE 1 END AS google_linked,
    (SELECT COUNT(*) FROM two_factor WHERE two_factor.user_id = users.id AND two_factor.enabled = 1) AS two_factor,
    (SELECT company_id FROM company_members WHERE company_members.user_id = users.id) AS member_of,
    (SELECT role FROM company_members WHERE company_members.user_id = users.id) AS member_role
"""


def _legacy_geo_from_lists(
    admin_regions: list[str],
    selected_departments: list[dict[str, str]],
) -> tuple[str, str, str]:
    admin_region = admin_regions[0] if admin_regions else ""
    if selected_departments:
        return (
            admin_region,
            selected_departments[0].get("code", ""),
            selected_departments[0].get("name", ""),
        )
    return admin_region, "", ""


def _row_has(row: Any, key: str) -> bool:
    try:
        return key in row.keys()
    except Exception:  # noqa: BLE001
        try:
            return key in row
        except Exception:  # noqa: BLE001
            return False


def _row_text(row: Any, key: str) -> str:
    if not _row_has(row, key):
        return ""
    value = row[key]
    return str(value or "").strip()


def _row_flag(row: Any, key: str) -> bool:
    if not _row_has(row, key):
        return False
    value = row[key]
    if isinstance(value, bool):
        return value
    try:
        return int(value or 0) == 1
    except (TypeError, ValueError):
        return bool(value)


def user_is_admin(user: dict[str, Any] | None) -> bool:
    """True only after a successful admin login against the configured admin accounts."""
    if not user:
        return False
    return bool(user.get("admin_authenticated"))


def _row_to_user(row: Any, include_created: bool = False) -> dict:
    admin_regions = parse_admin_regions(row["admin_regions"])
    selected_departments = parse_selected_departments(row["selected_departments"])
    legacy_region = row["admin_region"] or row["region"]
    if not admin_regions and legacy_region:
        admin_regions = [legacy_region]
    if not selected_departments and row["department_code"]:
        selected_departments = [
            {
                "code": row["department_code"],
                "name": row["department_name"],
                "region": admin_regions[0] if admin_regions else legacy_region,
            }
        ]

    admin_region, department_code, department_name = _legacy_geo_from_lists(
        admin_regions, selected_departments
    )
    selected_cities = parse_selected_cities(row["selected_cities"])
    all_cities = profile_all_cities({"all_cities": row["all_cities"]})
    if not selected_cities and not all_cities and row["home_city"]:
        selected_cities = [row["home_city"]]
    user = {
        "id": row["id"],
        "full_name": row["full_name"],
        "email": row["email"],
        "home_city": row["home_city"],
        "postal_code": row["postal_code"],
        "region": admin_region,
        "admin_region": admin_region,
        "admin_regions": admin_regions,
        "department_code": department_code,
        "department_name": department_name,
        "selected_departments": selected_departments,
        "selected_cities": selected_cities,
        "all_cities": all_cities,
        "country": row["country"] or "France",
        "contract_type": row["contract_type"],
        "contract_types": wanted_contracts(
            {"contract_type": row["contract_type"], "contract_types": parse_contracts(row["other_contracts"])}
        ),
        "search_status": row["search_status"],
        "search_radius_km": row["search_radius_km"],
        "geo_filter_mode": normalize_geo_filter_mode(row["geo_filter_mode"]),
        "experience_level": row["experience_level"],
        "target_sectors": parse_target_sectors(row["target_sectors"]),
        "target_job_title": (row["target_job_title"] or "").strip(),
        "job_max_age_days": normalize_job_max_age_days(
            row["job_max_age_days"] if "job_max_age_days" in row.keys() else 7
        ),
        "selected_countries": parse_selected_countries(
            row["selected_countries"] if "selected_countries" in row.keys() else None,
            fallback_country=row["country"] or "France",
        ),
        "geo_by_country": merge_profile_geo(
            {
                "country": row["country"] or "France",
                "selected_countries": row["selected_countries"]
                if "selected_countries" in row.keys()
                else None,
                "geo_by_country": row["geo_by_country"]
                if "geo_by_country" in row.keys()
                else {},
                "admin_regions": admin_regions,
                "selected_departments": selected_departments,
                "selected_cities": selected_cities,
                "all_cities": all_cities,
            }
        ),
        "preferred_language": normalize_locale(
            row["preferred_language"] if "preferred_language" in row.keys() else "fr"
        ),
        "phone": (row["phone"] or "").strip() if "phone" in row.keys() else "",
        "is_admin": _row_flag(row, "is_admin"),
        "last_login_at": _row_text(row, "last_login_at"),
        "work_mode": _row_text(row, "work_mode") or "tous",
        "salary_min": int(row["salary_min"] or 0) if _row_has(row, "salary_min") else 0,
        "pay_min": int(row["pay_min"] or 0) if _row_has(row, "pay_min") else 0,
        "pay_currency": _row_text(row, "pay_currency"),
        "skills_text": _row_text(row, "skills_text"),
        "diplomas_text": _row_text(row, "diplomas_text"),
        "experiences_text": _row_text(row, "experiences_text"),
        "daily_rate": int(row["daily_rate"] or 0) if _row_has(row, "daily_rate") else 0,
        "portfolio_url": _row_text(row, "portfolio_url"),
        "account_type": _row_text(row, "account_type") or "candidate",
        "visible_to_companies": _row_flag(row, "visible_to_companies"),
        "cv_template": _row_text(row, "cv_template"),
        "cv_color": _row_text(row, "cv_color"),
        "has_password": _row_flag(row, "has_password"),
        "google_linked": _row_flag(row, "google_linked"),
        "two_factor": _row_flag(row, "two_factor"),
        "blocked_at": _row_text(row, "blocked_at"),
    }
    user["background"] = load_background(_row_text(row, "background_json"), user)
    if _row_has(row, "password_hash"):
        user["password_mark"] = _password_mark(row["password_hash"])
    if user["account_type"] == "company" and _row_has(row, "member_of"):
        # Its own number for the account that created the company, see ``services.company_team``.
        user["company_id"] = int(row["member_of"] or user["id"])
        user["company_role"] = row["member_role"] or "owner"
    if user["account_type"] == "school" and _row_has(row, "member_of"):
        user["school_id"] = int(row["member_of"] or user["id"])
    if include_created:
        user["created_at"] = row["created_at"]
    return user


def get_user_by_id(user_id: int) -> dict | None:
    """Return user profile including job-matching preferences."""
    init_db()
    with _connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT {_ACCOUNT_SELECT_SQL}
                FROM users WHERE id = ?
                """
            ),
            (user_id,),
        ).fetchone()
    if not row:
        return None
    return _row_to_user(row, include_created=True)


def get_user_by_email(email: str) -> dict | None:
    """Return a registered candidate by e-mail, if any."""
    cleaned = (email or "").strip().lower()
    if not cleaned:
        return None
    init_db()
    with _connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT {_ACCOUNT_SELECT_SQL}
                FROM users WHERE LOWER(email) = LOWER(?)
                """
            ),
            (cleaned,),
        ).fetchone()
    if not row:
        return None
    return _row_to_user(row, include_created=True)


_BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")
_plaintext_admin_warned = False


def is_bcrypt_hash(value: str) -> bool:
    return str(value or "").startswith(_BCRYPT_PREFIXES)


def _passwords_match(provided: str, expected: str) -> bool:
    """Check an admin password against a bcrypt hash or, for older setups, plain text.

    Prefer storing ``ADMIN_PASSWORD`` as a bcrypt hash
    (``python scripts/hash_admin_password.py``) so the secret store never
    holds the real password.
    """
    global _plaintext_admin_warned
    left = provided.encode("utf-8")
    if is_bcrypt_hash(expected):
        try:
            return bcrypt.checkpw(_bcrypt_input(provided), expected.encode("utf-8"))
        except ValueError:
            return False
    if not _plaintext_admin_warned:
        _plaintext_admin_warned = True
        import logging

        logging.getLogger(__name__).warning(
            "Mot de passe administrateur stocké en clair dans les secrets. "
            "Remplacez-le par un hash bcrypt : python scripts/hash_admin_password.py"
        )
    # Compare fixed-length digests so the timing does not leak the password length.
    return hmac.compare_digest(
        hashlib.sha256(left).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


def admin_password_mark(email: str) -> str | None:
    """Like ``_password_mark``, for an administrator. None when the address is no longer one."""
    from config import get_admin_accounts

    # The same address can be set twice, with two passwords.
    passwords = [password for account, password in get_admin_accounts() if account == email]
    if passwords:
        return _password_mark("\n".join(passwords))
    from services.admin_team import password_mark

    return password_mark(email)


def authenticate_admin(email: str, password: str) -> tuple[bool, str, dict | None]:
    """Against ADMIN_EMAIL / ADMIN_PASSWORD, then the administrators that this owner invited."""
    email = (email or "").strip().lower()
    password = (password or "").strip()
    if not email or not password:
        return False, "E-mail et mot de passe requis.", None

    from config import get_admin_accounts

    accounts = get_admin_accounts()
    if not accounts:
        return (
            False,
            "Aucun administrateur configuré. Ajoutez ADMIN_EMAIL et ADMIN_PASSWORD dans le fichier `.env` du serveur.",
            None,
        )

    matched = False
    for account_email, account_password in accounts:
        if email == account_email and _passwords_match(password, account_password):
            matched = True
            break
    if not matched:
        from services.admin_team import sign_in

        if email in {account for account, _ in accounts} or not (member := sign_in(email, password)):
            return False, "E-mail ou mot de passe administrateur incorrect.", None
        # Never the number of a candidate account with the same address.
        return True, "Connexion administrateur réussie.", {
            "id": 0, "email": email, "full_name": member["full_name"] or "Administrateur",
            "is_admin": True, "admin_authenticated": True,
        }

    existing = get_user_by_email(email)
    profile = {
        "id": int(existing["id"]) if existing else 0,
        "email": email,
        "full_name": (existing.get("full_name") if existing else "") or "Administrateur",
        "is_admin": True,
        "admin_authenticated": True,
    }
    return True, "Connexion administrateur réussie.", profile


def register_user(
    full_name: str,
    email: str,
    password: str,
    home_city: str = "",
    postal_code: str = "",
    admin_regions: list[str] | None = None,
    selected_departments: list[dict[str, str]] | None = None,
    selected_cities: list[str] | None = None,
    all_cities: bool = False,
    admin_region: str = "",
    department_code: str = "",
    department_name: str = "",
    country: str = "France",
    contract_type: str = "CDI",
    geo_filter_mode: str = "departement",
    search_radius_km: int = 20,
    experience_level: str = "",
    target_sectors: list[str] | None = None,
    target_job_title: str = "",
    job_max_age_days: int = 7,
    selected_countries: list[str] | None = None,
    geo_by_country: dict[str, dict[str, Any]] | None = None,
    preferred_language: str = "fr",
    phone: str = "",
    skills_text: str = "",
    google_sub: str = "",
    birth_date: str = "",
) -> tuple[bool, str]:
    """Register a new user. Returns (success, message).

    With ``google_sub``, Google has proven the address and no password is needed.
    """
    full_name = preserve_person_name(full_name)
    email = email.strip().lower()
    password = password.strip()
    home_city = " ".join(home_city.strip().split())
    regions = [r.strip() for r in (admin_regions or []) if r.strip()]
    if not regions and admin_region.strip():
        regions = [" ".join(admin_region.strip().split())]
    departments = selected_departments or []
    if not departments and department_code.strip():
        departments = [
            {
                "code": department_code.strip().upper(),
                "name": " ".join(department_name.strip().split()),
                "region": regions[0] if regions else "",
            }
        ]
    admin_region, department_code, department_name = _legacy_geo_from_lists(
        regions, departments
    )
    cities = [c.strip() for c in (selected_cities or []) if c.strip()]
    if not all_cities and not cities and home_city:
        cities = [home_city]
    if all_cities:
        cities = []
    countries = [
        normalize_country_name(c)
        for c in (selected_countries or [country.strip() or "France"])
        if str(c).strip()
    ]
    geo_map = dict(geo_by_country or {})
    if "France" in countries:
        from world_geo import france_geo_from_profile

        geo_map["France"] = france_geo_from_profile(
            {
                "admin_regions": regions,
                "selected_departments": departments,
                "selected_cities": cities,
                "all_cities": all_cities,
            }
        )
    country = countries[0] if countries else "France"
    contract_type = normalize_contract_type(contract_type)
    geo_filter_mode = normalize_geo_filter_mode(geo_filter_mode)
    experience_level = normalize_experience_level(experience_level)
    sectors = target_sectors or []
    job_title = " ".join(target_job_title.strip().split())
    publication_days = normalize_job_max_age_days(job_max_age_days)
    language = normalize_locale(preferred_language)
    phone_clean = " ".join(phone.strip().split())

    if len(full_name) < 2:
        return False, t("auth.name.min")
    if not EMAIL_PATTERN.match(email):
        return False, t("auth.email.invalid")

    from services.companies import CompanyError
    from services.minors import birth_date_to_register

    try:
        born = birth_date_to_register(birth_date)
    except CompanyError as exc:
        return False, str(exc)

    if not google_sub:
        valid_pw, pw_msg = _validate_password(password)
        if not valid_pw:
            return False, pw_msg

    valid_profile, profile_msg = _validate_profile_fields(
        home_city,
        postal_code,
        contract_type,
        geo_filter_mode,
        search_radius_km,
        experience_level,
        sectors,
        admin_regions=regions,
        selected_departments=departments,
        selected_cities=cities,
        all_cities=all_cities,
        target_job_title=job_title,
        selected_countries=countries,
        geo_by_country=geo_map,
    )
    if not valid_profile:
        return False, profile_msg

    from email_service import email_configured

    # Without an e-mail service no code can be sent: the account opens directly.
    confirm_needed = email_configured() and not google_sub
    init_db()
    try:
        with _connect() as conn:
            pending = conn.execute(
                adapt_sql("SELECT id FROM users WHERE LOWER(email) = ? AND email_verified = 0 AND blocked_at = ''"),
                (email,),
            ).fetchone()
            if pending:
                # Never confirmed: whoever registers again starts from scratch, so an
                # address cannot be held by someone who does not own it.
                from persistence import release_user_identity

                release_user_identity(conn, int(pending["id"]), email)
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO users (
                        full_name, email, password_hash, created_at,
                        home_city, postal_code, region, admin_region,
                        department_code, department_name, contract_type,
                        search_radius_km, geo_filter_mode, experience_level, target_sectors,
                        country, admin_regions, selected_departments, selected_cities, all_cities,
                        selected_countries, geo_by_country,
                        target_job_title, job_max_age_days, preferred_language, phone,
                        skills_text, email_verified, google_sub, birth_date
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """
                ),
                (
                    full_name,
                    email,
                    "" if google_sub else _hash_password(password),
                    datetime.now(timezone.utc).isoformat(),
                    home_city,
                    postal_code.strip(),
                    admin_region,
                    admin_region,
                    department_code,
                    department_name,
                    contract_type,
                    search_radius_km,
                    geo_filter_mode,
                    experience_level,
                    serialize_target_sectors(sectors),
                    country,
                    serialize_admin_regions(regions),
                    serialize_selected_departments(departments),
                    serialize_selected_cities(cities),
                    1 if all_cities else 0,
                    serialize_selected_countries(countries),
                    serialize_geo_by_country(geo_map),
                    job_title,
                    publication_days,
                    language,
                    phone_clean,
                    " ".join(skills_text.split()),
                    0 if confirm_needed else 1,
                    google_sub,
                    born,
                ),
            )
    except Exception as exc:  # noqa: BLE001
        if is_unique_violation(exc):
            if not google_sub and remember_signup(email, password, language):
                return True, t("auth.register.confirm_needed", locale=language)
            return False, t("auth.register.email_exists")
        raise

    try:
        from services.admin_events import record_user_registered

        record_user_registered(email=email, full_name=full_name)
    except Exception:  # noqa: BLE001
        pass
    if confirm_needed:
        return True, t("auth.register.confirm_needed", locale=language)
    return True, t("auth.register.success", locale=language)


def _login_failed(email: str, reason: str) -> None:
    try:
        from services.admin_events import record_user_login_failed

        record_user_login_failed(email=email, reason=reason)
    except Exception:  # noqa: BLE001
        pass


def require_code(account: str, otp: str, email: str) -> bool:
    """Second step of a login, after the password. False when the account does not use it."""
    if not is_enabled(account):
        return False
    if not otp.strip():
        raise TwoFactorError("two_factor.code_needed", status=428)
    try:
        check_code(account, otp)
    except TwoFactorError:
        _login_failed(email, "Code de double authentification refusé")
        raise
    return True


@lru_cache(maxsize=1)
def _no_account_hash() -> str:
    return _hash_password(secrets.token_hex(16))


def _login_refused() -> str:
    """The same words with or without an account: nobody learns who is registered."""
    from services.google_sign_in import google_configured

    return t("auth.login.invalid_google" if google_configured() else "auth.login.invalid")


def authenticate_user(
    email: str, password: str, code: str = "", otp: str = ""
) -> tuple[bool, str, dict | None]:
    """Authenticate user. Returns (success, message, user_dict).

    A new account must also give the ``code`` e-mailed to it, otherwise
    ``EmailNotConfirmed`` is raised (and the code sent when it is missing).
    A blocked account raises ``AccountBlocked``, only once the password is right.
    With two-factor authentication, ``TwoFactorError`` is raised unless ``otp`` is right.
    """
    email = email.strip().lower()
    password = password.strip()

    if not email or not password:
        return False, t("auth.login.required"), None

    init_db()
    with _connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT email_verified, confirm_code_hash, confirm_expires_at,
                    confirm_sent_at, confirm_attempts, {_ACCOUNT_SELECT_SQL}
                FROM users WHERE LOWER(email) = LOWER(?)
                """
            ),
            (email,),
        ).fetchone()

    # As long without an account, or with one opened by Google.
    known_hash = str(row["password_hash"]) if row else ""
    matches = _verify_password(password, known_hash or _no_account_hash()) and bool(known_hash)
    if not row:
        _login_failed(email, "E-mail inconnu")
        return False, _login_refused(), None
    if not matches:
        _login_failed(email, "Mot de passe incorrect")
        if answer := _answer_echo(email, password, code):
            raise EmailNotConfirmed(answer)
        return False, _login_refused(), None

    if row["blocked_at"]:
        raise AccountBlocked
    if not int(row["email_verified"]):
        with _connect() as conn:
            problem = _confirm_email(conn, row, code, str(row["preferred_language"] or "fr"))
        if problem:
            raise EmailNotConfirmed(problem)
    if _row_flag(row, "two_factor"):
        require_code(user_account(row["id"]), otp, email)
    return True, t("auth.login.success"), open_session(int(row["id"]))


def open_session(user_id: int) -> dict:
    """Note the login of a person who has proven who they are, and return their profile."""
    user = get_user_by_id(user_id)
    if not user:
        raise LookupError(f"user {user_id} not found")
    if user["blocked_at"]:
        raise AccountBlocked
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with _connect() as conn:
        conn.execute(
            adapt_sql("UPDATE users SET last_login_at = ? WHERE id = ?"),
            (now, user["id"]),
        )
    user["last_login_at"] = now
    user["is_admin"] = False
    user["admin_authenticated"] = False
    try:
        from services.admin_events import record_user_login

        record_user_login(
            user_id=int(user["id"]),
            email=str(user.get("email") or ""),
            full_name=str(user.get("full_name") or ""),
        )
    except Exception:  # noqa: BLE001
        pass
    return user


def set_account_blocked(user_id: int, blocked: bool) -> bool:
    """Open or close an account without deleting anything. False when nothing changed.

    A blocked candidate cannot sign in, gets no search or alert, and is not shown to companies.
    """
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat() if blocked else ""
    init_db()
    with _connect() as conn:
        changed = conn.execute(
            adapt_sql(f"UPDATE users SET blocked_at = ? WHERE id = ? AND blocked_at {'=' if blocked else '<>'} ''"),
            (now, int(user_id)),
        ).rowcount
        if changed and blocked:
            conn.execute(
                adapt_sql("DELETE FROM analysis_jobs WHERE user_id = ? AND status = 'queued'"), (int(user_id),)
            )
    return bool(changed)


def find_google_account(google_sub: str, email: str) -> dict | None:
    """Account linked to this Google account, otherwise the one holding this proven address."""
    init_db()
    with _connect() as conn:
        for condition, value in (("google_sub = ?", google_sub), ("LOWER(email) = ? AND email_verified = 1", email)):
            row = conn.execute(
                adapt_sql(f"SELECT id, account_type, google_sub FROM users WHERE {condition}"), (value,)
            ).fetchone()
            if row:
                return dict(row)
    return None


def link_google_account(user_id: int, google_sub: str) -> None:
    with _connect() as conn:
        conn.execute(adapt_sql("UPDATE users SET google_sub = ? WHERE id = ?"), (google_sub, user_id))


def _save_background(conn: Any, user_id: int, background: dict[str, Any]) -> None:
    clean = clean_background(background)
    texts = text_fields(clean)
    assignments = ", ".join(f"{name} = ?" for name in texts)
    conn.execute(
        adapt_sql(f"UPDATE users SET background_json = ?, {assignments} WHERE id = ?"),
        (json.dumps(clean, ensure_ascii=False), *texts.values(), user_id),
    )


def update_user_profile(
    user_id: int,
    full_name: str,
    home_city: str,
    postal_code: str,
    admin_regions: list[str],
    selected_departments: list[dict[str, str]],
    selected_cities: list[str],
    all_cities: bool,
    country: str,
    contract_type: str,
    geo_filter_mode: str,
    search_radius_km: int,
    experience_level: str = "",
    target_sectors: list[str] | None = None,
    target_job_title: str = "",
    job_max_age_days: int = 7,
    selected_countries: list[str] | None = None,
    geo_by_country: dict[str, dict[str, Any]] | None = None,
    phone: str | None = None,
    work_mode: str = "tous",
    salary_min: int = 0,
    daily_rate: int = 0,
    background: dict[str, Any] | None = None,
    contract_types: list[str] | None = None,
    pay_min: int = 0,
    pay_currency: str = "",
) -> tuple[bool, str, dict | None]:
    """Update user profile and job-matching preferences. Without ``background``, the detailed profile stays.

    ``contract_types``: every contract accepted. Without it, ``contract_type`` alone.
    """
    full_name = preserve_person_name(full_name)
    phone_clean = " ".join(phone.strip().split()) if phone is not None else None
    home_city = " ".join(home_city.strip().split())
    regions = [r.strip() for r in (admin_regions or []) if r.strip()]
    departments = selected_departments or []
    admin_region, department_code, department_name = _legacy_geo_from_lists(
        regions, departments
    )
    cities = [c.strip() for c in (selected_cities or []) if c.strip()]
    if not all_cities and not cities and home_city:
        cities = [home_city]
    if all_cities:
        cities = []
    countries = [
        normalize_country_name(c)
        for c in (selected_countries or [country.strip() or "France"])
        if str(c).strip()
    ]
    geo_map = dict(geo_by_country or {})
    if "France" in countries:
        from world_geo import france_geo_from_profile

        geo_map["France"] = france_geo_from_profile(
            {
                "admin_regions": regions,
                "selected_departments": departments,
                "selected_cities": cities,
                "all_cities": all_cities,
            }
        )
    country = countries[0] if countries else "France"
    contracts = wanted_contracts({"contract_types": contract_types or [contract_type]})
    contract_type = contracts[0]
    geo_filter_mode = normalize_geo_filter_mode(geo_filter_mode)
    experience_level = normalize_experience_level(experience_level)
    sectors = target_sectors or []
    job_title = " ".join(target_job_title.strip().split())
    publication_days = normalize_job_max_age_days(job_max_age_days)

    if len(full_name) < 2:
        return False, t("auth.name.min"), None

    if any(name not in CONTRACT_TYPES for name in contracts):
        return False, t("auth.validation.contract"), None

    valid_profile, profile_msg = _validate_profile_fields(
        home_city,
        postal_code,
        contract_type,
        geo_filter_mode,
        search_radius_km,
        experience_level,
        sectors,
        admin_regions=regions,
        selected_departments=departments,
        selected_cities=cities,
        all_cities=all_cities,
        target_job_title=job_title,
        selected_countries=countries,
        geo_by_country=geo_map,
    )
    if not valid_profile:
        return False, profile_msg, None

    init_db()
    with _connect() as conn:
        if phone_clean is not None:
            sql = """
                UPDATE users
                SET full_name = ?, home_city = ?, postal_code = ?, region = ?,
                    admin_region = ?, department_code = ?, department_name = ?,
                    contract_type = ?, search_radius_km = ?, geo_filter_mode = ?,
                    experience_level = ?, target_sectors = ?, country = ?,
                    admin_regions = ?, selected_departments = ?, selected_cities = ?,
                    all_cities = ?, selected_countries = ?, geo_by_country = ?,
                    target_job_title = ?, job_max_age_days = ?, phone = ?
                WHERE id = ?
                """
            params = (
                full_name,
                home_city,
                postal_code.strip(),
                admin_region,
                admin_region,
                department_code,
                department_name,
                contract_type,
                search_radius_km,
                geo_filter_mode,
                experience_level,
                serialize_target_sectors(sectors),
                country,
                serialize_admin_regions(regions),
                serialize_selected_departments(departments),
                serialize_selected_cities(cities),
                1 if all_cities else 0,
                serialize_selected_countries(countries),
                serialize_geo_by_country(geo_map),
                job_title,
                publication_days,
                phone_clean,
                user_id,
            )
        else:
            sql = """
                UPDATE users
                SET full_name = ?, home_city = ?, postal_code = ?, region = ?,
                    admin_region = ?, department_code = ?, department_name = ?,
                    contract_type = ?, search_radius_km = ?, geo_filter_mode = ?,
                    experience_level = ?, target_sectors = ?, country = ?,
                    admin_regions = ?, selected_departments = ?, selected_cities = ?,
                    all_cities = ?, selected_countries = ?, geo_by_country = ?,
                    target_job_title = ?, job_max_age_days = ?
                WHERE id = ?
                """
            params = (
                full_name,
                home_city,
                postal_code.strip(),
                admin_region,
                admin_region,
                department_code,
                department_name,
                contract_type,
                search_radius_km,
                geo_filter_mode,
                experience_level,
                serialize_target_sectors(sectors),
                country,
                serialize_admin_regions(regions),
                serialize_selected_departments(departments),
                serialize_selected_cities(cities),
                1 if all_cities else 0,
                serialize_selected_countries(countries),
                serialize_geo_by_country(geo_map),
                job_title,
                publication_days,
                user_id,
            )
        cursor = conn.execute(
            adapt_sql(sql),
            params,
        )
        if cursor.rowcount == 0:
            return False, t("auth.profile.not_found"), None

        currency = known_currency(pay_currency)
        pay_min, in_euros = clean_pay(pay_min, currency)
        conn.execute(
            adapt_sql(
                """
                UPDATE users
                SET work_mode = ?, salary_min = ?, pay_min = ?, pay_currency = ?, daily_rate = ?, other_contracts = ?
                WHERE id = ?
                """
            ),
            (
                normalize_work_mode(work_mode),
                normalize_salary_min(in_euros if currency not in ("", "EUR") else salary_min),
                pay_min,
                currency,
                max(0, min(5000, int(daily_rate or 0))),
                json.dumps(contracts[1:], ensure_ascii=False),
                user_id,
            ),
        )
        if background is not None:
            _save_background(conn, user_id, background)

        row = conn.execute(
            adapt_sql(
                f"""
                SELECT {_ACCOUNT_SELECT_SQL}
                FROM users WHERE id = ?
                """
            ),
            (user_id,),
        ).fetchone()

    updated = _row_to_user(row, include_created=True)
    try:
        from services.admin_events import record_profile_update

        record_profile_update(
            user_id=int(user_id),
            email=str(updated.get("email") or ""),
            full_name=str(updated.get("full_name") or full_name),
        )
    except Exception:  # noqa: BLE001
        pass
    return True, t("auth.profile.updated"), updated


def change_password(
    user_id: int,
    current_password: str,
    new_password: str,
) -> tuple[bool, str]:
    """Change password for a logged-in user."""
    current_password = current_password.strip()
    new_password = new_password.strip()

    valid_pw, pw_msg = _validate_password(new_password)
    if not valid_pw:
        return False, pw_msg
    if current_password == new_password:
        return False, t("auth.password.same")

    init_db()
    with _connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT password_hash FROM users WHERE id = ?"),
            (user_id,),
        ).fetchone()

    if not row:
        return False, t("auth.profile.not_found")
    if not _verify_password(current_password, row["password_hash"]):
        return False, t("auth.password.current_wrong")

    with _connect() as conn:
        conn.execute(
            adapt_sql("UPDATE users SET password_hash = ? WHERE id = ?"),
            (_hash_password(new_password), user_id),
        )

    return True, t("auth.password.changed")


def reset_password(email: str, full_name: str, new_password: str) -> tuple[bool, str]:
    """Legacy helper — password changes now require the e-mailed 8-character code."""
    return False, t("auth.reset.code_required")


def delete_user_account(user_id: int) -> tuple[bool, str]:
    """Permanently delete a user and every associated record.

    After success the same e-mail (and other profile details) can be used to
    create a new account and log in again.
    """
    init_db()
    from persistence import init_persistence_tables, release_user_identity

    init_persistence_tables()
    with _connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT id, email FROM users WHERE id = ?"),
            (user_id,),
        ).fetchone()
        if not row:
            return False, t("auth.profile.not_found")

        email = str(row["email"] or "")
        try:
            release_user_identity(conn, user_id, email)
            leftover = conn.execute(
                adapt_sql(
                    """
                    SELECT id FROM users
                    WHERE id = ? OR LOWER(email) = LOWER(?)
                    """
                ),
                (user_id, email or ""),
            ).fetchone()
        except Exception:  # noqa: BLE001 — never leave a half-deleted identity
            return False, t("auth.account.delete_failed")
        if leftover:
            return False, t("auth.account.delete_failed")

    return True, t("auth.account.deleted")


def update_user_preferred_language(user_id: int, locale: str) -> tuple[bool, str, dict | None]:
    """Update the user's UI language preference."""
    language = normalize_locale(locale)
    init_db()
    with _connect() as conn:
        conn.execute(
            adapt_sql("UPDATE users SET preferred_language = ? WHERE id = ?"),
            (language, user_id),
        )
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT {_ACCOUNT_SELECT_SQL}
                FROM users WHERE id = ?
                """
            ),
            (user_id,),
        ).fetchone()
    if not row:
        return False, t("auth.profile.not_found"), None
    return True, t("auth.profile.updated"), _row_to_user(row, include_created=True)


def update_user_cv_style(user_id: int, template: str, color: str) -> dict | None:
    """Look of the CVs and letters of a candidate; the values are checked by the caller."""
    init_db()
    with _connect() as conn:
        conn.execute(
            adapt_sql("UPDATE users SET cv_template = ?, cv_color = ? WHERE id = ?"),
            (template, color, user_id),
        )
    return get_user_by_id(user_id)


def format_member_since(iso_date: str) -> str:
    """Format registration date for display."""
    try:
        dt = datetime.fromisoformat(iso_date.replace("Z", "+00:00"))
        return dt.strftime("%d/%m/%Y")
    except ValueError:
        return iso_date[:10]
