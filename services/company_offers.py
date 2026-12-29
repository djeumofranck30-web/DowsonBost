"""Offers posted by companies, the candidates who match them, and applications."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from typing import Any

from auth import SEARCH_STATUSES, get_user_by_id
from currencies import clean_pay, known_currency, pay_period
from database import adapt_sql, connect, database_backend
from job_filters import CONTRACT_TYPES, WORK_MODES, wanted_contracts
from persistence import _json_dumps, _json_loads, get_active_cv_document
from services.accessibility import clean_accommodations
from services.ats_match import DIPLOMA_LEVELS, build_candidate, evaluate, ruled_out
from services.candidate_index import active_cvs, visible_candidates, visible_rows
from services.candidate_profile import LANGUAGE_LEVELS, application_view, company_view, load_background
from services.companies import STATUS_APPROVED, CompanyError, company_card, get_company, now_iso
from services.company_images import check_owner, delete_if_unused, list_photos
from services.company_showcase import page_content
from services.cv_files import delete_unused_cv_files
from services.interviews import attach_interviews, close
from services.offer_checks import CHECKING, keep_reasons, look
from services.offer_questions import (
    attach_tests,
    clean_hiring,
    for_candidate,
    read_answers,
    work_permit_answer,
    read_hiring,
    save_hiring,
    test_details,
)
from services.schools import follow_hires
from services.skills import LANGUAGES
from services.travel import journeys
from world_geo import COUNTRY_OPTIONS, normalize_country_name

OFFER_STATUSES = ("draft", "published", "closed")
APPLICATION_STATUSES = ("received", "shortlisted", "interview", "hired", "rejected")
MAX_OFFERS_PER_COMPANY = 200
MAX_RESULTS = 100
MAX_SKILLS = 30
MAX_APPLICATION_MESSAGE = 2000
MAX_REVIEWS_A_DAY = 5
# Each one sends an e-mail, one after the other. Same number in GroupActions.tsx.
MAX_REJECTED_TOGETHER = 100
MAX_OPENINGS = 999


NO_PAY = {"pay_min": 0, "pay_max": 0, "pay_currency": "", "pay_period": "year"}


def _skill_list(values: Any) -> list[str]:
    unique: dict[str, str] = {}
    for value in values or []:
        skill = " ".join(str(value).replace("\x00", "").split())[:60]
        if skill:
            unique.setdefault(skill.lower(), skill)
    return list(unique.values())[:MAX_SKILLS]


def _number(value: Any, highest: int) -> int:
    try:
        return max(0, min(highest, int(value or 0)))
    except (TypeError, ValueError):
        return 0


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").replace("\x00", "").split())[:limit]


def clean_criteria(data: dict[str, Any]) -> dict[str, Any]:
    """Job, place and ATS filters: shared by an offer and by a free search."""
    contract = str(data.get("contract_type") or "")
    mode = str(data.get("work_mode") or "")
    diploma = str(data.get("min_diploma") or "none")
    country = normalize_country_name(str(data.get("country") or "")) if data.get("country") else ""
    if contract and contract not in CONTRACT_TYPES:
        raise CompanyError("company.error.contract")
    if country and country not in COUNTRY_OPTIONS:
        raise CompanyError("company.error.country")
    level = str(data.get("language_level") or "")
    required = _skill_list(data.get("required_skills"))
    known = {skill.lower() for skill in required}
    return {
        "title": _text(data.get("title"), 160),
        "contract_type": contract,
        "work_mode": mode if mode in WORK_MODES and mode != "tous" else "",
        "country": country,
        "region": _text(data.get("region"), 100),
        "department_code": _text(data.get("department_code"), 60),
        "city": _text(data.get("city"), 100),
        "required_skills": required,
        "preferred_skills": [s for s in _skill_list(data.get("preferred_skills")) if s.lower() not in known],
        "min_experience_years": _number(data.get("min_experience_years"), 40),
        "min_diploma": diploma if diploma in DIPLOMA_LEVELS else "none",
        "languages": [name for name in LANGUAGES if name in (data.get("languages") or [])],
        "language_level": level if level in LANGUAGE_LEVELS else "",
        "certifications": _skill_list(data.get("certifications")),
        "min_score": _number(data.get("min_score"), 100),
        "strict_filters": bool(data.get("strict_filters")),
    }


def clean_search(data: dict[str, Any]) -> dict[str, Any]:
    """Criteria of a free search, with the filters an offer does not have."""
    try:
        available_by = date.fromisoformat(str(data.get("available_by") or "")).isoformat()
    except ValueError:
        available_by = ""
    return {
        **clean_criteria(data),
        "available_by": available_by,
        "confirmed_only": bool(data.get("confirmed_only")),
        "available_only": bool(data.get("available_only")),
    }


def _salary(data: dict[str, Any]) -> dict[str, Any]:
    """``salary_``: in euros per year, to compare the offers. ``pay_``: as the company wrote it, in another currency."""
    currency = known_currency(data.get("pay_currency"))
    if currency in ("", "EUR"):
        salary = {key: _number(data.get(key), 1_000_000) for key in ("salary_min", "salary_max")}
        return {**salary, **NO_PAY, "pay_currency": currency}
    (low, low_euros), (high, high_euros) = (clean_pay(data.get(key), currency) for key in ("pay_min", "pay_max"))
    return {
        "salary_min": low_euros, "salary_max": high_euros,
        "pay_min": low, "pay_max": high, "pay_currency": currency, "pay_period": pay_period(currency),
    }


def _clean_offer(data: dict[str, Any]) -> tuple[dict[str, Any], str]:
    offer = clean_criteria(data)
    offer["description"] = str(data.get("description") or "").replace("\x00", "").strip()[:12000]
    offer.update(_salary(data))
    offer["open_abroad"] = bool(data.get("open_abroad"))
    # How many people it hires.
    offer["openings"] = _number(data.get("openings"), MAX_OPENINGS) or 1
    offer["accommodations"] = clean_accommodations(data.get("accommodations"))
    if len(offer["title"]) < 2:
        raise CompanyError("company.error.title")
    if any(offer[high] and offer[high] < offer[low] for low, high in (("salary_min", "salary_max"), ("pay_min", "pay_max"))):
        raise CompanyError("company.error.salary")
    closes_on = str(data.get("closes_on") or "").strip()
    if closes_on:
        try:
            closes_on = date.fromisoformat(closes_on).isoformat()
        except ValueError as exc:
            raise CompanyError("company.error.closes_on") from exc
    return offer, closes_on


def _check_publishable(offer: dict[str, Any], closes_on: str) -> None:
    if len(offer["description"]) < 50:
        raise CompanyError("company.error.description")
    if not offer["required_skills"]:
        raise CompanyError("company.error.skills")
    if not offer["contract_type"] or not offer["country"]:
        raise CompanyError("company.error.contract_country")
    if not offer["city"] and offer["work_mode"] != "remote":
        raise CompanyError("company.error.city")
    if closes_on and closes_on < date.today().isoformat():
        raise CompanyError("company.error.closes_on")


def _offer_from_row(row: Any) -> dict[str, Any]:
    return {
        **{"language_level": "", "certifications": [], "accommodations": [], "open_abroad": False, "openings": 1, **NO_PAY},  # missing from the older offers
        **_json_loads(row["offer_json"], {}),
        "id": int(row["id"]),
        "company_id": int(row["user_id"]),
        "status": row["status"],
        # Published, but no longer shown to candidates.
        "expired": row["status"] == "published" and bool(row["closes_on"]) and row["closes_on"] < date.today().isoformat(),
        "closes_on": row["closes_on"],
        "image": row["image"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "published_at": row["published_at"],
    }


def _figures(row: Any) -> dict[str, Any]:
    """For the company only: ``_offer_from_row`` is also what candidates read."""
    from services.company_offer_closing import closes_automatically_on

    return {
        "views": int(row["views"]),
        "schools": int(row["schools"]),
        "from_schools": int(row["from_schools"]),
        "days_to_hire": row["days_to_hire"],
        # Why it waits for the administrator, see ``offer_checks``.
        "check_reasons": _json_loads(row["check_reasons"], []) if row["status"] == CHECKING else [],
        "auto_closes_on": closes_automatically_on(row),
        # The company was told that it closes soon.
        "closing_soon": bool(row["closing_notice_at"]) and row["status"] == "published" and not row["closes_on"],
    }


# Schools that shared the offer with their students, and applications of these students: how many, never which ones.
_SCHOOLS = f"""
    (SELECT COUNT(*) FROM school_shares h JOIN schools s ON s.user_id = h.user_id
     WHERE h.offer_id = o.id AND s.status = '{STATUS_APPROVED}') AS schools,
    (SELECT COUNT(*) FROM company_applications a WHERE a.offer_id = o.id AND a.from_school = 1) AS from_schools
