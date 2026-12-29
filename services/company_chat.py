"""Chat between a company and a candidate. The company writes first; the candidate can block it."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from auth import get_user_by_id
from constants import SUPPORT_MESSAGE_MAX_LEN
from database import adapt_sql, connect
from i18n import t
from services.companies import STATUS_APPROVED, CompanyError, get_company, now_iso
from services.company_offers import candidate_reachable, get_offer, require_approved, short_name

COMPANY = "company"
CANDIDATE = "candidate"
# Enough for a recruiter, not for a mass mailing.
MAX_NEW_CONVERSATIONS_PER_DAY = 50

_OWNER = {COMPANY: "company_id", CANDIDATE: "user_id"}
_READ = {COMPANY: "company_read_id", CANDIDATE: "candidate_read_id"}


def _clean(body: str) -> str:
    text = str(body or "").replace("\x00", "").strip()[:SUPPORT_MESSAGE_MAX_LEN]
    if not text:
        raise CompanyError("company.error.empty_message")
    return text


def _conversation(side: str, owner_id: int, conversation_id: int) -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute(
            adapt_sql(f"SELECT * FROM company_conversations WHERE id = ? AND {_OWNER[side]} = ?"),
            (int(conversation_id), int(owner_id)),
        ).fetchone()
    if not row:
        raise CompanyError("api.conversation_not_found", status=404)
    return dict(row)


def start_conversation(company_id: int, candidate_id: int, offer_id: int | None = None) -> int:
    """Id of the only conversation between the two, created the first time."""
    require_approved(company_id)
    candidate_reachable(company_id, candidate_id)
    if offer_id is not None:
        get_offer(company_id, offer_id)
    pair = (int(candidate_id), int(company_id))
    since = (datetime.now(timezone.utc) - timedelta(days=1)).replace(microsecond=0).isoformat()
    find = adapt_sql("SELECT id FROM company_conversations WHERE user_id = ? AND company_id = ?")
    with connect() as conn:
        row = conn.execute(find, pair).fetchone()
        if not row:
            today = conn.execute(
                adapt_sql("SELECT COUNT(*) AS n FROM company_conversations WHERE company_id = ? AND created_at > ?"),
                (int(company_id), since),
            ).fetchone()
            if int(today["n"]) >= MAX_NEW_CONVERSATIONS_PER_DAY:
                raise CompanyError("company.error.too_many_conversations", status=429)
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO company_conversations (user_id, company_id, offer_id, created_at)
                    VALUES (?, ?, ?, ?) ON CONFLICT (user_id, company_id) DO NOTHING
                    """
                ),
                (*pair, offer_id, now_iso()),
            )
            row = conn.execute(find, pair).fetchone()
        elif offer_id is not None:
            conn.execute(
                adapt_sql("UPDATE company_conversations SET offer_id = ? WHERE id = ?"), (offer_id, row["id"])
            )
    return int(row["id"])


def invite(company_id: int, candidate_id: int, offer_id: int, message: str, author_id: int | None = None) -> dict[str, Any]:
    """Asks a candidate to apply, once per offer. The message goes to their conversation."""
    text = _clean(message)
    require_approved(company_id)
    offer = get_offer(company_id, offer_id)
    if offer["status"] != "published" or offer["expired"]:
        raise CompanyError("company.error.offer_not_open")
    pair = (int(candidate_id), int(offer_id))
    with connect() as conn:
        for table, problem in (
            ("company_applications", "company.error.candidate_applied"),
            ("company_invitations", "company.error.already_invited"),
        ):
            if conn.execute(adapt_sql(f"SELECT 1 FROM {table} WHERE user_id = ? AND offer_id = ?"), pair).fetchone():
                raise CompanyError(problem)
    conversation_id = start_conversation(company_id, candidate_id, offer_id)
    if _conversation(COMPANY, company_id, conversation_id)["blocked"]:
        raise CompanyError("company.error.blocked", status=403)
    with connect() as conn:
        added = conn.execute(
            adapt_sql(
                """
                INSERT INTO company_invitations (user_id, company_id, offer_id, created_at)
                VALUES (?, ?, ?, ?) ON CONFLICT (user_id, offer_id) DO NOTHING
                """
            ),
            (int(candidate_id), int(company_id), int(offer_id), now_iso()),
        ).rowcount
    if not added:
        raise CompanyError("company.error.already_invited")
    send_message(COMPANY, company_id, conversation_id, text, author_id)
    return {"conversation_id": conversation_id, "title": offer["title"]}


def invite_several(
    company_id: int, candidate_ids: list[int], offer_id: int, message: str, author_id: int | None = None
) -> tuple[str, list[int]]:
    """Title of the offer, and the candidates who got the message, with their own first name for ``{prenom}``.

    Skips those already invited, who applied meanwhile or cannot be written to. Says why when nobody could be.
    """
    title, invited, problem = "", [], None
    for candidate_id in dict.fromkeys(candidate_ids):
        names = str((get_user_by_id(candidate_id) or {}).get("full_name") or "").split()
        text = message.replace("{prenom}", names[0] if names else "").replace(" ,", ",")
        try:
            title = invite(company_id, candidate_id, offer_id, text, author_id)["title"]
            invited.append(candidate_id)
        except CompanyError as exc:
            problem = exc
            if exc.status == 429:  # as many as allowed in a day
                break
    if problem and not invited:
        raise problem
    return title, invited


