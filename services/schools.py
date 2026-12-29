"""Schools and work-study training centres (CFA): they invite their students with one link.

A school signs in with its own account (``users.account_type = 'school'``) and the administrator approves it.
A student joins from the link, after reading what the school will see: how many students found a
contract and, only for those who tick the box, their name. Never the CV, the offers nor the applications.
"""

from __future__ import annotations

import json
import re
import secrets
from typing import Any

from auth import EMAIL_PATTERN, _hash_password, _validate_password, init_db, remember_signup
from database import adapt_sql, connect, database_backend, existing_columns, is_unique_violation
from france_geo import find_region_for_department_code
from i18n import normalize_locale, t
from job_filters import CONTRACT_TYPES, wanted_contracts
from services import (
    companies,
    school_alerts,
    school_emails,
    school_events,
    school_outcomes,
    school_requests,
    school_students,
    school_visits,
)
from world_geo import COUNTRY_OPTIONS, normalize_country_name
from services.companies import (
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REFUSED,
    STATUSES,
    CompanyError,
    now_iso,
    valid_siret,
)

# Column -> longest text accepted.
_TEXT_FIELDS = {"name": 160, "registration_number": 40, "postal_code": 16, "city": 100, "country": 80, "contact_role": 100}
# Changing one of these after approval sends the account back to the administrator.
_CHECKED_FIELDS = ("name", "registration_number", "country")

# Its schools have a SIRET, and its law gives the rules of the internships and of the apprentices.
COUNTRY = "France"

# How we know that a student found a contract.
BY_STUDENT = "student"
BY_HIRE = "hire"