"""


def get_offer(company_id: int, offer_id: int) -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute(
            adapt_sql(f"SELECT o.*, {_SCHOOLS} FROM company_offers o WHERE o.id = ? AND o.user_id = ?"),
            (int(offer_id), int(company_id)),
        ).fetchone()
    if not row:
        raise CompanyError("api.offer_not_found", status=404)
    return {**_offer_from_row(row), **_figures(row), **read_hiring(offer_id)}


def list_offers(company_id: int) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT o.*, {_SCHOOLS},
                    (SELECT COUNT(*) FROM company_applications a WHERE a.offer_id = o.id) AS applications,
                    (SELECT COUNT(*) FROM company_applications a
                     WHERE a.offer_id = o.id AND a.status = 'received' AND a.seen_at IS NULL) AS new_applications,
                    (SELECT COUNT(*) FROM company_applications a
                     WHERE a.offer_id = o.id AND a.status = 'hired') AS hired
                FROM company_offers o WHERE o.user_id = ? ORDER BY o.id DESC
                """
            ),
            (int(company_id),),
        ).fetchall()
    return [
        {
            **_offer_from_row(row),
            **_figures(row),
            "applications": int(row["applications"]),
            "new_applications": int(row["new_applications"]),
            "hired": int(row["hired"]),
        }
        for row in rows
    ]


