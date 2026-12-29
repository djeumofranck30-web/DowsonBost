"""Administrators with limited rights, invited by the owner of the site.

The owners are the accounts of the ``.env`` file (``ADMIN_EMAIL``): they can do everything, and only they choose the
others. What a role opens is decided here for every route of ``/api/admin``: a route nobody listed stays closed to all
but the owners and the managers.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from auth import EMAIL_PATTERN, _hash_password, _hash_reset_token, _password_mark, _validate_password, _verify_password
from config import get_admin_accounts, get_admin_emails, get_app_base_url
from database import adapt_sql, connect
from email_service import email_configured
from services import companies
from services.companies import CompanyError, now_iso

OWNER = "owner"
MANAGER, MODERATION, SUPPORT, READING = "manager", "moderation", "support", "reading"
ROLES = (MANAGER, MODERATION, SUPPORT, READING)
ROLE_NAMES = {MANAGER: "Gestion", MODERATION: "Modération", SUPPORT: "Support", READING: "Lecture des chiffres"}
INVITATION_DAYS = 3
MAX_ADMINS = 30

# Start of the path after /api/admin, by role. ``READING`` only reads.
_FIGURES = ("/overview", "/statistics", "/organisations/statistics", "/fairness", "/journey", "/costs", "/collection")
_OPEN: dict[str, tuple[str, ...]] = {
    MODERATION: (
        "/overview", "/companies", "/schools", "/reports", "/offers", "/restrictions", "/users", "/testimonials",
        "/site-reviews",
    ),
    SUPPORT: ("/overview", "/support", "/users"),
    READING: _FIGURES,
}
# Sent with the role, so that the page only shows what opens.
TABS = {
    OWNER: ["overview", "follow", "companies", "schools", "checking", "reports", "testimonials", "reviews", "collection", "support", "features", "ai", "keys", "team"],
    MANAGER: ["overview", "follow", "companies", "schools", "checking", "reports", "testimonials", "reviews", "collection", "support", "features"],
    MODERATION: ["overview", "companies", "schools", "checking", "reports", "testimonials", "reviews"],
    SUPPORT: ["overview", "support"],
    READING: ["overview", "follow", "collection"],
}


def ensure_admin_team_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS admin_members (
            email TEXT PRIMARY KEY,
            full_name TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL,
            password_hash TEXT NOT NULL DEFAULT '',
            token_hash TEXT NOT NULL DEFAULT '',
            expires_at TEXT NOT NULL DEFAULT '',
            last_login_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )


def _member(email: str) -> dict[str, Any] | None:
    from persistence import init_persistence_tables

    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT * FROM admin_members WHERE email = ?"), (email,)).fetchone()
    return dict(row) if row else None


def role_of(email: str) -> str:
    if email in get_admin_emails():
        return OWNER
    member = _member(email)
    return str(member["role"]) if member and member["password_hash"] else ""


def allowed(role: str, method: str, path: str) -> bool:
    """``path``: after /api/admin."""
    if role == OWNER or path.startswith("/two-factor"):
        return bool(role)
    if role == MANAGER:
        # The journal is how the owner checks the others, and the keys of the services spend the owner's money.
        return not path.startswith(("/team", "/journal", "/ai-services", "/service-keys"))
    if role == READING and method != "GET":
        return False
    if role == SUPPORT and path.startswith("/users"):
        # Reads the accounts, and helps who lost their telephone. Neither blocks nor deletes.
        return method == "GET" or path.endswith("/two-factor/reset")
    if role == MODERATION and path.startswith("/users"):
        return method == "GET" or path.endswith("/unblock")
    if role == MODERATION and path.endswith(("/two-factor/reset", "/site-reviews/online")):
        return False  # showing the reviews to everybody is a choice for the site, not for each text
    return any(path == start or path.startswith(f"{start}/") for start in _OPEN.get(role, ()))


def only_open(payload: dict[str, Any], role: str) -> dict[str, Any]:
    """The first page without what the role does not open."""
    if role in (OWNER, MANAGER, MODERATION):
        if role == MODERATION:
            payload["support"] = {"unread": 0, "conversations": []}
        return payload
    payload.update(companies=[], schools=[], recommenders=[], reports=[])
    if role == READING:
        payload["support"] = {"unread": 0, "conversations": []}
        payload["activity"] = {}  # it names people
    return payload


def emails_for(role: str) -> list[str]:
    """Who is told of a task: the owners, and those whose job it is."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT email FROM admin_members WHERE role = ? AND password_hash <> ''"), (role,)
        ).fetchall()
    return sorted({*get_admin_emails(), *(str(row["email"]) for row in rows)})