def ensure_school_tables(conn: Any) -> None:
    texts = ",\n".join(f"{name} TEXT NOT NULL DEFAULT ''" for name in _TEXT_FIELDS)
    for sql in (
        f"""
        CREATE TABLE IF NOT EXISTS schools (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            {texts},
            status TEXT NOT NULL DEFAULT '{STATUS_PENDING}',
            invite_code TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        # A student belongs to one school at a time. The row is the proof of their agreement.
        """
        CREATE TABLE IF NOT EXISTS school_students (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            show_name INTEGER NOT NULL DEFAULT 0,
            found_at TEXT NOT NULL DEFAULT '',
            found_by TEXT NOT NULL DEFAULT '',
            joined_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS school_students_school_idx ON school_students (school_id)",
        # Offers a school shared with its students. ``offer_id``: only for those of DowsonBost.
        """
        CREATE TABLE IF NOT EXISTS school_shares (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            offer_ref TEXT NOT NULL,
            offer_id INTEGER REFERENCES company_offers(id) ON DELETE CASCADE,
            shared_at TEXT NOT NULL,
            PRIMARY KEY (user_id, offer_ref)
        )
        """,
        "CREATE INDEX IF NOT EXISTS school_shares_offer_idx ON school_shares (offer_id)",
    ):
        conn.execute(sql)
    guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
    columns = existing_columns(conn, "schools")
    for column, typedef in (
        # The public page, see ``services.school_pages``. Off until the school turns it on.
        ("website", "TEXT NOT NULL DEFAULT ''"),
        ("description", "TEXT NOT NULL DEFAULT ''"),
        ("trainings", "TEXT NOT NULL DEFAULT ''"),
        ("page_online", "INTEGER NOT NULL DEFAULT 0"),
        # Written by the administrator, kept until the approval.
        ("refusal_reason", "TEXT NOT NULL DEFAULT ''"),
        # End of the addresses of the students, see ``services.school_emails``. Commas between them.
        ("email_domains", "TEXT NOT NULL DEFAULT ''"),
        ("country", "TEXT NOT NULL DEFAULT 'France'"),
    ):
        if column not in columns:
            conn.execute(f"ALTER TABLE schools ADD COLUMN {guard}{column} {typedef}")
    for table, column in (
        ("school_shares", "sent_at"),  # shown on the home page of the students, see ``services.school_shares``
        ("school_students", "told_at"),  # last notification about such an offer
        ("school_students", "checked_at"),  # last time the student said whether they still search
        ("school_students", "news_asked_at"),  # last e-mail about it, see ``services.school_report``
        ("school_students", "email_key"),  # fingerprint of the address of the school
    ):
        if column not in existing_columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {guard}{column} TEXT NOT NULL DEFAULT ''")
    school_emails.ensure_join_table(conn)
    school_events.ensure_event_tables(conn)
    school_students.ensure_student_tables(conn)
    school_requests.ensure_request_table(conn)
    school_alerts.ensure_alert_columns(conn)
    school_visits.ensure_visit_tables(conn)
    school_outcomes.ensure_outcome_table(conn)


# --- The school -----------------------------------------------------------


def _clean_details(details: dict[str, Any]) -> dict[str, str]:
    clean = {
        name: " ".join(str(details.get(name) or "").replace("\x00", "").split())[:limit]
        for name, limit in _TEXT_FIELDS.items()
    }
    if len(clean["name"]) < 2:
        raise CompanyError("school.error.name")
    clean["country"] = normalize_country_name(clean["country"] or COUNTRY)
    if clean["country"] not in COUNTRY_OPTIONS:
        raise CompanyError("company.error.country")
    if clean["country"] == COUNTRY:
        clean["registration_number"] = re.sub(r"\D", "", clean["registration_number"])
        if not valid_siret(clean["registration_number"]):
            raise CompanyError("company.error.siret")
    elif len(clean["registration_number"]) < 3:  # the national number of the school: the administrator checks it
        raise CompanyError("school.error.registration")
    if not (clean["city"] and (clean["postal_code"] or clean["country"] not in companies.POSTAL_COUNTRIES)):
        raise CompanyError("school.error.place")
    return clean


def register_school(
    *, email: str, password: str, contact_name: str, phone: str, details: dict[str, Any], preferred_language: str = "fr"
) -> str:
    """Create the account, to be approved by the administrator. Returns the message to show."""
    from email_service import email_configured
    from persistence import release_user_identity
    from services.admin_events import record_admin_event

    email, password = email.strip().lower(), password.strip()
    if not EMAIL_PATTERN.match(email):
        raise CompanyError("auth.email.invalid")
    valid, problem = _validate_password(password)
    if not valid:
        raise CompanyError(problem)
    contact_name, phone = companies._clean_contact(contact_name, phone)
    clean = _clean_details(details)
    language = normalize_locale(preferred_language)
    confirm_needed = email_configured()
    init_db()
    now = now_iso()
    try:
        with connect() as conn:
            pending = conn.execute(
                adapt_sql("SELECT id FROM users WHERE LOWER(email) = ? AND email_verified = 0 AND blocked_at = ''"),
                (email,),
            ).fetchone()
            if pending:  # never confirmed: same rule as for the other accounts
                release_user_identity(conn, int(pending["id"]), email)
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO users (
                        full_name, email, password_hash, created_at, country, preferred_language,
                        phone, email_verified, account_type
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'school')
                    """
                ),
                (contact_name, email, _hash_password(password), now, clean["country"], language, phone, 0 if confirm_needed else 1),
            )
            user_id = int(conn.execute(adapt_sql("SELECT id FROM users WHERE email = ?"), (email,)).fetchone()["id"])
            marks = ", ".join("?" for _ in clean)
            conn.execute(
                adapt_sql(
                    f"INSERT INTO schools (user_id, {', '.join(clean)}, status, invite_code, created_at, updated_at)"
                    f" VALUES (?, {marks}, ?, ?, ?, ?)"
                ),
                (user_id, *clean.values(), STATUS_PENDING, _new_code(), now, now),
            )
    except Exception as exc:  # noqa: BLE001
        if is_unique_violation(exc):
            if remember_signup(email, password, language):
                return t("auth.register.confirm_needed", locale=language)
            raise CompanyError("auth.register.email_exists") from exc
        raise
    record_admin_event(
        "school.register",
        message=f"{clean['name']} attend votre validation.",
        user_id=user_id,
        user_email=email,
        user_name=contact_name,
        source="school",
        dedupe=False,
    )
    return t("auth.register.confirm_needed" if confirm_needed else "auth.register.success", locale=language)


def _new_code() -> str:
    return secrets.token_urlsafe(12)


def get_school(school_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT s.*, u.full_name AS contact_name, u.phone, u.email
                FROM schools s JOIN users u ON u.id = s.user_id WHERE s.user_id = ?
                """
            ),
            (int(school_id),),
        ).fetchone()
    return dict(row) if row else None