def _cleared_text(conn: Any, offer_id: int | None) -> str:
    row = conn.execute(
        adapt_sql("SELECT cleared_text FROM company_offers WHERE id = ?"), (int(offer_id or 0),)
    ).fetchone()
    return row["cleared_text"] if row else ""


def save_offer(company_id: int, data: dict[str, Any], status: str, offer_id: int | None = None) -> dict[str, Any]:
    """Create or change an offer. Only a complete one can be published.

    ``image``: token of a picture, "" to remove it, None to leave it as it is. The same for ``questions``, ``test``
    and ``openings``. An offer that looks like a fraud waits for the administrator instead of going online.
    """
    if status not in OFFER_STATUSES:
        raise CompanyError("company.error.status")
    before = get_offer(company_id, offer_id) if offer_id is not None else None
    if before and data.get("openings") is None:
        data = {**data, "openings": before["openings"]}
    offer, closes_on = _clean_offer(data)
    if status == "published":
        _check_publishable(offer, closes_on)
    now = now_iso()
    if before and before["status"] == "removed":  # by the administrator, see ``reports``
        raise CompanyError("company.error.offer_removed", status=403)
    hiring = read_hiring(offer_id or 0)
    hiring = clean_hiring(
        hiring["questions"] if data.get("questions") is None else data["questions"],
        hiring["test"] if data.get("test") is None else data["test"],
    )
    old_image = before["image"] if before else ""
    image = old_image if data.get("image") is None else str(data["image"])
    with connect() as conn:
        if image and image != old_image:
            check_owner(conn, company_id, image)
        found: list[str] = []
        if status == "published":
            found = look(conn, company_id, offer, hiring, _cleared_text(conn, offer_id))
            status = CHECKING if found else status
        if before is None:
            count = conn.execute(
                adapt_sql("SELECT COUNT(*) AS n FROM company_offers WHERE user_id = ?"), (int(company_id),)
            ).fetchone()
            if int(count["n"]) >= MAX_OFFERS_PER_COMPANY:
                raise CompanyError("company.error.too_many_offers")
            row = conn.execute(
                adapt_sql(
                    """
                    INSERT INTO company_offers
                        (user_id, status, title, offer_json, closes_on, created_at, updated_at, published_at,
                         image)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id
                    """
                ),
                (
                    int(company_id), status, offer["title"], _json_dumps(offer), closes_on, now, now,
                    now if status == "published" else "", image,
                ),
            ).fetchone()
            offer_id = int(row["id"])
        else:
            published_at = before["published_at"]
            if status == "published" and before["status"] != "published":
                published_at = now
            if closes_on or published_at != before["published_at"]:
                conn.execute(
                    adapt_sql("UPDATE company_offers SET renewed_at = '', closing_notice_at = '' WHERE id = ?"),
                    (int(offer_id),),
                )
            conn.execute(
                adapt_sql(
                    """
                    UPDATE company_offers
                    SET status = ?, title = ?, offer_json = ?, closes_on = ?, updated_at = ?, published_at = ?,
                        image = ?
                    WHERE id = ? AND user_id = ?
                    """
                ),
                (
                    status, offer["title"], _json_dumps(offer), closes_on, now, published_at, image,
                    int(offer_id), int(company_id),
                ),
            )
        if old_image != image:
            delete_if_unused(conn, old_image)
        save_hiring(conn, int(offer_id), hiring)
        keep_reasons(conn, int(offer_id), found)
    return get_offer(company_id, int(offer_id))


def delete_offer(company_id: int, offer_id: int) -> None:
    """An offer with applications can only be closed: candidates still follow it."""
    offer = get_offer(company_id, offer_id)
    with connect() as conn:
        used = conn.execute(
            adapt_sql("SELECT 1 FROM company_applications WHERE offer_id = ? LIMIT 1"), (int(offer_id),)
        ).fetchone()
        if used:
            raise CompanyError("company.error.offer_used")
        conn.execute(
            adapt_sql("UPDATE company_conversations SET offer_id = NULL WHERE offer_id = ?"), (int(offer_id),)
        )
        for table in ("company_invitations", "company_saved_offers", "school_shares", "offer_proposals"):
            conn.execute(adapt_sql(f"DELETE FROM {table} WHERE offer_id = ?"), (int(offer_id),))
        conn.execute(adapt_sql("DELETE FROM company_offers WHERE id = ?"), (int(offer_id),))
        delete_if_unused(conn, offer["image"])


# --- Candidate side -------------------------------------------------------


_OFFER_COLUMNS = (
    "offer_json", "status", "closes_on", "image", "created_at", "updated_at", "published_at", "user_id",
)
_COMPANY_COLUMNS = ("name", "sector", "size", "city", "country", "website", "description", "logo")
# Offers online already read, by number: (version, offer with its company card). Every candidate reads them all.
_MAX_READ = 5000
_read_offers: dict[int, tuple[str, dict[str, Any]]] = {}