def password_mark(email: str) -> str | None:
    member = _member(email)
    # The role is part of it: changing it ends the sessions already open.
    return _password_mark(f"{member['password_hash']}\n{member['role']}") if member and member["password_hash"] else None


def sign_in(email: str, password: str) -> dict[str, Any] | None:
    member = _member(email)
    known = str(member["password_hash"]) if member else ""
    # Same time with or without an account.
    if not _verify_password(password, known or _hash_password(secrets.token_urlsafe(8))) or not known:
        return None
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE admin_members SET last_login_at = ? WHERE email = ?"), (now_iso(), email))
    return member


def list_members() -> list[dict[str, Any]]:
    from services.two_factor import admin_account, is_enabled

    with connect() as conn:
        rows = [dict(row) for row in conn.execute("SELECT * FROM admin_members ORDER BY created_at, email").fetchall()]
    owners = [{"email": email, "full_name": "", "role": OWNER, "waiting": False, "last_login_at": ""}
              for email in sorted(get_admin_emails())]
    members = [
        {
            **{key: row[key] for key in ("email", "full_name", "role", "last_login_at")},
            "waiting": not row["password_hash"],
            "expired": not row["password_hash"] and row["expires_at"] < now_iso(),
        }
        for row in rows
    ]
    return [{**one, "two_factor": is_enabled(admin_account(one["email"]))} for one in [*owners, *members]]


def invite(email: str, full_name: str, role: str) -> str:
    """A link that serves once, to choose a password. Returned when no e-mail service can carry it."""
    email, full_name = email.strip().lower(), " ".join(full_name.replace("\x00", "").split())[:120]
    if not EMAIL_PATTERN.match(email):
        raise CompanyError("auth.email.invalid")
    if role not in ROLES:
        raise CompanyError("company.error.role")
    if email in {account for account, _ in get_admin_accounts()}:
        raise CompanyError("company.error.member_email")
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(days=INVITATION_DAYS)).replace(microsecond=0).isoformat()
    with connect() as conn:
        known = conn.execute(adapt_sql("SELECT password_hash FROM admin_members WHERE email = ?"), (email,)).fetchone()
        if known and known["password_hash"]:
            raise CompanyError("company.error.member_email")
        if int(conn.execute("SELECT COUNT(*) AS n FROM admin_members").fetchone()["n"]) >= MAX_ADMINS and not known:
            raise CompanyError("company.error.team_full", count=MAX_ADMINS)
        conn.execute(
            adapt_sql(
                """
                INSERT INTO admin_members (email, full_name, role, token_hash, expires_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (email) DO UPDATE SET full_name = excluded.full_name,
                    role = excluded.role, token_hash = excluded.token_hash, expires_at = excluded.expires_at
                """
            ),
            (email, full_name, role, _hash_reset_token(token), expires, now_iso()),
        )
    path = f"/dashboard#invitation={token}"
    if not email_configured():
        return f"{get_app_base_url()}{path}"
    values = {"company": "DowsonBost", "days": INVITATION_DAYS}
    if not companies.send_mail(email, full_name, "fr", "admin_invited", path, values, invited=True):
        raise CompanyError("company.error.team_mail", status=502)
    return ""


def accept(token: str, password: str) -> str:
    """Returns the address, to sign in."""
    password = password.strip()
    valid, problem = _validate_password(password)
    if not valid:
        raise CompanyError(problem)
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                UPDATE admin_members SET password_hash = ?, token_hash = '', expires_at = ''
                WHERE token_hash = ? AND token_hash <> '' AND expires_at > ? RETURNING email
                """
            ),
            (_hash_password(password), _hash_reset_token(token), now_iso()),
        ).fetchone()
    if not row:
        raise CompanyError("company.error.team_invitation", status=404)
    return str(row["email"])


def set_role(email: str, role: str) -> None:
    if role not in ROLES:
        raise CompanyError("company.error.role")
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE admin_members SET role = ? WHERE email = ?"), (role, email.strip().lower()))


def remove(email: str) -> None:
    """The session opened by this account stops with its next request."""
    from services.two_factor import admin_account, disable

    email = email.strip().lower()
    with connect() as conn:
        removed = conn.execute(adapt_sql("DELETE FROM admin_members WHERE email = ?"), (email,)).rowcount
    if removed:
        disable(admin_account(email))