def _known_school(school_id: int) -> dict[str, Any]:
    school = get_school(school_id)
    if not school:
        raise CompanyError("school.error.not_found", status=404)
    return school


def school_home(school_id: int) -> dict[str, Any]:
    """Nothing about the students, nor the link, while the administrator has not approved the school."""
    school = _known_school(school_id)
    code = school.pop("invite_code")
    domains = school_emails.read_domains(school.pop("email_domains"))
    emails = {"domains": domains, "suggested_domain": "" if domains else school_emails.suggested(str(school["email"]))}
    if school["status"] != STATUS_APPROVED:
        return {"school": school, "code": "", "students": 0, "found": 0, "shared": False, "named": [], "requests": [], **emails}
    with connect() as conn:
        totals = conn.execute(
            adapt_sql(
                """
                SELECT COUNT(*) AS students, COALESCE(SUM(CASE WHEN found_at <> '' THEN 1 ELSE 0 END), 0) AS found,
                    (SELECT COUNT(*) FROM school_shares WHERE user_id = ?) AS shares
                FROM school_students WHERE school_id = ?
                """
            ),
            (int(school_id), int(school_id)),
        ).fetchone()
        # Those who still search come first: they are the ones to help.
        named = conn.execute(
            adapt_sql(
                """
                SELECT u.id, u.full_name, s.found_at FROM school_students s JOIN users u ON u.id = s.user_id
                WHERE s.school_id = ? AND s.show_name = 1
                ORDER BY CASE WHEN s.found_at = '' THEN 0 ELSE 1 END, LOWER(u.full_name), u.id
                """
            ),
            (int(school_id),),
        ).fetchall()
        requests = school_requests.waiting(conn, school_id)
    return {
        "school": school,
        "code": code,
        "requests": requests,
        "students": int(totals["students"]),
        "found": int(totals["found"]),
        "shared": bool(totals["shares"]),
        "named": [{"id": int(row["id"]), "name": row["full_name"], "found": bool(row["found_at"])} for row in named],
        **emails,
    }


def region_of(postal_code: str) -> str:
    """« 69002 » -> « Auvergne-Rhône-Alpes ». Empty when unknown."""
    code = postal_code.replace(" ", "")
    if code.startswith("20"):  # Corsica: 2A and 2B
        return find_region_for_department_code("2A")
    return find_region_for_department_code(code[: 3 if code.startswith("97") else 2])


def place_of(school: Any) -> str:
    """Where to look for offers around the school: its region in France, its country elsewhere."""
    return region_of(school["postal_code"]) if school["country"] == COUNTRY else str(school["country"])


def update_school(school_id: int, *, contact_name: str, phone: str, details: dict[str, Any]) -> dict[str, Any]:
    current = _known_school(school_id)
    contact_name, phone = companies._clean_contact(contact_name, phone)
    clean = _clean_details(details)
    status = current["status"]
    # A refused school corrects its details here: they are looked at again.
    if status == STATUS_REFUSED or any(clean[key] != current[key] for key in _CHECKED_FIELDS):
        status = STATUS_PENDING
    assignments = ", ".join(f"{name} = ?" for name in clean)
    with connect() as conn:
        conn.execute(
            adapt_sql(f"UPDATE schools SET {assignments}, status = ?, updated_at = ? WHERE user_id = ?"),
            (*clean.values(), status, now_iso(), int(school_id)),
        )
        conn.execute(
            adapt_sql("UPDATE users SET full_name = ?, phone = ?, country = ? WHERE id = ?"),
            (contact_name, phone, clean["country"], int(school_id)),
        )
    return _known_school(school_id)