# The whole list, shared this long as long as no offer comes, leaves or is changed.
_LIST_SEC = 5
_whole_list: tuple[tuple[Any, ...], float, list[dict[str, Any]]] | None = None


def clear_read_offers() -> None:
    global _whole_list
    _whole_list = None
    _read_offers.clear()


def _offer_version_sql() -> str:
    """One text that changes with what candidates see of the offer."""
    columns = [f"o.{name}" for name in _OFFER_COLUMNS] + [f"c.{name}" for name in _COMPANY_COLUMNS]
    text = " || '|' || ".join(f"COALESCE(CAST({name} AS TEXT), '')" for name in columns)
    return f"md5({text})" if database_backend() == "postgres" else text


_ONLINE = f"""
    FROM company_offers o JOIN companies c ON c.user_id = o.user_id
    WHERE o.status = 'published' AND c.status = '{STATUS_APPROVED}' AND (o.closes_on = '' OR o.closes_on >= ?)
"""


def _state_of_offers() -> tuple[Any, ...]:
    """Read each time, it costs little: an offer withdrawn or a company suspended changes it at once."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT COUNT(*) AS offers, SUM(o.id) AS numbers, MAX(o.published_at) AS published,
                    MAX(o.updated_at) AS changed, MAX(c.updated_at) AS company_changed {_ONLINE}
                """
            ),
            (date.today().isoformat(),),
        ).fetchone()
    return tuple(row[name] for name in ("offers", "numbers", "published", "changed", "company_changed"))


def _every_open_offer() -> list[dict[str, Any]]:
    """``open_offers`` without any choice, for the lists. To open an offer or apply, ask for it by number."""
    global _whole_list
    state, known = _state_of_offers(), _whole_list
    if known is None or known[0] != state or time.monotonic() - known[1] >= _LIST_SEC:
        known = (state, time.monotonic(), _read_open_offers())
        _whole_list = known
    return [dict(offer) for offer in known[2]]


def open_offers(
    offer_id: int | None = None, company_id: int | None = None, school_id: int | None = None
) -> list[dict[str, Any]]:
    """Published offers of approved companies, with the company card. ``school_id``: those it sent to its students."""
    if offer_id is None and company_id is None and school_id is None:
        return _every_open_offer()
    return _read_open_offers(offer_id, company_id, school_id)


