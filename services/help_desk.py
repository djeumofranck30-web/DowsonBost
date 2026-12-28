"""Follow-up of the requests sent to the team: subject, state, who deals with it, and how fast it goes.

A request is a conversation of ``services.support``. Its state moves by itself: an answer of the team makes it
``answered``, a new message of the person opens it again.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from config import get_admin_emails
from database import adapt_sql, connect, database_backend, existing_columns
from persistence import get_support_conversation, init_persistence_tables
from services.companies import CompanyError, now_iso

OPEN, PROGRESS, ANSWERED, RESOLVED = "open", "progress", "answered", "resolved"
STATUSES = {OPEN: "Nouvelle", PROGRESS: "En cours", ANSWERED: "Répondue", RESOLVED: "Réglée"}
TO_DO = (OPEN, PROGRESS)
CATEGORIES = {
    "account": "Compte et connexion",
    "cv": "CV et analyse",
    "offers": "Offres et candidatures",
    "organisation": "Entreprise ou école",
    "privacy": "Données personnelles",
    "bug": "Problème technique",
    "other": "Autre",
}
SUBJECT_LENGTH = 120
NOTE_LENGTH = 2000
# An answer nobody came back on.
DAYS_BEFORE_RESOLVED = 10
FIGURES_DAYS = 30

_COLUMNS = ("subject", "category", "status", "assigned_to", "first_reply_at", "resolved_at", "helpful")


def ensure_help_desk_tables(conn: Any) -> None:
    """After the support tables."""
    known = existing_columns(conn, "support_conversations")
    for name in _COLUMNS:
        if name not in known:
            default = OPEN if name == "status" else ""
            conn.execute(f"ALTER TABLE support_conversations ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
    if "urgent" not in known:
        conn.execute("ALTER TABLE support_conversations ADD COLUMN urgent INTEGER NOT NULL DEFAULT 0")
    if "status" not in known:
        # The conversations from before: the team had the last word, or never opened a request.
        conn.execute(
            """
            UPDATE support_conversations SET status = 'answered' WHERE COALESCE((
                SELECT m.sender_role FROM support_messages m WHERE m.conversation_id = support_conversations.id
                ORDER BY m.id DESC LIMIT 1
            ), 'admin') = 'admin'
            """
        )
    number = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS support_notes (
            id {number},
            conversation_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            author TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS support_notes_conversation_idx ON support_notes (conversation_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS support_conversations_status_idx ON support_conversations (status)")


def _clean(text: str, limit: int) -> str:
    return text.replace("\x00", "").strip()[:limit]


def _set(conversation_id: int, **values: Any) -> None:
    names = ", ".join(f"{name} = ?" for name in values)
    with connect() as conn:
        conn.execute(
            adapt_sql(f"UPDATE support_conversations SET {names} WHERE id = ?"), (*values.values(), int(conversation_id))
        )


def describe(conversation_id: int, subject: str, category: str) -> None:
    """What the person wrote when opening the request."""
    if category not in CATEGORIES:
        raise CompanyError("support.error.category")
    _set(conversation_id, subject=" ".join(_clean(subject, SUBJECT_LENGTH).split()), category=category)


def after_user_message(conversation_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql(
                "UPDATE support_conversations SET status = CASE WHEN assigned_to <> '' THEN 'progress' ELSE 'open' END,"
                " resolved_at = '', helpful = '' WHERE id = ?"
            ),
            (int(conversation_id),),
        )


def after_admin_message(conversation_id: int, admin_email: str) -> None:
    """Whoever answers first takes the request."""
    with connect() as conn:
        conn.execute(
            adapt_sql(
                "UPDATE support_conversations SET status = 'answered', resolved_at = '',"
                " assigned_to = CASE WHEN assigned_to = '' THEN ? ELSE assigned_to END,"
                " first_reply_at = CASE WHEN first_reply_at = '' THEN ? ELSE first_reply_at END WHERE id = ?"
            ),
            (admin_email, now_iso(), int(conversation_id)),
        )


def close_by_user(user_id: int, conversation_id: int, solved: bool) -> dict[str, Any]:
    """« C'est réglé », or « J'ai encore besoin d'aide » which puts the request back in the list."""
    request = get_support_conversation(int(conversation_id), user_id=int(user_id))
    if not request:
        raise CompanyError("api.conversation_not_found", status=404)
    if solved:
        _set(conversation_id, status=RESOLVED, resolved_at=now_iso(), helpful="yes")
    else:
        after_user_message(conversation_id)
        _set(conversation_id, helpful="no")
    return get_support_conversation(int(conversation_id)) or {}