def renew_code(school_id: int) -> str:
    """The previous link stops working. The students who already joined stay."""
    if _known_school(school_id)["status"] != STATUS_APPROVED:
        raise CompanyError("school.error.not_approved", status=403)
    code = _new_code()
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE schools SET invite_code = ? WHERE user_id = ?"), (code, int(school_id)))
    return code


# --- The administrator ----------------------------------------------------


def list_schools() -> list[dict[str, Any]]:
    """Those to approve first."""
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT s.user_id, s.name, s.registration_number, s.postal_code, s.city, s.country, s.contact_role, s.status,
                s.refusal_reason, s.created_at, u.full_name AS contact_name, u.email, u.phone, u.email_verified,
                CASE WHEN s.status = 'approved' AND s.page_online = 1 AND s.description <> ''
                    THEN 1 ELSE 0 END AS page_shown,
                (SELECT COUNT(*) FROM company_posts p WHERE p.user_id = s.user_id) AS posts,
                (SELECT COUNT(*) FROM two_factor f WHERE f.user_id = s.user_id AND f.enabled = 1) AS two_factor,
                (SELECT COUNT(*) FROM school_students m WHERE m.school_id = s.user_id) AS students
            FROM schools s JOIN users u ON u.id = s.user_id
            ORDER BY CASE s.status WHEN 'pending' THEN 0 ELSE 1 END, s.created_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def set_school_status(school_id: int, status: str, reason: str = "") -> tuple[dict[str, Any], bool]:
    """The school, and whether its status changed. ``reason``: why it is refused or suspended, shown to the school."""
    if status not in STATUSES:
        raise CompanyError("company.error.status")
    before = _known_school(school_id)["status"]
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE schools SET status = ?, refusal_reason = ?, updated_at = ? WHERE user_id = ?"),
            (status, companies.clean_refusal_reason(status, reason), now_iso(), int(school_id)),
        )
    return _known_school(school_id), status != before


# --- The student ----------------------------------------------------------


def _by_code(conn: Any, code: str) -> dict[str, Any]:
    """The link of the school, of one of its groups, or sent to one student (``invited``: their address is proven)."""
    if behind := school_students.behind_code(conn, code):
        school = conn.execute(
            adapt_sql("SELECT user_id, name, city, email_domains FROM schools WHERE user_id = ? AND status = ?"),
            (behind.pop("school_id"), STATUS_APPROVED),
        ).fetchone()
        if school:
            return {**dict(school), **behind}
    row = conn.execute(
        adapt_sql("SELECT user_id, name, city, email_domains FROM schools WHERE invite_code = ? AND status = ?"),
        (code, STATUS_APPROVED),
    ).fetchone()
    if not row:
        raise CompanyError("school.error.invitation", status=404)
    return {**dict(row), "group_id": 0, "group": "", "invited": 0}


def invited_by(code: str) -> dict[str, Any]:
    with connect() as conn:
        return _by_code(conn, code)


def read_invitation(code: str) -> dict[str, Any]:
    school = invited_by(code)
    return {
        "name": school["name"], "city": school["city"], "domains": school_emails.read_domains(school["email_domains"]),
        "group": school["group"],
        # Sent to this student by name: the school will know that they accepted.
        "personal": bool(school["invited"]),
    }