def _read_open_offers(
    offer_id: int | None = None, company_id: int | None = None, school_id: int | None = None
) -> list[dict[str, Any]]:
    clause, values = "", []
    for column, value in (("o.id", offer_id), ("o.user_id", company_id)):
        if value is not None:
            clause += f" AND {column} = ?"
            values.append(int(value))
    if school_id is not None:
        clause += " AND o.id IN (SELECT offer_id FROM school_shares WHERE user_id = ? AND sent_at <> '')"
        values.append(int(school_id))
    today = date.today().isoformat()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT o.id, {_offer_version_sql()} AS version {_ONLINE} {clause}
                ORDER BY o.published_at DESC
                """
            ),
            (today, *values),
        ).fetchall()
        known = {int(row["id"]): _read_offers.get(int(row["id"])) for row in rows}
        found = {
            int(row["id"]): kept[1]
            for row in rows
            if (kept := known[int(row["id"])]) and kept[0] == row["version"]
        }
        changed = {int(row["id"]): str(row["version"]) for row in rows if int(row["id"]) not in found}
        if changed:
            marks = ", ".join("?" for _ in changed)
            for row in conn.execute(
                adapt_sql(
                    f"""
                    SELECT o.*, c.name, c.sector, c.size, c.city, c.country, c.website, c.description, c.logo
                    FROM company_offers o JOIN companies c ON c.user_id = o.user_id WHERE o.id IN ({marks})
                    """
                ),
                tuple(changed),
            ).fetchall():
                number = int(row["id"])
                found[number] = {**_offer_from_row(row), "company": company_card(dict(row))}
                if len(_read_offers) >= _MAX_READ:
                    _read_offers.clear()
                _read_offers[number] = (changed[number], found[number])
    return [dict(found[int(row["id"])]) for row in rows if int(row["id"]) in found]


# What anyone can read of an offer: not the score nor the filters that sort the candidates.
_PUBLIC_OFFER_FIELDS = (
    "id", "title", "description", "contract_type", "work_mode", "country", "region", "city",
    "salary_min", "salary_max", "pay_min", "pay_max", "pay_currency", "pay_period", "required_skills", "preferred_skills", "min_experience_years", "min_diploma",
    "languages", "language_level", "certifications", "accommodations", "open_abroad", "openings", "image", "published_at", "closes_on",
)


def public_view(offer: dict[str, Any]) -> dict[str, Any]:
    return {key: offer.get(key) for key in _PUBLIC_OFFER_FIELDS}


def public_offer(offer_id: int) -> dict[str, Any]:
    offers = open_offers(offer_id)
    if not offers:
        raise CompanyError("api.offer_not_found", status=404)
    return {"offer": public_view(offers[0]), "company": offers[0]["company"]}


def add_view(offer_id: int) -> None:
    """One more view, for an offer that is open."""
    with connect() as conn:
        conn.execute(
            adapt_sql(
                f"""
                UPDATE company_offers SET views = views + 1
                WHERE id = ? AND status = 'published' AND (closes_on = '' OR closes_on >= ?)
                    AND user_id IN (SELECT user_id FROM companies WHERE status = '{STATUS_APPROVED}')
                """
            ),
            (int(offer_id), date.today().isoformat()),
        )


def company_page(company_id: int, *, owner: bool = False) -> dict[str, Any]:
    """Public page of a company. Before the approval, only its ``owner`` can see it."""
    company = get_company(company_id)
    approved = bool(company) and company["status"] == STATUS_APPROVED
    if not company or not (approved or owner):
        raise CompanyError("company.error.page_not_found", status=404)
    return {
        "company": {
            **company_card(company), "banner": company["banner"], "photos": list_photos(company_id),
            **page_content(company),
        },
        "offers": [public_view(offer) for offer in open_offers(company_id=company_id)],
        "online": approved,
    }


def require_page(company_id: int) -> None:
    company = get_company(company_id)
    if not company or company["status"] != STATUS_APPROVED:
        raise CompanyError("company.error.page_not_found", status=404)


def candidate_of(user: dict[str, Any]) -> dict[str, Any]:
    # Compared with every offer: the score of a place is only computed once.
    return {**build_candidate(user, get_active_cv_document(int(user["id"]))), "places": {}}


def offers_for_candidate(user: dict[str, Any]) -> dict[str, Any]:
    """Offers that match the candidate: invitations first, then the best scores."""
    candidate = candidate_of(user)
    invited = {item["offer_id"] for item in invitations_of_candidate(int(user["id"])) if not item["blocked"]}
    applied = {item["offer_id"]: item["status"] for item in applications_of_candidate(int(user["id"]))}
    travel_to = journeys(int(user["id"]))
    found = []
    for offer in open_offers():
        # Most offers are ruled out by the wishes alone: the CV is only compared with the others.
        if offer["id"] not in invited and ruled_out(offer, candidate):
            continue
        match = evaluate(offer, candidate)
        if match["eligible"] or offer["id"] in invited:
            status = applied.get(offer["id"], "")
            found.append({**offer, "match": match, "application_status": status, "invited": offer["id"] in invited, "travel": travel_to(offer)})
    found.sort(key=lambda o: (o["invited"] and not o["application_status"], o["match"]["score"]), reverse=True)
    return {"offers": found[:MAX_RESULTS], "profile_ready": candidate["has_background"]}


def invitations_of_candidate(user_id: int) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT i.offer_id, i.created_at, o.title, c.name AS company, COALESCE(k.blocked, 0) AS blocked
                FROM company_invitations i
                JOIN company_offers o ON o.id = i.offer_id
                JOIN companies c ON c.user_id = i.company_id
                LEFT JOIN company_conversations k ON k.user_id = i.user_id AND k.company_id = i.company_id
                WHERE i.user_id = ? ORDER BY i.created_at DESC
                """
            ),
            (int(user_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def _wrote_about(user_id: int, offer: dict[str, Any]) -> bool:
    with connect() as conn:
        return bool(
            conn.execute(
                adapt_sql("SELECT 1 FROM company_conversations WHERE user_id = ? AND offer_id = ?"),
                (int(user_id), offer["id"]),
            ).fetchone()
        )


def offer_for_candidate(user: dict[str, Any], offer_id: int) -> dict[str, Any]:
    """Any open offer. ``can_apply``: it matches what the company asks for, or the company wrote about it."""
    offers = open_offers(offer_id)
    if not offers:
        raise CompanyError("api.offer_not_found", status=404)
    offer = offers[0]
    candidate = candidate_of(user)
    match = evaluate(offer, candidate)
    invited = any(i["offer_id"] == offer["id"] and not i["blocked"] for i in invitations_of_candidate(int(user["id"])))
    applied = [a for a in applications_of_candidate(int(user["id"])) if a["offer_id"] == offer["id"]]
    return {
        **public_view(offer),
        "company_id": offer["company_id"],
        "company": offer["company"],
        "match": match,
        "travel": journeys(int(user["id"]))(offer),
        "application_status": applied[0]["status"] if applied else "",
        "invited": invited,
        "profile_ready": candidate["has_background"],
        "can_apply": match["can_apply"] or invited or _wrote_about(int(user["id"]), offer),
        **for_candidate(offer["id"]),
    }


def _check_review_limit(user_id: int) -> None:
    since = (datetime.fromisoformat(now_iso()) - timedelta(days=1)).isoformat()
    with connect() as conn:
        asked = conn.execute(
            adapt_sql(
                "SELECT COUNT(*) AS n FROM company_applications WHERE user_id = ? AND asked_review = 1 AND created_at >= ?"
            ),
            (int(user_id), since),
        ).fetchone()
    if int(asked["n"]) >= MAX_REVIEWS_A_DAY:
        raise CompanyError("company.error.review_limit", status=429, count=MAX_REVIEWS_A_DAY)


def apply_to_offer(
    user: dict[str, Any], offer_id: int, message: str = "", *, review: bool = False,
    answers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Send the profile, the CV (file and text) and a message to the company. Returns the offer.

    ``review``: the score is too low, and the candidate asks that a person reads the file all the same. A
    calculation alone must not close a job to somebody (GDPR, article 22).
    """
    offer = offer_for_candidate(user, offer_id)
    cv_text = str((get_active_cv_document(int(user["id"])) or {}).get("extracted_text") or "")
    if not cv_text and not candidate_of(user)["has_background"]:
        raise CompanyError("company.error.no_cv")
    asked_review = not offer["can_apply"]
    if asked_review:
        if not review:
            raise CompanyError("company.error.criteria", status=403)
        _check_review_limit(int(user["id"]))
    answered = work_permit_answer(answers or {}) + read_answers(offer["id"], answers or {})
    now = now_iso()
    with connect() as conn:
        added = conn.execute(
            adapt_sql(
                """
                INSERT INTO company_applications
                    (user_id, company_id, offer_id, score, match_json, cv_text, message, cv_file_id,
                     from_school, asked_review, answers_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?,
                    (SELECT MAX(id) FROM cv_files WHERE user_id = ? AND is_active = 1),
                    (SELECT COUNT(*) FROM school_students m
                     JOIN schools s ON s.user_id = m.school_id AND s.status = ?
                     JOIN school_shares h ON h.user_id = m.school_id AND h.offer_id = ?
                     WHERE m.user_id = ?), ?, ?, ?, ?)
                ON CONFLICT (user_id, offer_id) DO NOTHING RETURNING id
                """
            ),
            (
                int(user["id"]), offer["company_id"], offer["id"], offer["match"]["score"],
                _json_dumps(offer["match"]), cv_text,
                message.replace("\x00", "").strip()[:MAX_APPLICATION_MESSAGE], int(user["id"]),
                STATUS_APPROVED, offer["id"], int(user["id"]), int(asked_review), _json_dumps(answered), now, now,
            ),
        ).fetchone()
    if not added:
        raise CompanyError("company.error.already_applied")
    return {**offer, "application_id": int(added["id"])}


def withdraw_application(user_id: int, application_id: int) -> int:
    """Deletes the copy of the CV the company had. Returns the number of the company."""
    with connect() as conn:
        removed = conn.execute(
            adapt_sql("DELETE FROM company_applications WHERE id = ? AND user_id = ? RETURNING company_id"),
            (int(application_id), int(user_id)),
        ).fetchone()
        delete_unused_cv_files(conn)
    if not removed:
        raise CompanyError("company.error.application", status=404)
    return int(removed["company_id"])


def applications_of_candidate(user_id: int) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT a.id, a.offer_id, a.company_id, a.status, a.created_at, a.message, a.from_school, o.title, c.name AS company
                FROM company_applications a
                JOIN company_offers o ON o.id = a.offer_id
                JOIN companies c ON c.user_id = a.company_id
                WHERE a.user_id = ? ORDER BY a.id DESC
                """
            ),
            (int(user_id),),
        ).fetchall()
    return attach_tests("user_id", user_id, attach_interviews("user_id", user_id, [dict(row) for row in rows]))


def set_search_status(user_id: int, status: str) -> None:
    if status not in SEARCH_STATUSES:
        raise CompanyError("company.error.status")
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE users SET search_status = ? WHERE id = ?"), (status, int(user_id)))


def set_visibility(user_id: int, visible: bool) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE users SET visible_to_companies = ? WHERE id = ?"), (int(visible), int(user_id))
        )


