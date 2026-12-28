"""Recruiters of a company: each one signs in with their own account and shares everything of the company.

The account that created the company stays its owner: the offers, applications and chats are stored under
its number (``company_id``). A colleague has an account of their own (``users.account_type = 'company'``) and
a row in ``company_members``. They join with a link sent by e-mail, which also proves their address.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from auth import EMAIL_PATTERN, _hash_password, _validate_password, delete_user_account, preserve_person_name
from config import get_app_base_url
from database import adapt_sql, connect, database_backend, existing_columns, is_unique_violation
from email_service import email_configured
from i18n import get_locale, normalize_locale
from services import companies
from services.companies import CompanyError, now_iso
from services.company_roles import FULL, OFFERS, OWNER, clean_role, ensure_role_columns, entrust, not_concerned

INVITATION_DAYS = 7
MAX_TEAM = 30


def ensure_team_tables(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    for sql in (
        """
        CREATE TABLE IF NOT EXISTS company_members (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS company_members_company_idx ON company_members (company_id)",
        # Only a hash of the link is kept: a stolen database does not let anyone in.
        f"""
        CREATE TABLE IF NOT EXISTS company_team_invitations (
            id {pk},
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            UNIQUE (company_id, email)
        )
        """,
    ):
        conn.execute(sql)
    ensure_role_columns(conn)
    if "offers_json" not in existing_columns(conn, "company_team_invitations"):
        guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
        conn.execute(f"ALTER TABLE company_team_invitations ADD COLUMN {guard}offers_json TEXT NOT NULL DEFAULT '[]'")


def organisation(owner_id: int) -> dict[str, Any]:
    """The company or the school behind an account: both work with a team."""
    with connect() as conn:
        for kind in ("company", "school"):
            table = {"company": "companies", "school": "schools"}[kind]
            row = conn.execute(
                adapt_sql(f"SELECT name, status, country FROM {table} WHERE user_id = ?"), (int(owner_id),)
            ).fetchone()
            if row:
                return {**dict(row), "kind": kind}
    raise CompanyError("company.error.not_found", status=404)


def member_accounts(conn: Any, company_id: int) -> list[tuple[int, str]]:
    """Number and e-mail of each colleague, without the owner."""
    rows = conn.execute(
        adapt_sql("SELECT u.id, u.email FROM company_members m JOIN users u ON u.id = m.user_id WHERE m.company_id = ?"),
        (int(company_id),),
    ).fetchall()
    return [(int(row["id"]), str(row["email"])) for row in rows]


def notify_team(company_id: int, kind: str, path: str = "/", *, offers: set[int] | None = None, **values: Any) -> bool:
    """``companies.notify`` for every recruiter who follows these ``offers``. True when at least one e-mail left.

    Never raises."""
    try:
        with connect() as conn:
            others = not_concerned(conn, company_id, offers or set())
            colleagues = [user_id for user_id, _ in member_accounts(conn, company_id) if user_id not in others]
    except Exception:  # noqa: BLE001 - the owner is told all the same
        companies.logger.exception("Team of company %s unreadable", company_id)
        colleagues = []
    sent = [companies.notify(user_id, kind, path, **values) for user_id in (int(company_id), *colleagues)]
    return any(sent)


