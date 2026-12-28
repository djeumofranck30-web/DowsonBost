"""Company accounts: tables, sign-up, legal details and approval by the administrator.

A company signs in like a candidate (``users.account_type = 'company'``): e-mail
confirmation, forgotten password, support chat and account deletion are shared.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from auth import (
    EMAIL_PATTERN,
    _hash_password,
    _validate_password,
    get_user_by_id,
    init_db,
    preserve_person_name,
    remember_signup,
)
from database import adapt_sql, connect, database_backend, existing_columns, is_unique_violation
from email_layout import Item, Link, render_email
from i18n import normalize_locale, t
from job_filters import SECTOR_OPTIONS
from observability import get_logger
from services.eu_vat import VAT_PREFIXES, clean_vat_number
from world_geo import COUNTRY_OPTIONS, normalize_country_name

logger = get_logger(__name__)

# Everyone has a postal code there. Many countries have none, or hardly use it: elsewhere it may be left out.
POSTAL_COUNTRIES = frozenset({"France", *VAT_PREFIXES})
STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REFUSED = "refused"
STATUSES = (STATUS_PENDING, STATUS_APPROVED, STATUS_REFUSED)
MAX_REFUSAL_REASON = 2000

COMPANY_SIZES = ("1-9", "10-49", "50-249", "250-999", "1000+")

# Column -> longest text accepted.
_TEXT_FIELDS = {
    "name": 160,
    "country": 80,
    "registration_number": 40,
    "vat_number": 30,
    "sector": 80,
    "size": 20,
    "address": 200,
    "postal_code": 16,
    "city": 100,
    "website": 300,
    "description": 3000,
    "contact_role": 100,
}
# Changing one of these after approval sends the account back to the administrator.
_CHECKED_FIELDS = ("name", "country", "registration_number")


# E-mails also shown as a notification, and the choice of the candidate they belong to.
_NOTIFIED = {
    "message": "messages",
    "invitation": "messages",
    "interview": "interviews",
    "interview_dates": "interviews",
    "interview_cancelled": "interviews",
    "interview_reminder": "interviews",
    "student_accepted": "messages",
    "student_visit": "messages",
}


class CompanyError(ValueError):
    """Refused request; the message is already in the user's language."""

    def __init__(self, key: str, *, status: int = 400, **values: Any) -> None:
        super().__init__(t(key, **values))
        self.status = status


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def ensure_company_tables(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    texts = ",\n".join(f"{name} TEXT NOT NULL DEFAULT ''" for name in _TEXT_FIELDS)
    # ``user_id`` is always the owner: its rows go away with the account (see persistence).
    for sql in (
        f"""
        CREATE TABLE IF NOT EXISTS companies (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            {texts},
            status TEXT NOT NULL DEFAULT '{STATUS_PENDING}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS company_offers (
            id {pk},
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'draft',
            title TEXT NOT NULL,
            offer_json TEXT NOT NULL,
            closes_on TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            published_at TEXT NOT NULL DEFAULT '',
            announced_at TEXT
        )
        """,
        "CREATE INDEX IF NOT EXISTS company_offers_user_idx ON company_offers (user_id, id)",
        "CREATE INDEX IF NOT EXISTS company_offers_status_idx ON company_offers (status, published_at)",
        f"""
        CREATE TABLE IF NOT EXISTS company_applications (
            id {pk},
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            offer_id INTEGER NOT NULL REFERENCES company_offers(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'received',
            score INTEGER NOT NULL DEFAULT 0,
            match_json TEXT NOT NULL DEFAULT '{{}}',
            cv_text TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            seen_at TEXT,
            message TEXT NOT NULL DEFAULT '',
            cv_file_id INTEGER,
            from_school INTEGER NOT NULL DEFAULT 0,
            asked_review INTEGER NOT NULL DEFAULT 0,
            UNIQUE (user_id, offer_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS company_applications_offer_idx ON company_applications (offer_id, score)",
        "CREATE INDEX IF NOT EXISTS company_applications_company_idx ON company_applications (company_id)",
        f"""
        CREATE TABLE IF NOT EXISTS company_conversations (
            id {pk},
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            offer_id INTEGER,
            blocked INTEGER NOT NULL DEFAULT 0,
            candidate_read_id INTEGER NOT NULL DEFAULT 0,
            company_read_id INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            UNIQUE (user_id, company_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS company_conversations_company_idx ON company_conversations (company_id)",
        f"""
        CREATE TABLE IF NOT EXISTS company_messages (
            id {pk},
            conversation_id INTEGER NOT NULL REFERENCES company_conversations(id) ON DELETE CASCADE,
            sender TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS company_invitations (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            offer_id INTEGER NOT NULL REFERENCES company_offers(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, offer_id)
        )
        """,
        # Offers a candidate keeps for later. Their company never knows.
        """
        CREATE TABLE IF NOT EXISTS company_saved_offers (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            offer_id INTEGER NOT NULL REFERENCES company_offers(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, offer_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS company_saved_offers_offer_idx ON company_saved_offers (offer_id)",
        "CREATE INDEX IF NOT EXISTS company_saved_offers_company_idx ON company_saved_offers (company_id)",
        """
        CREATE TABLE IF NOT EXISTS company_interviews (
            application_id INTEGER PRIMARY KEY REFERENCES company_applications(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL,
            slots_json TEXT NOT NULL,
            starts_at TEXT,
            duration INTEGER NOT NULL,
            mode TEXT NOT NULL,
            place TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            answer TEXT NOT NULL DEFAULT '',
            timezone TEXT NOT NULL,
            answered_at TEXT,
            candidate_reminded_at TEXT,
            company_reminded_at TEXT,
            updated_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS company_interviews_company_idx ON company_interviews (company_id)",
        "CREATE INDEX IF NOT EXISTS company_interviews_user_idx ON company_interviews (user_id)",
        "CREATE INDEX IF NOT EXISTS company_interviews_due_idx ON company_interviews (status, starts_at)",
        # ``author_id``: the recruiter who wrote it, see ``company_team``.
        f"""
        CREATE TABLE IF NOT EXISTS company_application_notes (
            id {pk},
            application_id INTEGER NOT NULL REFERENCES company_applications(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            author_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        # See ``company_replies``.
        f"""
        CREATE TABLE IF NOT EXISTS company_replies (
            id {pk},
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS company_replies_company_idx ON company_replies (company_id)",
        "CREATE INDEX IF NOT EXISTS company_application_notes_application_idx ON company_application_notes (application_id)",
        "CREATE INDEX IF NOT EXISTS company_application_notes_company_idx ON company_application_notes (company_id)",
        "CREATE INDEX IF NOT EXISTS company_application_notes_user_idx ON company_application_notes (user_id)",
        "CREATE INDEX IF NOT EXISTS company_invitations_company_idx ON company_invitations (company_id)",
        "CREATE INDEX IF NOT EXISTS company_messages_conversation_idx ON company_messages (conversation_id, id)",
    ):
        conn.execute(sql)
    guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
    for table, column, typedef in (
        ("company_applications", "seen_at", "TEXT"),
        ("company_applications", "message", "TEXT NOT NULL DEFAULT ''"),
        ("company_applications", "cv_file_id", "INTEGER"),
        # Sent by a student whose school had shared the offer. The company reads their number, nothing on each one.
        ("company_applications", "from_school", "INTEGER NOT NULL DEFAULT 0"),
        # Its score was too low: the candidate asked that a person reads it.
        ("company_applications", "asked_review", "INTEGER NOT NULL DEFAULT 0"),
        ("company_offers", "announced_at", "TEXT"),
        # Taken down by the administrator, see ``reports``.
        ("company_messages", "removed", "INTEGER NOT NULL DEFAULT 0"),
        # Recruiter who wrote it; candidates only see the company.
        ("company_messages", "author_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL"),
        # Tokens of ``company_images``.
        ("company_offers", "image", "TEXT NOT NULL DEFAULT ''"),
        ("company_offers", "views", "INTEGER NOT NULL DEFAULT 0"),
        # From the publication to the first candidate hired.
        ("company_offers", "days_to_hire", "INTEGER"),
        # See ``company_offer_closing``.
        ("company_offers", "renewed_at", "TEXT NOT NULL DEFAULT ''"),
        ("company_offers", "closing_notice_at", "TEXT NOT NULL DEFAULT ''"),
        ("companies", "logo", "TEXT NOT NULL DEFAULT ''"),
        ("companies", "banner", "TEXT NOT NULL DEFAULT ''"),
        # Written by the administrator, kept until the approval.
        ("companies", "refusal_reason", "TEXT NOT NULL DEFAULT ''"),
    ):
        if column not in existing_columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {guard}{column} {typedef}")
    from services.offer_checks import ensure_check_columns
    from services.offer_questions import ensure_question_tables

    ensure_question_tables(conn)
    ensure_check_columns(conn)


def delete_company_links(conn: Any, user_id: int) -> None:
    """Rows shared by a candidate and a company, when either account is deleted."""
    from services.cv_files import delete_unused_cv_files

    conn.execute(
        adapt_sql(
            """
            DELETE FROM company_messages WHERE conversation_id IN (
                SELECT id FROM company_conversations WHERE user_id = ? OR company_id = ?
            )
            """
        ),
        (user_id, user_id),
    )
    for table in (
        "company_conversations", "company_tests", "company_interviews", "company_application_notes",
        "company_applications", "company_invitations", "company_follows",
        "company_saved_offers", "recruitment_reviews",
    ):
        conn.execute(adapt_sql(f"DELETE FROM {table} WHERE user_id = ? OR company_id = ?"), (user_id, user_id))
    conn.execute(adapt_sql("DELETE FROM company_replies WHERE company_id = ?"), (user_id,))
    delete_unused_cv_files(conn)


def valid_siret(value: str) -> bool:
    """14 digits with the right check digit (La Poste has its own rule)."""
    if not re.fullmatch(r"\d{14}", value):
        return False
    digits = [int(char) for char in value]
    if value.startswith("356000000") and sum(digits) % 5 == 0:
        return True
    doubled = sum(sum(divmod(digit * 2, 10)) for digit in digits[0::2])
    return (doubled + sum(digits[1::2])) % 10 == 0


def _clean_details(details: dict[str, Any]) -> dict[str, str]:
    clean = {
        name: str(details.get(name) or "").replace("\x00", "").strip()[:limit]
        for name, limit in _TEXT_FIELDS.items()
    }
    for name in _TEXT_FIELDS:
        if name != "description":
            clean[name] = " ".join(clean[name].split())
    clean["country"] = normalize_country_name(clean["country"] or "France")
    if clean["country"] not in COUNTRY_OPTIONS:
        raise CompanyError("company.error.country")
    if len(clean["name"]) < 2:
        raise CompanyError("company.error.name")
    if clean["country"] == "France":
        clean["registration_number"] = re.sub(r"\D", "", clean["registration_number"])
        if not valid_siret(clean["registration_number"]):
            raise CompanyError("company.error.siret")
    elif clean["country"] in VAT_PREFIXES:
        # Small companies may have no VAT number: the one of the national register is enough.
        if clean["vat_number"]:
            clean["vat_number"] = clean_vat_number(clean["vat_number"], clean["country"])
            if not clean["vat_number"]:
                raise CompanyError("company.error.vat", prefix=VAT_PREFIXES[clean["country"]])
        elif len(clean["registration_number"]) < 3:
            raise CompanyError("company.error.vat_or_registration")
    elif len(clean["registration_number"]) < 3:
        raise CompanyError("company.error.registration")
    if not (clean["address"] and clean["city"] and (clean["postal_code"] or clean["country"] not in POSTAL_COUNTRIES)):
        raise CompanyError("company.error.address")
    if clean["sector"] not in SECTOR_OPTIONS:
        raise CompanyError("company.error.sector")
    if clean["size"] not in COMPANY_SIZES:
        raise CompanyError("company.error.size")
    clean["website"] = clean_website(clean["website"])
    return clean


def clean_website(website: str) -> str:
    """Shown as a link to everybody: nothing but a web address."""
    if website and "://" not in website:
        website = f"https://{website}"
    if website and not re.fullmatch(r"https?://[^\s/]+\.[^\s]+", website, re.IGNORECASE):
        raise CompanyError("company.error.website")
    return website


def _clean_contact(full_name: str, phone: str) -> tuple[str, str]:
    full_name = preserve_person_name(full_name.replace("\x00", ""))[:160]
    phone = " ".join(phone.replace("\x00", "").split())[:40]
    if len(full_name) < 2:
        raise CompanyError("auth.name.min")
    if len(re.sub(r"\D", "", phone)) < 6:
        raise CompanyError("company.error.phone")
    return full_name, phone


def register_company(
    *,
    email: str,
    password: str,
    contact_name: str,
    phone: str,
    details: dict[str, Any],
    preferred_language: str = "fr",
) -> str:
    """Create the account, to be approved by the administrator. Returns the message to show."""
    from email_service import email_configured

    email = email.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise CompanyError("auth.email.invalid")
    password = password.strip()
    valid, problem = _validate_password(password)
    if not valid:
        raise CompanyError(problem)
    contact_name, phone = _clean_contact(contact_name, phone)
    clean = _clean_details(details)
    language = normalize_locale(preferred_language)
    confirm_needed = email_configured()
    init_db()
    now = now_iso()
    try:
        with connect() as conn:
            pending = conn.execute(
                adapt_sql("SELECT id FROM users WHERE LOWER(email) = ? AND email_verified = 0 AND blocked_at = ''"), (email,)
            ).fetchone()
            if pending:  # never confirmed: same rule as for candidates
                from persistence import release_user_identity

                release_user_identity(conn, int(pending["id"]), email)
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO users (
                        full_name, email, password_hash, created_at, country, preferred_language,
                        phone, email_verified, account_type
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'company')
                    """
                ),
                (
                    contact_name, email, _hash_password(password), now, clean["country"], language,
                    phone, 0 if confirm_needed else 1,
                ),
            )
            row = conn.execute(adapt_sql("SELECT id FROM users WHERE email = ?"), (email,)).fetchone()
            columns = ", ".join(clean)
            marks = ", ".join("?" for _ in clean)
            conn.execute(
                adapt_sql(
                    f"INSERT INTO companies (user_id, {columns}, status, created_at, updated_at)"
                    f" VALUES (?, {marks}, ?, ?, ?)"
                ),
                (int(row["id"]), *clean.values(), STATUS_PENDING, now, now),
            )
    except Exception as exc:  # noqa: BLE001
        if is_unique_violation(exc):
            if remember_signup(email, password, language):
                return t("auth.register.confirm_needed", locale=language)
            raise CompanyError("auth.register.email_exists") from exc
        raise

    from services.admin_events import record_admin_event

    record_admin_event(
        "company.register",
        message=f"{clean['name']} attend votre validation.",
        user_id=int(row["id"]),
        user_email=email,
        user_name=contact_name,
        source="company",
        dedupe=False,
    )
    key = "auth.register.confirm_needed" if confirm_needed else "auth.register.success"
    return t(key, locale=language)


def get_company(user_id: int) -> dict[str, Any] | None:
    init_db()
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT * FROM companies WHERE user_id = ?"), (int(user_id),)).fetchone()
    return dict(row) if row else None


def company_card(company: dict[str, Any]) -> dict[str, Any]:
    """What candidates see of a company."""
    fields = ("name", "sector", "size", "city", "country", "website", "description", "logo")
    return {"id": int(company["user_id"]), **{key: company[key] for key in fields}}


def update_company(user_id: int, *, contact_name: str, phone: str, details: dict[str, Any]) -> dict[str, Any]:
    current = get_company(user_id)
    if not current:
        raise CompanyError("company.error.not_found", status=404)
    contact_name, phone = _clean_contact(contact_name, phone)
    clean = _clean_details(details)
    status = current["status"]
    checked = _CHECKED_FIELDS if clean["country"] == "France" else (*_CHECKED_FIELDS, "vat_number")
    # A refused company corrects its details here: they are looked at again.
    if status == STATUS_REFUSED or any(clean[key] != current[key] for key in checked):
        status = STATUS_PENDING
    assignments = ", ".join(f"{name} = ?" for name in clean)
    with connect() as conn:
        conn.execute(
            adapt_sql(f"UPDATE companies SET {assignments}, status = ?, updated_at = ? WHERE user_id = ?"),
            (*clean.values(), status, now_iso(), int(user_id)),
        )
        conn.execute(
            adapt_sql("UPDATE users SET full_name = ?, phone = ?, country = ? WHERE id = ?"),
            (contact_name, phone, clean["country"], int(user_id)),
        )
    return get_company(user_id) or {}


def clean_refusal_reason(status: str, reason: str) -> str:
    return reason.replace("\x00", "").strip()[:MAX_REFUSAL_REASON] if status == STATUS_REFUSED else ""


def tell_refusal(user_id: int, kind: str, name: str, reason: str) -> None:
    """``kind``: ``refused`` for a company, ``school_refused`` for a school. Run in background."""
    def details(locale: str) -> list[Item]:
        return [Item(t("company.mail.refusal_reason", locale=locale), reason)]

    notify(user_id, kind, "/", details=details if reason else None, company=name)


def set_company_status(user_id: int, status: str, reason: str = "") -> dict[str, Any]:
    """``reason``: why it is refused or suspended, shown to the company."""
    if status not in STATUSES:
        raise CompanyError("company.error.status")
    with connect() as conn:
        updated = conn.execute(
            adapt_sql("UPDATE companies SET status = ?, refusal_reason = ?, updated_at = ? WHERE user_id = ?"),
            (status, clean_refusal_reason(status, reason), now_iso(), int(user_id)),
        ).rowcount
    if not updated:
        raise CompanyError("company.error.not_found", status=404)
    return get_company(user_id) or {}


def list_companies() -> list[dict[str, Any]]:
    """Administration: every company, those to approve first."""
    from services.company_images import images_by_company

    init_db()
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT c.*, u.full_name AS contact_name, u.email, u.phone, u.last_login_at, u.email_verified,
                (SELECT COUNT(*) FROM company_offers o
                 WHERE o.user_id = c.user_id AND o.status = 'published') AS offers,
                (SELECT COUNT(*) FROM company_applications a WHERE a.company_id = c.user_id) AS applications,
                (SELECT COUNT(*) FROM company_posts p WHERE p.user_id = c.user_id) AS posts,
                (SELECT COUNT(*) FROM two_factor f WHERE f.user_id = c.user_id AND f.enabled = 1) AS two_factor,
                (SELECT COUNT(*) FROM company_members m WHERE m.company_id = c.user_id) AS colleagues
            FROM companies c JOIN users u ON u.id = c.user_id
            ORDER BY CASE c.status WHEN 'pending' THEN 0 ELSE 1 END, c.created_at DESC
            """
        ).fetchall()
    images = images_by_company()
    companies = [{**dict(row), "images": images.get(int(row["user_id"]), [])} for row in rows]
    owners: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for company in companies:
        french = company["country"] == "France"
        company["same_number"] = []
        company["can_check"] = french or bool(clean_vat_number(company["vat_number"], company["country"]))
        for field in ("registration_number",) if french else ("registration_number", "vat_number"):
            number = re.sub(r"[\W_]", "", company[field]).lower()
            if number:
                owners.setdefault((company["country"], field, number), []).append(company)
    for same in owners.values():
        for company in same:
            others = [other["name"] for other in same if other is not company]
            company["same_number"] = list(dict.fromkeys([*company["same_number"], *others]))
    return companies


def company_names() -> dict[int, str]:
    """By account: the owners, their colleagues and the schools."""
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT user_id, name FROM companies
            UNION ALL
            SELECT m.user_id, c.name FROM company_members m JOIN companies c ON c.user_id = m.company_id
            UNION ALL
            SELECT m.user_id, s.name FROM company_members m JOIN schools s ON s.user_id = m.company_id
            UNION ALL
            SELECT user_id, name FROM schools
            """
        ).fetchall()
    return {int(row["user_id"]): str(row["name"]) for row in rows}


def notify(
    user_id: int, kind: str, path: str = "/", *, details: Callable[[str], list[Item]] | None = None, **values: Any
) -> bool:
    """Short e-mail with a link (texts ``company.mail.<kind>_*``). Never raises: run in background.

    ``details`` writes the lines under the text, in the language it is given. The kinds of ``_NOTIFIED``
    also go to the phone of a candidate who asked for it. True when one of the two left.
    """
    try:
        user = get_user_by_id(int(user_id))
    except Exception:  # noqa: BLE001
        logger.exception("Company e-mail %s failed", kind)
        return False
    if not user:
        return False
    locale = str(user.get("preferred_language") or "fr")
    sent = send_mail(str(user["email"]), str(user.get("full_name") or ""), locale, kind, path, values, details)
    return _push(int(user_id), locale, kind, path, values, details) or sent


def _push(
    user_id: int, locale: str, kind: str, path: str, values: dict[str, Any],
    details: Callable[[str], list[Item]] | None,
) -> bool:
    from services import push

    if kind not in _NOTIFIED:
        return False
    try:
        lines = [t(f"company.mail.{kind}_text", locale=locale, **values)]
        if details and kind == "interview_reminder":
            lines.insert(0, details(locale)[0].title)  # the date
        title = " ".join(t(f"company.mail.{kind}_subject", locale=locale, **values).split())
    except Exception:  # noqa: BLE001
        logger.exception("Notification %s failed", kind)
        return False
    return push.send(user_id, _NOTIFIED[kind], title, "\n".join(lines), path)


def notify_admins(company_name: str, kind: str = "to_approve") -> None:
    """A company or a school waits for approval. Never raises: run in background."""
    from services.admin_team import MODERATION, emails_for

    for email in emails_for(MODERATION):
        send_mail(email, "", "fr", kind, "/dashboard", {"company": company_name})


def tell_admins_of_support_message(user_id: int) -> None:
    """The first message someone waits an answer for, not the next ones. Never raises: run in background."""
    from auth import get_user_by_id
    from persistence import count_unread_support_messages
    from services.admin_team import SUPPORT, emails_for

    try:
        user = get_user_by_id(int(user_id))
        if not user or count_unread_support_messages(int(user_id), incoming_role="user") != 1:
            return
        sender = str(user.get("full_name") or "")
        if user["account_type"] == "company":
            company = get_company(int(user["company_id"])) or {}
            sender = f"{company.get('name') or ''} ({sender})"
        elif user["account_type"] == "school":
            sender = f"{company_names().get(int(user_id), '')} ({sender})"
    except Exception:  # noqa: BLE001
        logger.exception("Support message of user %s not announced", user_id)
        return
    for email in emails_for(SUPPORT):
        send_mail(email, "", "fr", "support", "/dashboard", {"sender": sender})


def send_mail(
    email: str, name: str | None, locale: str, kind: str, path: str, values: dict[str, Any],
    details: Callable[[str], list[Item]] | None = None, *, invited: bool = False,
) -> bool:
    """``invited``: the person has no account yet. Texts ``company.mail.<kind>_button`` and ``_reason``."""
    from config import get_app_base_url
    from email_service import email_configured, send_alert_email

    try:
        if not email_configured():
            return False
        subject = " ".join(t(f"company.mail.{kind}_subject", locale=locale, **values).split())
        text = t(f"company.mail.{kind}_text", locale=locale, **values)
        url = f"{get_app_base_url()}{path}"
        html_body, text_body = render_email(
            locale=locale,
            heading=subject,
            name=name,
            intro=[text],
            items=details(locale) if details else None,
            button=Link(t(f"company.mail.{kind}_button" if invited else "company.mail.open", locale=locale), url),
            reason=t(f"company.mail.{kind}_reason", locale=locale, **values) if invited else "",
        )
        sent, detail = send_alert_email(
            email,
            subject,
            html_body,
            text_body=text_body,
            locale=locale,
        )
        if not sent:
            logger.warning("Company e-mail %s not sent: %s", kind, detail)
        return sent
    except Exception:  # noqa: BLE001
        logger.exception("Company e-mail %s failed", kind)
        return False
