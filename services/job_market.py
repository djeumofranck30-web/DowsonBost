"""What the offers say of a job: the pay by place, and the skills asked for that the candidate does not show.

Both come from the offers of the site, those of its companies and those collected on the career sites, never from
an outside study: each figure is given with the number of offers behind it, and none under five.
"""

from __future__ import annotations

from statistics import quantiles
from typing import Any

from constants import OFFER_STORE_FRESH_HOURS
from database import adapt_sql, connect
from france_geo import find_region_for_department_code
from currencies import pay_currency, pay_period
from job_filters import infer_job_salary_min, normalize_text
from services.ats_match import build_candidate
from services.company_offers import open_offers
from services.directory import listed_schools
from services.offer_browse import _PLACES, _word_groups, contract_of, place_fits, title_matches
from services.offer_store import _ago, store_enabled
from services.skills import mentions

ENOUGH = 5
_MAX_READ = 4000
# Their pay follows other rules: the scales of the law, or a price by day.
_OTHER_PAY = ("Alternance", "Stage", "Freelance", "Bénévolat")


def _collected(title: str, code: str) -> list[dict[str, Any]]:
    """Fresh offers of the career sites for this job, with their text."""
    groups = _word_groups(title)
    if not store_enabled() or not groups:
        return []
    named = " AND ".join("(" + " OR ".join("o.title_words LIKE ?" for _ in names) + ")" for names in groups)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT o.title, o.location, o.area, o.contract_type, o.description FROM job_offers o
                WHERE o.country = ? AND {named} AND EXISTS (
                    SELECT 1 FROM offer_links l JOIN offer_sources s ON s.source_key = l.source_key
                    WHERE l.offer_key = o.offer_key AND s.collected_at >= ?
                ) ORDER BY o.published_at DESC LIMIT {_MAX_READ}
                """
            ),
            (code.upper(), *(f"%{name}%" for names in groups for name in names), _ago(hours=OFFER_STORE_FRESH_HOURS)),
        ).fetchall()
    return [dict(row) for row in rows if title_matches(str(row["title"]), title)]


def _figures(found: list[tuple[int, str, str]], place: str) -> dict[str, Any] | None:
    pays = sorted(pay for pay, where, _ in found if place_fits(where, place))
    if len(pays) < ENOUGH:
        return None
    low, middle, high = quantiles(pays, n=4, method="inclusive")
    return {"low": round(low, -2), "median": round(middle, -2), "high": round(high, -2), "offers": len(pays)}


def salaries(title: str, place: str, country: str) -> dict[str, Any]:
    """The middle half of the yearly pay before tax. ``scope``: the place asked for, its region, or the country."""
    from job_providers import country_code

    found: list[tuple[int, str, str]] = []
    for offer in open_offers():
        low, high = int(offer["salary_min"] or 0), int(offer["salary_max"] or 0)
        if offer["country"] == country and low and offer["contract_type"] not in _OTHER_PAY and title_matches(offer["title"], title):
            where = f"{offer.get('city') or ''} {offer.get('region') or ''}"
            found.append((round((low + high) / 2) if high else low, where, str(offer.get("region") or "")))
    code = country_code(country)
    # Below: a mistake of reading. A year of pay is worth less in the countries paid by month.
    least = 1_000 if pay_period(pay_currency(code)) == "month" else 12_000
    for job in _collected(title, code) if code else []:
        if contract_of(str(job["title"]), str(job["contract_type"])) in _OTHER_PAY:
            continue
        pay = infer_job_salary_min(job, country)
        if pay and pay >= least:
            area = str(job["area"])
            found.append((pay, f"{job['location']} {_PLACES.get(area, '')}", find_region_for_department_code(area)))
    region = next((region for _, where, region in found if region and place.strip() and place_fits(where, place)), "")
    scopes = [("place", place.strip()), ("region", region), ("country", "")]
    answer = {"country": country, "scope": "", "figures": None}
    for scope, wanted in scopes:
        if (wanted or scope == "country") and (figures := _figures(found, wanted)):
            answer.update(scope=scope, figures=figures, region=region)
            break
    return {**answer, "cities": _best_places(found)}


def _best_places(found: list[tuple[int, str, str]]) -> list[dict[str, Any]]:
    """Regions with enough offers, the best paid first."""
    by_region: dict[str, list[int]] = {}
    for pay, _, region in found:
        if region:
            by_region.setdefault(region, []).append(pay)
    lines = [
        {"place": region, "median": round(quantiles(pays, n=2, method="inclusive")[0], -2), "offers": len(pays)}
        for region, pays in by_region.items() if len(pays) >= ENOUGH
    ]
    return sorted(lines, key=lambda line: -line["median"])[:8]


def _asked_skills(user_id: int, title: str, country: str) -> list[list[str]]:
    """Skills of each offer read: those of the companies of the site, and those of the candidate's own analyses."""
    offers = [
        [*offer["required_skills"], *offer["preferred_skills"]]
        for offer in open_offers()
        if offer["country"] == country and title_matches(offer["title"], title)
    ]
    from persistence import _json_loads

    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT job_key, job_json, match_json FROM analysis_results WHERE user_id = ? ORDER BY id DESC LIMIT 300
                """
            ),
            (int(user_id),),
        ).fetchall()
    seen: set[str] = set()
    for row in rows:
        if row["job_key"] in seen:
            continue
        seen.add(row["job_key"])
        if not title_matches(str(_json_loads(row["job_json"], {}).get("title") or ""), title):
            continue
        read = _json_loads(row["match_json"], {}).get("analyse_competences") or {}
        asked = [str(name) for key in ("offre_obligatoires", "offre_souhaitees", "offre_technos") for name in read.get(key) or []]
        if asked:
            offers.append(asked)
    return offers


def skills_to_learn(user: dict[str, Any], cv: dict[str, Any] | None, title: str, country: str) -> dict[str, Any]:
    """The skills most often asked for, apart from those the profile and the CV already show."""
    title = title.strip() or str(user.get("target_job_title") or "")
    offers = _asked_skills(int(user["id"]), title, country) if title else []
    text = build_candidate(user, cv)["text"]
    counts: dict[str, list[Any]] = {}
    for asked in offers:
        # The same skill twice in one offer counts once. A sentence is not a skill to look for.
        for key, name in {normalize_text(name): name for name in asked if 1 < len(name) <= 45}.items():
            same = next((known for known in counts if mentions(known, key) and mentions(key, known)), key)
            counts.setdefault(same, [name, 0])[1] += 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1][1], item[0]))
    least = 1 if len(offers) < ENOUGH else 2
    lines = [
        {"skill": name, "offers": count, "known": mentions(text, key)}
        for key, (name, count) in ranked if count >= least
    ]
    missing = [line for line in lines if not line["known"]][:8]
    schools = listed_schools(country)
    for line in missing:
        wanted = normalize_text(line["skill"])
        line["schools"] = [
            {"id": school["id"], "name": school["name"], "city": school["city"]}
            for school in schools if mentions(normalize_text(school["trainings"]), wanted)
        ][:3]
    return {
        "title": title,
        "offers": len(offers),
        "missing": missing,
        "known": [line for line in lines if line["known"]][:12],
    }