def helpers() -> list[str]:
    """Who can deal with a request."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT email FROM admin_members WHERE role IN ('manager', 'support') AND password_hash <> ''"
        ).fetchall()
    return sorted({*get_admin_emails(), *(str(row["email"]) for row in rows)})


def follow(conversation_id: int, changes: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Changes made by the team. Returns the request, and the line of the journal."""
    request = get_support_conversation(int(conversation_id))
    if not request:
        raise CompanyError("api.conversation_not_found", status=404)
    values: dict[str, Any] = {}
    said = []
    status = changes.get("status")
    if status is not None:
        if status not in STATUSES:
            raise CompanyError("État inconnu.")
        values |= {"status": status, "resolved_at": now_iso() if status == RESOLVED else ""}
        said.append(f"état : {STATUSES[status]}")
    if changes.get("assigned_to") is not None:
        helper = str(changes["assigned_to"]).strip().lower()
        if helper and helper not in helpers():
            raise CompanyError("Cette personne ne peut pas traiter les demandes.")
        values["assigned_to"] = helper
        if helper and status is None and request["status"] == OPEN:
            values["status"] = PROGRESS  # the person sees that somebody deals with it
        said.append(f"confiée à {helper}" if helper else "confiée à personne")
    if changes.get("urgent") is not None:
        values["urgent"] = int(bool(changes["urgent"]))
        said.append("urgente" if values["urgent"] else "non urgente")
    if changes.get("category") is not None:
        if changes["category"] not in CATEGORIES:
            raise CompanyError("support.error.category")
        values["category"] = changes["category"]
        said.append(f"sujet : {CATEGORIES[changes['category']]}")
    if values:
        _set(conversation_id, **values)
    return get_support_conversation(int(conversation_id)) or {}, ", ".join(said)


def add_note(conversation_id: int, author: str, body: str) -> None:
    """Only for the team: the person never reads it here."""
    request = get_support_conversation(int(conversation_id))
    body = _clean(body, NOTE_LENGTH)
    if not request:
        raise CompanyError("api.conversation_not_found", status=404)
    if not body:
        raise CompanyError("Écrivez la note avant de l’enregistrer.")
    with connect() as conn:
        conn.execute(
            adapt_sql(
                "INSERT INTO support_notes (conversation_id, user_id, author, body, created_at) VALUES (?, ?, ?, ?, ?)"
            ),
            (int(conversation_id), int(request["user_id"]), author, body, now_iso()),
        )


def notes(conversation_id: int) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT id, author, body, created_at FROM support_notes WHERE conversation_id = ? ORDER BY id"),
            (int(conversation_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def _hours(start: str, end: str) -> float:
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 3600


def figures(now: datetime | None = None) -> dict[str, Any]:
    init_persistence_tables()
    since = ((now or datetime.now(timezone.utc)) - timedelta(days=FIGURES_DAYS)).replace(microsecond=0).isoformat()
    # A conversation opened by the team, or without any message, waits for nobody.
    asked = "EXISTS (SELECT 1 FROM support_messages m WHERE m.conversation_id = c.id)"
    with connect() as conn:
        counts = {status: 0 for status in STATUSES} | {
            str(row["status"]): int(row["n"])
            for row in conn.execute(
                f"SELECT status, COUNT(*) AS n FROM support_conversations c WHERE {asked} GROUP BY status"
            ).fetchall()
        }
        recent = conn.execute(
            adapt_sql(
                f"SELECT created_at, first_reply_at, helpful FROM support_conversations c"
                f" WHERE created_by = 'user' AND created_at >= ? AND {asked}"
            ),
            (since,),
        ).fetchall()
    delays = [_hours(row["created_at"], row["first_reply_at"]) for row in recent if row["first_reply_at"]]
    votes = [row["helpful"] for row in recent if row["helpful"]]
    return {
        "counts": counts,
        "to_do": sum(counts[status] for status in TO_DO),
        "received": len(recent),
        "first_reply_hours": round(median(delays), 1) if delays else None,
        "helpful_percent": round(100 * votes.count("yes") / len(votes)) if votes else None,
        "days": FIGURES_DAYS,
    }


def resolve_forgotten(conn: Any, now: datetime) -> int:
    """Answered a while ago, without any news since."""
    cutoff = (now - timedelta(days=DAYS_BEFORE_RESOLVED)).replace(microsecond=0).isoformat()
    return conn.execute(
        adapt_sql(
            "UPDATE support_conversations SET status = 'resolved', resolved_at = ? WHERE status = 'answered'"
            " AND created_at < ? AND NOT EXISTS (SELECT 1 FROM support_messages m"
            " WHERE m.conversation_id = support_conversations.id AND m.created_at >= ?)"
        ),
        (now.replace(microsecond=0).isoformat(), cutoff, cutoff),
    ).rowcount