# --- Company side ---------------------------------------------------------


def require_approved(company_id: int) -> dict[str, Any]:
    company = get_company(company_id)
    if not company or company["status"] != STATUS_APPROVED:
        raise CompanyError("company.error.not_approved", status=403)
    return company


def short_name(full_name: str) -> str:
    """"Jeanne Martin" -> "Jeanne M.": the full name comes with an application."""
    parts = str(full_name or "").split()
    return f"{parts[0]} {parts[-1][0].upper()}." if len(parts) > 1 else "".join(parts)


def _candidate_card(candidate: dict[str, Any], match: dict[str, Any]) -> dict[str, Any]:
    """No contact detail, CV text or exact address: only what helps to choose whom to write to."""
    user = candidate["user"]
    return {
        "id": int(user["id"]),
        "name": short_name(user["full_name"]),
        "title": user.get("target_job_title") or "",
        "experience_level": user.get("experience_level") or "",
        "contract_types": wanted_contracts(user),
        "search_status": user["search_status"],
        "work_mode": user.get("work_mode") or "tous",
        "places": [*(user.get("selected_cities") or []), *(user.get("admin_regions") or [])][:3]
        or list(user.get("selected_countries") or [])[:3],
        "diploma": candidate["diploma"],
        "languages": candidate["languages"],
        "skills": candidate["skills"][:12],
        "profile": company_view(user["background"]),
        "match": match,
    }


