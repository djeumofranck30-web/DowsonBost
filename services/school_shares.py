"""Offers a school shared with its students: the school finds them again, a company reads how many schools did.

Shared outside (e-mail, group of the class), or sent: then the students who still search read it on their home
page for ``SENT_DAYS``. The school never learns who opened it, nor whose search it fits.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from auth import get_user_by_id
from database import adapt_sql, connect
from i18n import t
from job_filters import wanted_contracts
from observability import get_logger
from services import push
from services.companies import STATUS_APPROVED, CompanyError, now_iso
from services.company_offers import open_offers
from services.offer_browse import contract_of, fitting, one_page, ready_offers, title_matches
from services.offer_store import stored_offers
from services.school_students import list_groups

logger = get_logger(__name__)

MAX_SHARES = 2000
SENT_DAYS = 30


def _since(**delta: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(**delta)).replace(microsecond=0).isoformat()


def _ref(offer: dict[str, Any]) -> str:
    """An offer of a career site is known by its address, one of DowsonBost by its number."""
    return offer.get("url") or f"#{offer['id']}"


def share(school_id: int, *, offer_id: int | None = None, url: str = "") -> str:
    """Returns when it was shared. Again: the last time counts."""
    if offer_id is not None:
        if not open_offers(offer_id):
            raise CompanyError("api.offer_not_found", status=404)
        ref = _ref({"id": int(offer_id)})
    elif url.startswith(("https://", "http://")):
        ref = url
    else:
        raise CompanyError("api.offer_not_found", status=404)
    now = now_iso()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO school_shares (user_id, offer_ref, offer_id, shared_at) VALUES (?, ?, ?, ?)
                ON CONFLICT (user_id, offer_ref) DO UPDATE SET shared_at = excluded.shared_at
                """
            ),
            (int(school_id), ref, offer_id, now),
        )
        # The oldest go: a school does not come back to them.
        conn.execute(
            adapt_sql(
                """
                DELETE FROM school_shares WHERE user_id = ? AND offer_ref NOT IN (
                    SELECT offer_ref FROM school_shares WHERE user_id = ? ORDER BY shared_at DESC, offer_ref LIMIT ?
                )
                """
            ),
            (int(school_id), int(school_id), MAX_SHARES),
        )
    return now


def _group_text(school_id: int, groups: list[int] | None) -> str:
    """« ,3,5, »: only these groups. Empty: every student."""
    if not groups:
        return ""
    known = {group["id"] for group in list_groups(school_id)}
    if not set(groups) <= known:
        raise CompanyError("school.error.group", status=404)
    return "," + ",".join(str(number) for number in sorted(set(groups))) + ","


def send(
    school_id: int, *, offer_id: int | None = None, url: str = "", groups: list[int] | None = None
) -> dict[str, Any]:
    """Puts the offer on the home page of the students who still search. Returns what to tell them, see ``tell``."""
    offer = next(iter(open_offers(offer_id) if offer_id is not None else stored_offers([url])), None)
    if not offer:
        raise CompanyError("api.offer_not_found", status=404)
    group_text = _group_text(school_id, groups)
    with connect() as conn:
        school = conn.execute(
            adapt_sql(
                """
                SELECT name, (
                    SELECT COUNT(*) FROM school_students s WHERE s.school_id = c.user_id AND s.found_at = ''
                        AND (? = '' OR REPLACE(?, ',' || s.group_id || ',', '') <> ?)
                ) AS students FROM schools c WHERE user_id = ? AND status = ?
                """
            ),
            (group_text, group_text, group_text, int(school_id), STATUS_APPROVED),
        ).fetchone()
    if not school:
        raise CompanyError("company.error.not_approved", status=403)
    now = share(school_id, offer_id=offer_id, url=url)
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE school_shares SET sent_at = ?, group_ids = ? WHERE user_id = ? AND offer_ref = ?"),
            (now, group_text, int(school_id), url or _ref({"id": offer_id})),
        )
    return {"shared_at": now, "sent_at": now, "students": int(school["students"]), "offer": offer, "name": school["name"]}


def take_back(school_id: int, *, offer_id: int | None = None, url: str = "") -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM school_shares WHERE user_id = ? AND offer_ref = ?"),
            (int(school_id), url or _ref({"id": offer_id})),
        )


def _fits(offer: dict[str, Any], user: dict[str, Any]) -> bool:
    title, contract = str(offer["title"]), str(offer["contract_type"] or "")
    wanted = str(user.get("target_job_title") or "").strip()
    return (not wanted or title_matches(title, wanted)) and contract_of(title, contract) in wanted_contracts(user)


