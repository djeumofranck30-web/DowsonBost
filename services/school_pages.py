"""Public page of a school. The school writes it and turns it on; nothing about its students is on it."""

from __future__ import annotations

from typing import Any

from database import adapt_sql, connect
from services.companies import STATUS_APPROVED, CompanyError, clean_website, now_iso
from services.company_showcase import count_followers, list_posts
from services.schools import COUNTRY, _known_school, get_school, region_of

PAGE_TEXTS = ("description", "trainings")
MAX_TEXT = 3000
MAX_WEBSITE = 300


def save_page(school_id: int, *, description: str, trainings: str, website: str, online: bool) -> dict[str, Any]:
    """An empty page cannot be shown."""
    _known_school(school_id)
    texts = [text.replace("\x00", "").strip()[:MAX_TEXT] for text in (description, trainings)]
    website = clean_website(website.strip()[:MAX_WEBSITE])
    if online and not texts[0]:
        raise CompanyError("school.error.page_empty")
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE schools SET description = ?, trainings = ?, website = ?, page_online = ?, updated_at = ?
                WHERE user_id = ?
                """
            ),
            (*texts, website, int(online), now_iso(), int(school_id)),
        )
    return own_page(school_id)


def _view(school: dict[str, Any]) -> dict[str, Any]:
    """Neither the contact, the SIRET nor any number of students."""
    return {
        "id": int(school["user_id"]),
        **{name: school[name] for name in ("name", "city", "website", *PAGE_TEXTS)},
        "region": region_of(school["postal_code"]) if school["country"] == COUNTRY else "",
        "country": school["country"],
    }


def is_online(school: dict[str, Any]) -> bool:
    return school["status"] == STATUS_APPROVED and bool(school["page_online"]) and bool(school["description"])


def own_page(school_id: int) -> dict[str, Any]:
    """For the school, before it is online too."""
    school = _known_school(school_id)
    return {
        "school": {**_view(school), "posts": list_posts(int(school_id), removed=True)},
        "online": is_online(school),
        "wanted": bool(school["page_online"]),
        "followers": count_followers(int(school_id)),
    }


def public_page(school_id: int) -> dict[str, Any]:
    school = get_school(school_id)
    if not school or not is_online(school):
        raise CompanyError("school.error.page_not_found", status=404)
    return {"school": {**_view(school), "posts": list_posts(int(school_id))}, "online": True}
