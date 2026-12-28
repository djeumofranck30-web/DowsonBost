"""What each recruiter of a company may do.

The account that created the company does everything. A colleague is ``full`` (everything but the legal details,
the public page and the team), ``offers`` (only the offers entrusted to them, and those they create) or ``read``
(sees everything, changes nothing). Checked in one place, ``api.deps.current_company``, from the address of the
request: a new route is closed by default to those it does not concern.
"""

from __future__ import annotations

from typing import Any

from database import adapt_sql, connect, database_backend, existing_columns
from services.companies import CompanyError

OWNER, FULL, OFFERS, READ = "owner", "full", "offers", "read"
ROLES = (FULL, OFFERS, READ)

# Writing that changes nothing for the company: their own settings, and a search sent as a form.
_OWN_WRITES = ("/company/me", "/company/week", "/company/candidates/search", "/company/candidates/count")
# Closed to someone who only follows some offers.
_WHOLE_COMPANY = ("/company/pool", "/company/import-offers", "/company/reviews")


def ensure_role_columns(conn: Any) -> None:
    guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
    for table in ("company_members", "company_team_invitations"):
        if "role" not in existing_columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {guard}role TEXT NOT NULL DEFAULT '{FULL}'")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS company_member_offers (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            offer_id INTEGER NOT NULL REFERENCES company_offers(id) ON DELETE CASCADE,
            PRIMARY KEY (user_id, offer_id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS company_member_offers_offer_idx ON company_member_offers (offer_id)")


def clean_role(role: str) -> str:
    if role not in ROLES:
        raise CompanyError("company.error.status")
    return role


def is_limited(user: dict[str, Any]) -> bool:
    return user.get("company_role") == OFFERS


def entrusted(user_id: int) -> set[int]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT offer_id FROM company_member_offers WHERE user_id = ?"), (int(user_id),)
        ).fetchall()
    return {int(row["offer_id"]) for row in rows}


def entrust(conn: Any, user_id: int, offer_id: int) -> None:
    conn.execute(
        adapt_sql("INSERT INTO company_member_offers (user_id, offer_id) VALUES (?, ?) ON CONFLICT DO NOTHING"),
        (int(user_id), int(offer_id)),
    )


def entrust_own(user: dict[str, Any], offer_id: int) -> None:
    """An offer created by a limited recruiter is theirs to follow."""
    if is_limited(user):
        with connect() as conn:
            entrust(conn, int(user["id"]), offer_id)


def set_role(company_id: int, member_id: int, role: str, offer_ids: list[int]) -> None:
    clean_role(role)
    with connect() as conn:
        if not conn.execute(
            adapt_sql("UPDATE company_members SET role = ? WHERE user_id = ? AND company_id = ?"),
            (role, int(member_id), int(company_id)),
        ).rowcount:
            raise CompanyError("company.error.member", status=404)
        conn.execute(adapt_sql("DELETE FROM company_member_offers WHERE user_id = ?"), (int(member_id),))
        if role == OFFERS and offer_ids:
            marks = ", ".join("?" for _ in offer_ids)
            for row in conn.execute(
                adapt_sql(f"SELECT id FROM company_offers WHERE user_id = ? AND id IN ({marks})"),
                (int(company_id), *(int(number) for number in offer_ids)),
            ).fetchall():
                entrust(conn, member_id, int(row["id"]))


# --- Each request ---------------------------------------------------------


def _offers_of_candidate(conn: Any, company_id: int, candidate_id: int) -> set[int]:
    rows = conn.execute(
        adapt_sql(
            """
            SELECT offer_id FROM company_applications WHERE company_id = ? AND user_id = ?
            UNION SELECT offer_id FROM company_invitations WHERE company_id = ? AND user_id = ?
            """
        ),
        (int(company_id), int(candidate_id)) * 2,
    ).fetchall()
    return {int(row["offer_id"]) for row in rows}


def _offers_concerned(company_id: int, values: dict[str, Any]) -> set[int] | None:
    """Offers behind the numbers of an address. None: the address names none."""
    with connect() as conn:
        if "offer_id" in values:
            return {int(values["offer_id"])}
        if "application_id" in values:
            rows = conn.execute(
                adapt_sql("SELECT offer_id FROM company_applications WHERE id = ? AND company_id = ?"),
                (int(values["application_id"]), int(company_id)),
            ).fetchall()
            return {int(row["offer_id"]) for row in rows}
        if "note_id" in values:
            rows = conn.execute(
                adapt_sql(
                    """
                    SELECT a.offer_id FROM company_application_notes n
                    JOIN company_applications a ON a.id = n.application_id WHERE n.id = ? AND n.company_id = ?
                    """
                ),
                (int(values["note_id"]), int(company_id)),
            ).fetchall()
            return {int(row["offer_id"]) for row in rows}
        if "conversation_id" in values:
            row = conn.execute(
                adapt_sql("SELECT user_id, offer_id FROM company_conversations WHERE id = ? AND company_id = ?"),
                (int(values["conversation_id"]), int(company_id)),
            ).fetchone()
            if not row:
                return set()
            about = {int(row["offer_id"])} if row["offer_id"] else set()
            return about | _offers_of_candidate(conn, company_id, int(row["user_id"]))
    return None


def check(user: dict[str, Any], method: str, path: str, values: dict[str, Any]) -> None:
    role = user.get("company_role", OWNER)
    if role == READ and method not in ("GET", "HEAD") and path not in _OWN_WRITES:
        raise CompanyError("company.error.read_only", status=403)
    if role == OFFERS:
        if path.startswith(_WHOLE_COMPANY):
            raise CompanyError("company.error.owner_only", status=403)
        numbers = {key: int(value) for key, value in values.items() if str(value).isdecimal()}
        offers = _offers_concerned(int(user["company_id"]), numbers)
        if offers is not None and not offers & entrusted(int(user["id"])):
            raise CompanyError("api.offer_not_found", status=404)


def check_offer(user: dict[str, Any], offer_id: int | None) -> None:
    """For an offer named in the body of a request."""
    if is_limited(user) and (offer_id is None or int(offer_id) not in entrusted(int(user["id"]))):
        raise CompanyError("api.offer_not_found", status=404)


def only_theirs(user: dict[str, Any], rows: list[dict[str, Any]], key: str = "id") -> list[dict[str, Any]]:
    """The rows about an offer entrusted to this recruiter; all of them for the others."""
    if not is_limited(user):
        return rows
    mine = entrusted(int(user["id"]))
    return [row for row in rows if row[key] in mine]


def conversations_of(user: dict[str, Any], conversations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not is_limited(user):
        return conversations
    mine = entrusted(int(user["id"]))
    company_id = int(user["company_id"])
    return [
        one for one in conversations if (_offers_concerned(company_id, {"conversation_id": one["id"]}) or set()) & mine
    ]


def not_concerned(conn: Any, company_id: int, offer_ids: set[int]) -> set[int]:
    """Colleagues limited to other offers: they are not written to about these."""
    rows = conn.execute(
        adapt_sql(
            """
            SELECT m.user_id, o.offer_id FROM company_members m
            LEFT JOIN company_member_offers o ON o.user_id = m.user_id
            WHERE m.company_id = ? AND m.role = ?
            """
        ),
        (int(company_id), OFFERS),
    ).fetchall()
    limited = {int(row["user_id"]) for row in rows}
    return limited - {int(row["user_id"]) for row in rows if row["offer_id"] in offer_ids}


def offers_with(company_id: int, candidate_id: int) -> set[int]:
    with connect() as conn:
        return _offers_of_candidate(conn, company_id, candidate_id)