def _matching_candidates(
    company_id: int, criteria: dict[str, Any], rows: list[Any] | None = None
) -> Iterator[tuple[dict, dict, int | None]]:
    """(candidate, match, conversation) of those who agreed to be found.

    The wishes in the profile rule most of them out: only the other CVs are read.
    """
    require_approved(company_id)
    for candidate, conversation_id in visible_candidates(company_id, criteria, rows):
        match = evaluate(criteria, candidate)
        if match["eligible"]:
            yield candidate, match, conversation_id


def _offers_by_candidate(table: str, company_id: int) -> dict[int, list[int]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(f"SELECT user_id, offer_id FROM {table} WHERE company_id = ?"), (int(company_id),)
        ).fetchall()
    offers: dict[int, list[int]] = {}
    for row in rows:
        offers.setdefault(int(row["user_id"]), []).append(int(row["offer_id"]))
    return offers


def search_candidates(company_id: int, criteria: dict[str, Any]) -> list[dict[str, Any]]:
    """Candidates who agreed to be found, best first."""
    found = list(_matching_candidates(company_id, criteria))
    found.sort(
        key=lambda item: (item[1]["score"], item[0]["user"].get("search_status") == "available"), reverse=True
    )
    invited = _offers_by_candidate("company_invitations", company_id)
    applied = _offers_by_candidate("company_applications", company_id)
    return [
        {
            **_candidate_card(candidate, match),
            "conversation_id": conversation_id,
            "invited_offers": invited.get(int(candidate["user"]["id"]), []),
            "applied_offers": applied.get(int(candidate["user"]["id"]), []),
        }
        for candidate, match, conversation_id in found[:MAX_RESULTS]
    ]


def count_candidates(company_id: int, data: dict[str, Any]) -> int:
    """How many the search would find with the offer being written."""
    criteria = {**clean_criteria(data), **_salary(data)}
    return sum(1 for _ in _matching_candidates(company_id, criteria))


def count_to_invite(company_id: int, offers: list[dict[str, Any]]) -> list[int]:
    """For each offer, how many match it and never heard from the company nor applied to it."""
    if not offers:
        return []
    known = {
        *_offers_by_candidate("company_invitations", company_id),
        *_offers_by_candidate("company_applications", company_id),
    }
    new = [
        row for row in visible_rows(company_id) if row["conversation_id"] is None and int(row["id"]) not in known
    ]
    return [sum(1 for _ in _matching_candidates(company_id, offer, new)) for offer in offers]


def _application_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "offer_id": int(row["offer_id"]),
        "offer_title": row["title"],
        "candidate_id": int(row["user_id"]),
        "name": row["full_name"],
        "status": row["status"],
        "score": int(row["score"]),
        "seen": bool(row["seen_at"]) or row["status"] != "received",
        "asked_review": bool(row["asked_review"]),
        # Answers to the questions of the offer that are not the ones hoped for: for a person to weigh.
        "unexpected": sum(1 for one in _json_loads(row["answers_json"], []) if one["ok"] is False),
        "created_at": row["created_at"],
    }


_APPLICATIONS_SQL = """
    SELECT a.*, o.title, u.full_name, u.email, u.phone, u.portfolio_url, u.target_job_title,
        u.skills_text, u.diplomas_text, u.experiences_text, u.background_json, f.kind AS cv_file
    FROM company_applications a
    LEFT JOIN cv_files f ON f.id = a.cv_file_id AND f.user_id = a.user_id
    JOIN company_offers o ON o.id = a.offer_id
    JOIN users u ON u.id = a.user_id
    WHERE a.company_id = ?
"""


def list_applications(company_id: int, offer_id: int) -> list[dict[str, Any]]:
    get_offer(company_id, offer_id)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(f"{_APPLICATIONS_SQL} AND a.offer_id = ? ORDER BY a.score DESC, a.id"),
            (int(company_id), int(offer_id)),
        ).fetchall()
    applications = attach_interviews("company_id", company_id, [_application_from_row(row) for row in rows])
    return attach_tests("company_id", company_id, applications)


def applications_since(company_id: int, since: str, offer_id: int | None = None) -> list[dict[str, Any]]:
    """For a recruitment software: those that changed after a moment, the oldest change first."""
    clause, values = "", [int(company_id)]
    if offer_id is not None:
        clause, values = " AND a.offer_id = ?", [int(company_id), int(offer_id)]
    if since:
        try:
            moment = datetime.fromisoformat(since.replace("Z", "+00:00").replace(" ", "+"))
        except ValueError as exc:
            raise CompanyError("company.error.since") from exc
        moment = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
        clause += " AND a.updated_at > ?"
        values.append(moment.astimezone(timezone.utc).replace(microsecond=0).isoformat())
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(f"{_APPLICATIONS_SQL}{clause} ORDER BY a.updated_at, a.id LIMIT 1000"), tuple(values)
        ).fetchall()
    return [{**_application_from_row(row), "updated_at": row["updated_at"]} for row in rows]