def tell(school_id: int, name: str, offer: dict[str, Any], groups: list[int] | None = None) -> None:
    """On the phone of the students who asked for the offers and whose search it fits, once a day at most.

    Run in background: never raises.
    """
    try:
        group_text = _group_text(school_id, groups)
        with connect() as conn:
            rows = conn.execute(
                adapt_sql(
                    """
                    SELECT user_id FROM school_students s WHERE school_id = ? AND found_at = '' AND told_at < ?
                        AND (? = '' OR REPLACE(?, ',' || s.group_id || ',', '') <> ?)
                        AND EXISTS (SELECT 1 FROM push_devices p WHERE p.user_id = s.user_id AND p.offers = 1)
                    """
                ),
                (int(school_id), _since(days=1), group_text, group_text, group_text),
            ).fetchall()
        for row in rows:
            user = get_user_by_id(int(row["user_id"]))
            if not user or not _fits(offer, user):
                continue
            title = t("push.school_offer", locale=str(user.get("preferred_language") or "fr"), school=name)
            company = offer["company"]
            text = f"{offer['title']} – {company['name'] if isinstance(company, dict) else company}"
            if push.send(int(user["id"]), "offers", title, text, "/"):
                with connect() as conn:
                    conn.execute(
                        adapt_sql("UPDATE school_students SET told_at = ? WHERE user_id = ?"), (now_iso(), int(user["id"]))
                    )
    except Exception:  # noqa: BLE001
        logger.exception("Students of school %s not told", school_id)


def sent_to(user: dict[str, Any]) -> dict[str, Any] | None:
    """For a student who still searches: the open offers their school sent, those that fit their search first."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT s.school_id, c.name, h.offer_ref, h.offer_id
                FROM school_students s
                JOIN schools c ON c.user_id = s.school_id AND c.status = ?
                JOIN school_shares h ON h.user_id = s.school_id AND h.sent_at >= ?
                    AND (h.group_ids = '' OR REPLACE(h.group_ids, ',' || s.group_id || ',', '') <> h.group_ids)
                WHERE s.user_id = ? AND s.found_at = '' ORDER BY h.sent_at DESC
                """
            ),
            (STATUS_APPROVED, _since(days=SENT_DAYS), int(user["id"])),
        ).fetchall()
    if not rows:
        return None
    rank = {row["offer_ref"]: place for place, row in enumerate(rows)}

    def order(offer: dict[str, Any]) -> tuple[bool, int]:
        return not _fits(offer, user), rank[_ref(offer)]

    ours = open_offers(school_id=int(rows[0]["school_id"])) if any(row["offer_id"] for row in rows) else []
    urls = [row["offer_ref"] for row in rows if not row["offer_id"]]
    elsewhere = fitting(ready_offers(stored_offers(urls)))
    found = one_page(
        sorted((offer for offer in ours if _ref(offer) in rank), key=order),
        sorted((offer for offer in elsewhere if _ref(offer.view) in rank), key=lambda offer: order(offer.view)),
        1,
        user,
    )
    return {"name": rows[0]["name"], "offers": sorted(found["offers"], key=order)} if found["offers"] else None


def mark_shared(school_id: int, offers: list[dict[str, Any]]) -> None:
    """Adds ``shared_at`` and ``sent_at`` to each offer, empty when never shared, or no longer shown to the students."""
    refs = [_ref(offer) for offer in offers]
    if not refs:
        return
    marks = ", ".join("?" for _ in refs)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(f"SELECT offer_ref, shared_at, sent_at FROM school_shares WHERE user_id = ? AND offer_ref IN ({marks})"),
            (int(school_id), *refs),
        ).fetchall()
    known = {row["offer_ref"]: row for row in rows}
    shown_since = _since(days=SENT_DAYS)
    for offer, ref in zip(offers, refs, strict=True):
        row = known.get(ref)
        offer["shared_at"] = row["shared_at"] if row else ""
        offer["sent_at"] = row["sent_at"] if row and row["sent_at"] >= shown_since else ""


def shares_of(school_id: int) -> list[dict[str, Any]]:
    """For the export of the data of a school."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT offer_ref AS offer, shared_at, sent_at FROM school_shares WHERE user_id = ? ORDER BY shared_at DESC"),
            (int(school_id),),
        ).fetchall()
    return [dict(row) for row in rows]