def list_team(company_id: int) -> dict[str, Any]:
    with connect() as conn:
        members = conn.execute(
            adapt_sql(
                """
                SELECT u.id, u.full_name, u.email, m.role FROM users u
                LEFT JOIN company_members m ON m.user_id = u.id
                WHERE u.id = ? OR m.company_id = ?
                ORDER BY CASE WHEN u.id = ? THEN 0 ELSE 1 END, m.created_at, u.id
                """
            ),
            (int(company_id),) * 3,
        ).fetchall()
        invitations = conn.execute(
            adapt_sql(
                "SELECT id, email, expires_at, role FROM company_team_invitations WHERE company_id = ? ORDER BY id"
            ),
            (int(company_id),),
        ).fetchall()
        entrusted: dict[int, list[int]] = {}
        for row in conn.execute(
            adapt_sql(
                """
                SELECT o.user_id, o.offer_id FROM company_member_offers o
                JOIN company_members m ON m.user_id = o.user_id WHERE m.company_id = ? ORDER BY o.offer_id
                """
            ),
            (int(company_id),),
        ).fetchall():
            entrusted.setdefault(int(row["user_id"]), []).append(int(row["offer_id"]))
    now = now_iso()
    return {
        "members": [
            {
                "id": int(row["id"]),
                "full_name": row["full_name"],
                "email": row["email"],
                "owner": int(row["id"]) == int(company_id),
                "role": row["role"] or OWNER,
                "offers": entrusted.get(int(row["id"]), []),
            }
            for row in members
        ],
        "invitations": [
            {"id": int(row["id"]), "email": row["email"], "expired": row["expires_at"] <= now, "role": row["role"]}
            for row in invitations
        ],
    }


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def invite(
    company_id: int, inviter: str, email: str, role: str = FULL, offer_ids: list[int] | None = None
) -> dict[str, str]:
    """E-mail a link to join the company. A new invitation to the same address replaces the previous one."""
    company = organisation(company_id)
    if company["status"] != companies.STATUS_APPROVED:
        raise CompanyError(f"{company['kind']}.error.not_approved", status=403)
    clean_role(role)
    email = email.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise CompanyError("auth.email.invalid")
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with connect() as conn:
        taken = conn.execute(
            adapt_sql("SELECT 1 FROM users WHERE LOWER(email) = ? AND email_verified = 1"), (email,)
        ).fetchone()
        if taken and not email_configured():
            raise CompanyError("company.error.member_email")
        conn.execute(
            adapt_sql("DELETE FROM company_team_invitations WHERE company_id = ? AND email = ?"),
            (int(company_id), email),
        )
        waiting = conn.execute(
            adapt_sql("SELECT COUNT(*) AS n FROM company_team_invitations WHERE company_id = ?"), (int(company_id),)
        ).fetchone()
        if 1 + len(member_accounts(conn, company_id)) + int(waiting["n"]) >= MAX_TEAM:
            raise CompanyError("company.error.team_full", count=MAX_TEAM)
        conn.execute(
            adapt_sql(
                """
                INSERT INTO company_team_invitations
                    (company_id, email, token_hash, created_at, expires_at, role, offers_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """
            ),
            (
                int(company_id), email, _hash(token), now.isoformat(),
                (now + timedelta(days=INVITATION_DAYS)).isoformat(), role, json.dumps(offer_ids or []),
            ),
        )
    # After "#": browsers do not send this part, so the link is in no server log.
    path = f"/rejoindre#{token}"
    if not email_configured():
        # As for the sign-up: without an e-mail service the address cannot be proven.
        return {"link": f"{get_app_base_url()}{path}"}
    values = {"sender": inviter, "company": company["name"], "days": INVITATION_DAYS}
    kind = "adviser" if company["kind"] == "school" else "team"
    if taken:
        # The recruiter does not learn who is registered: the person reads that another address is needed.
        values["address"] = email
        companies.send_mail(email, "", get_locale(), "team_exists", "/", values)
        return {"link": ""}
    if not companies.send_mail(email, "", get_locale(), kind, path, values, invited=True):
        with connect() as conn:
            conn.execute(adapt_sql("DELETE FROM company_team_invitations WHERE token_hash = ?"), (_hash(token),))
        raise CompanyError("company.error.team_mail", status=502)
    # The owner never sees the link: it proves that the colleague reads this mailbox.
    return {"link": ""}


def cancel_invitation(company_id: int, invitation_id: int) -> None:
    with connect() as conn:
        removed = conn.execute(
            adapt_sql("DELETE FROM company_team_invitations WHERE id = ? AND company_id = ?"),
            (int(invitation_id), int(company_id)),
        ).rowcount
    if not removed:
        raise CompanyError("company.error.team_invitation", status=404)


def _invitation(conn: Any, token: str) -> Any:
    row = conn.execute(
        adapt_sql(
            """
            SELECT i.id, i.email, i.company_id, i.role, i.offers_json, COALESCE(c.name, s.name) AS name,
                CASE WHEN c.user_id IS NULL THEN 'school' ELSE 'company' END AS kind,
                COALESCE(c.country, s.country) AS country
            FROM company_team_invitations i
            LEFT JOIN companies c ON c.user_id = i.company_id LEFT JOIN schools s ON s.user_id = i.company_id
            WHERE i.token_hash = ? AND i.expires_at > ?
            """
        ),
        (_hash(token), now_iso()),
    ).fetchone()
    if not row:
        raise CompanyError("company.error.team_invitation", status=404)
    return row


def read_invitation(token: str) -> dict[str, str]:
    with connect() as conn:
        row = _invitation(conn, token)
    return {"company": row["name"], "email": row["email"], "kind": row["kind"]}