def get_application(company_id: int, application_id: int) -> dict[str, Any]:
    """Full file of one applicant: contact details, message, CV and criteria. ``cv_file``: "pdf", "docx" or ""."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql(f"{_APPLICATIONS_SQL} AND a.id = ?"), (int(company_id), int(application_id))
        ).fetchone()
    if not row:
        raise CompanyError("company.error.application", status=404)
    details = ("email", "phone", "portfolio_url", "target_job_title", "skills_text", "diplomas_text",
               "experiences_text", "cv_text", "message", "cv_file")
    return {
        **_application_from_row(row),
        **{key: row[key] or "" for key in details},
        "background": application_view(load_background(row["background_json"], dict(row))),
        "match": json.loads(row["match_json"] or "{}"),
        "answers": _json_loads(row["answers_json"], []),
        "test": test_details(application_id),
    }


def mark_application_seen(application_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE company_applications SET seen_at = ? WHERE id = ? AND seen_at IS NULL"),
            (now_iso(), int(application_id)),
        )


def _update_days_to_hire(conn: Any, offer_id: int) -> None:
    """Set by the first hire, and removed when nobody is hired any more.

    Kept on the offer: applications are deleted after a while, and publishing again changes the date.
    """
    offer = conn.execute(
        adapt_sql(
            """
            SELECT published_at, days_to_hire,
                (SELECT COUNT(*) FROM company_applications a WHERE a.offer_id = o.id AND a.status = 'hired') AS hired
            FROM company_offers o WHERE o.id = ?
            """
        ),
        (int(offer_id),),
    ).fetchone()
    days = offer["days_to_hire"]
    if not offer["hired"]:
        days = None
    elif days is None and offer["published_at"]:
        days = max(0, (datetime.fromisoformat(now_iso()) - datetime.fromisoformat(offer["published_at"])).days)
    conn.execute(adapt_sql("UPDATE company_offers SET days_to_hire = ? WHERE id = ?"), (days, int(offer_id)))


def set_application_status(company_id: int, application_id: int, status: str) -> dict[str, Any] | None:
    """Returns the application when its status changed: the candidate is told."""
    if status not in APPLICATION_STATUSES:
        raise CompanyError("company.error.status")
    application = get_application(company_id, application_id)
    if application["status"] == status:
        return None
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE company_applications SET status = ?, updated_at = ? WHERE id = ?"),
            (status, now_iso(), int(application_id)),
        )
        if "hired" in (status, application["status"]):
            _update_days_to_hire(conn, application["offer_id"])
            follow_hires(conn, application["candidate_id"])
    if status in ("hired", "rejected"):
        close(application_id)
    return application


# From which steps an application can be moved with others. Those already decided stay as they are.
_MOVED_FROM = {
    "shortlisted": ("received",),
    "hired": ("received", "shortlisted", "interview"),
    "rejected": ("received", "shortlisted", "interview"),
}


def move_applications(
    company_id: int, offer_id: int, application_ids: list[int], status: str
) -> tuple[str, dict[int, int]]:
    """Title of the offer, and the applications really moved with the candidate to tell.

    Skips those already further, for instance hired or rejected meanwhile by a colleague.
    """
    if status not in _MOVED_FROM:
        raise CompanyError("company.error.status")
    offer = get_offer(company_id, offer_id)
    if not application_ids:
        return offer["title"], {}
    marks, steps = (", ".join("?" for _ in values) for values in (application_ids, _MOVED_FROM[status]))
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                UPDATE company_applications SET status = ?, updated_at = ?
                WHERE company_id = ? AND offer_id = ? AND id IN ({marks}) AND status IN ({steps})
                RETURNING id, user_id
                """
            ),
            (status, now_iso(), int(company_id), int(offer_id), *application_ids, *_MOVED_FROM[status]),
        ).fetchall()
        moved = {int(row["id"]): int(row["user_id"]) for row in rows}
        if status == "hired" and moved:
            _update_days_to_hire(conn, offer_id)
            for candidate_id in moved.values():
                follow_hires(conn, candidate_id)
    if status in ("hired", "rejected"):
        for application_id in moved:
            close(application_id)
    return offer["title"], moved


def finish_offer(company_id: int, offer_id: int, application_ids: list[int]) -> tuple[str, dict[int, int]]:
    """The job is filled: the offer closes and the chosen applications are rejected. See ``move_applications``."""
    title, rejected = move_applications(company_id, offer_id, application_ids, "rejected")
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE company_offers SET status = 'closed', updated_at = ?
                WHERE id = ? AND user_id = ? AND status = 'published'
                """
            ),
            (now_iso(), int(offer_id), int(company_id)),
        )
    return title, rejected


def candidate_reachable(company_id: int, candidate_id: int) -> dict[str, Any]:
    """The candidate, when they agreed to be found or applied to this company."""
    user = get_user_by_id(int(candidate_id))
    if user and user["account_type"] == "candidate":
        if user["visible_to_companies"] and user["search_status"] != "closed" and not user["blocked_at"]:
            return user
        with connect() as conn:
            if conn.execute(
                adapt_sql("SELECT 1 FROM company_applications WHERE user_id = ? AND company_id = ? LIMIT 1"),
                (int(candidate_id), int(company_id)),
            ).fetchone():
                return user
    raise CompanyError("company.error.candidate", status=404)
