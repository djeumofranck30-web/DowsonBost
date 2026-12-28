"""Companies and schools that a candidate can look up by name, city or activity.

A company is there once approved, a school only if it shows its page (``services.school_pages``).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from database import adapt_sql, connect
from job_filters import normalize_text
from services.companies import STATUS_APPROVED
from services.company_showcase import COMPANY, SCHOOL
from services.schools import COUNTRY, region_of

KINDS = (COMPANY, SCHOOL)
PAGE_SIZE = 20


def _companies() -> list[dict[str, Any]]:
    """Those with open offers first."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT c.user_id AS id, c.name, c.logo, c.city, c.country, c.sector,
                    (SELECT COUNT(*) FROM company_offers o WHERE o.user_id = c.user_id AND o.status = 'published'
                        AND (o.closes_on = '' OR o.closes_on >= ?)) AS offers
                FROM companies c WHERE c.status = '{STATUS_APPROVED}'
                """
            ),
            (date.today().isoformat(),),
        ).fetchall()
    return [{"kind": COMPANY, **dict(row), "trainings": "", "region": ""} for row in rows]


def listed_schools(country: str) -> list[dict[str, Any]]:
    return [school for school in _schools() if school["country"] == country]


def _schools() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            f"""
            SELECT user_id AS id, name, city, postal_code, country, trainings FROM schools
            WHERE status = '{STATUS_APPROVED}' AND page_online = 1 AND description <> ''
            """
        ).fetchall()
    return [
        {
            "kind": SCHOOL, **{key: row[key] for key in ("id", "name", "city", "trainings")},
            "region": region_of(row["postal_code"]) if row["country"] == COUNTRY else "",
            "logo": "", "country": row["country"], "sector": "", "offers": 0,
        }
        for row in rows
    ]


def search(text: str = "", kind: str = "", page: int = 1) -> dict[str, Any]:
    """Every word of ``text`` must be found, without accents or capitals."""
    found = [*(_companies() if kind != SCHOOL else []), *(_schools() if kind != COMPANY else [])]
    words = normalize_text(text).split()
    if words:
        texts = ("name", "city", "country", "sector", "trainings", "region")
        found = [one for one in found if all(word in normalize_text(" ".join(one[key] for key in texts)) for word in words)]
    found.sort(key=lambda one: (not one["offers"], normalize_text(one["name"]), one["id"]))
    start = (page - 1) * PAGE_SIZE
    return {"total": len(found), "page_size": PAGE_SIZE, "results": found[start : start + PAGE_SIZE]}