def _clean_name(full_name: str) -> str:
    name = preserve_person_name(full_name.replace("\x00", ""))[:160]
    if len(name) < 2:
        raise CompanyError("auth.name.min")
    return name


def join(token: str, full_name: str, password: str, preferred_language: str) -> str:
    """Creates the account of the colleague. Returns their e-mail, to sign in."""
    name, password = _clean_name(full_name), password.strip()
    valid, problem = _validate_password(password)
    if not valid:
        raise CompanyError(problem)
    now = now_iso()
    try:
        with connect() as conn:
            invitation = _invitation(conn, token)
            email, company_id = str(invitation["email"]), int(invitation["company_id"])
            # The link works once, even when it is opened twice at the same time.
            if not conn.execute(
                adapt_sql("DELETE FROM company_team_invitations WHERE id = ?"), (invitation["id"],)
            ).rowcount:
                raise CompanyError("company.error.team_invitation", status=404)
            pending = conn.execute(
                adapt_sql("SELECT id FROM users WHERE LOWER(email) = ? AND email_verified = 0 AND blocked_at = ''"), (email,)
            ).fetchone()
            if pending:  # never confirmed: same rule as for the other accounts
                from persistence import release_user_identity

                release_user_identity(conn, int(pending["id"]), email)
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO users (
                        full_name, email, password_hash, created_at, country, preferred_language,
                        phone, email_verified, account_type
                    ) VALUES (?, ?, ?, ?, ?, ?, '', 1, ?)
                    """
                ),
                (
                    name, email, _hash_password(password), now,
                    invitation["country"] or "France", normalize_locale(preferred_language), invitation["kind"],
                ),
            )
            user = conn.execute(adapt_sql("SELECT id FROM users WHERE email = ?"), (email,)).fetchone()
            conn.execute(
                adapt_sql("INSERT INTO company_members (user_id, company_id, created_at, role) VALUES (?, ?, ?, ?)"),
                (int(user["id"]), company_id, now, invitation["role"]),
            )
            if invitation["role"] == OFFERS:
                for row in conn.execute(
                    adapt_sql("SELECT id FROM company_offers WHERE user_id = ?"), (company_id,)
                ).fetchall():
                    if int(row["id"]) in json.loads(invitation["offers_json"]):
                        entrust(conn, int(user["id"]), int(row["id"]))
    except Exception as exc:  # noqa: BLE001
        if is_unique_violation(exc):
            raise CompanyError("auth.register.email_exists") from exc
        raise

    from services.admin_events import record_admin_event

    record_admin_event(
        f"{invitation['kind']}.join",
        message=f"{name} a rejoint l'équipe de {invitation['name']}.",
        user_id=int(user["id"]),
        user_email=email,
        user_name=name,
        source=invitation["kind"],
        dedupe=False,
    )
    return email


def rename(user_id: int, full_name: str) -> None:
    name = _clean_name(full_name)
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE users SET full_name = ? WHERE id = ?"), (name, int(user_id)))


def remove_member(company_id: int, member_id: int) -> None:
    """Closes the account of a colleague at once. Their offers, notes and messages stay with the company."""
    with connect() as conn:
        found = conn.execute(
            adapt_sql("SELECT 1 FROM company_members WHERE user_id = ? AND company_id = ?"),
            (int(member_id), int(company_id)),
        ).fetchone()
    if not found:
        raise CompanyError("company.error.member", status=404)
    done, message = delete_user_account(int(member_id))
    if not done:
        raise CompanyError(message, status=500)


def data_of_member(user_id: int, company_id: int) -> dict[str, Any]:
    """For the copy of their data: what this colleague wrote, not what belongs to the company."""
    with connect() as conn:
        joined = conn.execute(
            adapt_sql("SELECT created_at FROM company_members WHERE user_id = ?"), (int(user_id),)
        ).fetchone()
        notes = conn.execute(
            adapt_sql(
                """
                SELECT application_id, body, created_at, updated_at FROM company_application_notes
                WHERE author_id = ? ORDER BY id
                """
            ),
            (int(user_id),),
        ).fetchall()
        messages = conn.execute(
            adapt_sql(
                "SELECT conversation_id, body, created_at FROM company_messages WHERE author_id = ? ORDER BY id"
            ),
            (int(user_id),),
        ).fetchall()
    return {
        "company_team": {
            "company": organisation(company_id)["name"],
            "joined_at": joined["created_at"] if joined else "",
        },
        "company_application_notes": [dict(row) for row in notes],
        "company_messages": [dict(row) for row in messages],
    }