def school_of_student(user_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT c.user_id AS school_id, c.name, c.city, s.follow, s.group_id, s.show_name, s.found_at, s.found_by, s.joined_at
                FROM school_students s JOIN schools c ON c.user_id = s.school_id WHERE s.user_id = ?
                """
            ),
            (int(user_id),),
        ).fetchone()
    if not row:
        return None
    return {
        "name": row["name"],
        "city": row["city"],
        "show_name": bool(row["show_name"]),
        "found": bool(row["found_at"]),
        "found_by": row["found_by"],
        "joined_at": row["joined_at"],
        **school_students.seen_by_student(user_id, dict(row)),
    }


def join(
    user: dict[str, Any],
    code: str,
    show_name: bool,
    contracts: list[str],
    *,
    email: str = "",
    email_code: str = "",
    ask: bool = False,
) -> int | None:
    """Joining another school leaves the previous one. ``contracts``: what the student looks for.

    ``email``: address of the school, and the code sent to it, when the account uses another one. ``ask``: the
    student has none, the school decides. Returns the number of the school when it has to be told.
    """
    user_id = int(user["id"])
    if any(name not in CONTRACT_TYPES for name in contracts):
        raise CompanyError("auth.validation.contract")
    school = invited_by(code)
    school_id, tell = int(school["user_id"]), None
    personal = bool(school["invited"])
    ask = ask and not personal and not school_emails.owns_one(user, school)
    email_key = "" if ask or personal else school_emails.confirmed(user, school, email, email_code)
    with connect() as conn:
        if ask:
            member = conn.execute(
                adapt_sql("SELECT 1 FROM school_students WHERE user_id = ? AND school_id = ?"), (user_id, school_id)
            ).fetchone()
            if member:
                raise CompanyError("school.error.already_in")
            tell = school_id if school_requests.ask(conn, user_id, school_id, show_name, int(school["group_id"])) else None
        else:
            school_requests.enter(conn, user_id, school_id, show_name, email_key)
            school_students.arrived(conn, user_id, school)
            for table in ("school_join_codes", "school_requests"):
                conn.execute(adapt_sql(f"DELETE FROM {table} WHERE user_id = ?"), (user_id,))
        # A new account searches permanent contracts by default. A search already chosen is left alone.
        if contracts:
            wanted = wanted_contracts({"contract_types": contracts})
            conn.execute(
                adapt_sql(
                    "UPDATE users SET contract_type = ?, other_contracts = ? WHERE id = ? AND target_job_title = ''"
                ),
                (wanted[0], json.dumps(wanted[1:], ensure_ascii=False), user_id),
            )
    return tell


def update_student(
    user_id: int, *, show_name: bool | None = None, found: bool | None = None, follow: bool | None = None
) -> None:
    if follow is not None:
        school_students.set_follow(user_id, follow)
        show_name = True if follow else show_name
    elif show_name is False:
        school_students.set_follow(user_id, False)  # a follow-up without a name makes no sense
    with connect() as conn:
        if show_name is not None:
            conn.execute(
                adapt_sql("UPDATE school_students SET show_name = ? WHERE user_id = ?"), (int(show_name), int(user_id))
            )
        if found is not None:
            conn.execute(
                adapt_sql(
                    """
                    UPDATE school_students SET found_at = ?, found_by = ?, checked_at = ?,
                        searching_since = CASE WHEN found_at <> '' THEN ? ELSE searching_since END WHERE user_id = ?
                    """
                ),
                (now_iso() if found else "", BY_STUDENT if found else "", now_iso(), now_iso(), int(user_id)),
            )


def leave(user_id: int) -> None:
    school_students.set_follow(user_id, False)
    with connect() as conn:
        school_outcomes.forget(conn, user_id)
        conn.execute(adapt_sql("DELETE FROM school_students WHERE user_id = ?"), (int(user_id),))


def follow_hires(conn: Any, user_id: int) -> None:
    """After a company hired a student, or changed its mind. What the student said is kept."""
    student = conn.execute(
        adapt_sql("SELECT found_at, found_by FROM school_students WHERE user_id = ?"), (int(user_id),)
    ).fetchone()
    if not student or student["found_by"] == BY_STUDENT:
        return
    hired = bool(
        conn.execute(
            adapt_sql("SELECT 1 FROM company_applications WHERE user_id = ? AND status = 'hired' LIMIT 1"),
            (int(user_id),),
        ).fetchone()
    )
    if hired != bool(student["found_at"]):
        conn.execute(
            adapt_sql(
                """
                UPDATE school_students SET found_at = ?, found_by = ?,
                    searching_since = CASE WHEN found_at <> '' THEN ? ELSE searching_since END WHERE user_id = ?
                """
            ),
            (now_iso() if hired else "", BY_HIRE if hired else "", now_iso(), int(user_id)),
        )