def send_message(
    side: str, owner_id: int, conversation_id: int, body: str, author_id: int | None = None
) -> dict[str, Any]:
    """Returns who to tell by e-mail: only for the first unread message, not for each one.

    ``author_id``: the recruiter who writes for the company.
    """
    text = _clean(body)
    if side == COMPANY:
        require_approved(owner_id)
    space = _conversation(side, owner_id, conversation_id)
    if space["blocked"]:
        raise CompanyError("company.error.blocked", status=403)
    if side == CANDIDATE and (get_company(space["company_id"]) or {}).get("status") != STATUS_APPROVED:
        raise CompanyError("company.error.not_reading", status=403)  # suspended: it cannot open the message
    other = CANDIDATE if side == COMPANY else COMPANY
    with connect() as conn:
        waiting = conn.execute(
            adapt_sql("SELECT 1 FROM company_messages WHERE conversation_id = ? AND sender = ? AND id > ? LIMIT 1"),
            (space["id"], side, space[_READ[other]]),
        ).fetchone()
        conn.execute(
            adapt_sql(
                """
                INSERT INTO company_messages (conversation_id, sender, body, created_at, author_id)
                VALUES (?, ?, ?, ?, ?)
                """
            ),
            (space["id"], side, text, now_iso(), author_id),
        )
    return {"notify": None if waiting else int(space[_OWNER[other]])}


def read_messages(
    side: str, owner_id: int, conversation_id: int, *, mark: bool = True, reader_id: int | None = None
) -> list[dict[str, Any]]:
    """Whole conversation; opening it marks it read.

    For the company, ``author`` is the recruiter who wrote a message and ``mine`` tells whether it is
    ``reader_id``. The candidate only ever sees the company.
    """
    space = _conversation(side, owner_id, conversation_id)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT m.id, m.sender, m.body, m.created_at, m.removed, m.author_id, u.full_name AS author
                FROM company_messages m LEFT JOIN users u ON u.id = m.author_id
                WHERE m.conversation_id = ? ORDER BY m.id
                """
            ),
            (space["id"],),
        ).fetchall()
        last = int(rows[-1]["id"]) if rows else 0
        if mark and last > int(space[_READ[side]]):
            conn.execute(
                adapt_sql(f"UPDATE company_conversations SET {_READ[side]} = ? WHERE id = ?"), (last, space["id"])
            )
    return [
        {
            "id": row["id"],
            "sender": row["sender"],
            "body": _shown(row["body"], row["removed"]),
            "created_at": row["created_at"],
            "removed": bool(row["removed"]),
            **(
                {"author": row["author"] or "", "mine": reader_id is not None and row["author_id"] == int(reader_id)}
                if side == COMPANY and row["sender"] == COMPANY
                else {}
            ),
        }
        for row in rows
    ]


def _shown(body: str | None, removed: Any) -> str:
    return t("company.message_removed") if removed else body or ""


def list_conversations(side: str, owner_id: int) -> list[dict[str, Any]]:
    other = CANDIDATE if side == COMPANY else COMPANY
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT k.id, k.user_id, k.company_id, k.offer_id, k.blocked, k.created_at,
                    c.name AS company, u.full_name, o.title AS offer_title,
                    m.body AS last_body, m.removed AS last_removed, m.created_at AS last_at,
                    (SELECT COUNT(*) FROM company_messages x
                     WHERE x.conversation_id = k.id AND x.sender = '{other}' AND x.id > k.{_READ[side]}) AS unread,
                    (SELECT COUNT(*) FROM company_applications a
                     WHERE a.user_id = k.user_id AND a.company_id = k.company_id) AS applied
                FROM company_conversations k
                JOIN companies c ON c.user_id = k.company_id
                JOIN users u ON u.id = k.user_id
                LEFT JOIN company_offers o ON o.id = k.offer_id
                LEFT JOIN company_messages m ON m.id = (
                    SELECT MAX(id) FROM company_messages WHERE conversation_id = k.id
                )
                WHERE k.{_OWNER[side]} = ?
                ORDER BY COALESCE(m.created_at, k.created_at) DESC, k.id DESC
                """
            ),
            (int(owner_id),),
        ).fetchall()
    conversations = []
    for row in rows:
        if side == CANDIDATE and not row["last_body"]:
            continue  # opened by a company that has written nothing yet
        name = row["full_name"] if row["applied"] else short_name(row["full_name"])
        conversations.append(
            {
                "id": int(row["id"]),
                "name": name if side == COMPANY else row["company"],
                "offer_id": row["offer_id"],
                "offer_title": row["offer_title"] or "",
                "blocked": bool(row["blocked"]),
                "last_body": _shown(row["last_body"], row["last_removed"]),
                "last_at": row["last_at"] or row["created_at"],
                "unread": int(row["unread"]),
            }
        )
    return conversations


def unread_count(side: str, owner_id: int) -> int:
    other = CANDIDATE if side == COMPANY else COMPANY
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT COUNT(*) AS n FROM company_messages m
                JOIN company_conversations k ON k.id = m.conversation_id
                WHERE k.{_OWNER[side]} = ? AND m.sender = '{other}' AND m.id > k.{_READ[side]}
                """
            ),
            (int(owner_id),),
        ).fetchone()
    return int(row["n"])


def set_blocked(user_id: int, conversation_id: int, blocked: bool) -> None:
    space = _conversation(CANDIDATE, user_id, conversation_id)
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE company_conversations SET blocked = ? WHERE id = ?"), (int(blocked), space["id"])
        )
