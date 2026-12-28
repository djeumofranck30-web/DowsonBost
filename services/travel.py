"""How far an offer is from home: an estimate of the time of the journey, for the candidate alone.

The distance goes from the centre of a town to the centre of another (``data/city_coordinates``), and the time
follows from usual speeds. Nothing is asked to a map service, so that nobody learns where the candidate lives. Past
``FAR`` km only the distance is given: a train and a plane no longer have anything in common.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from typing import Any

from database import adapt_sql, connect
from offer_places import _SAME_CITY, plain_place, split_places
from services.companies import CompanyError
from world_geo import COUNTRY_NAME_TO_CODE, normalize_country_name

_FOLDER = Path(__file__).resolve().parents[1] / "data" / "city_coordinates"
MODES = ("car", "transit", "bike", "walk")
MAX_MINUTES = 180
FAR = 100
# Roads are never straight.
_DETOUR = 1.3
_EARTH = 6371
_REGION_OF = {
    "11": "75 77 78 91 92 93 94 95", "24": "18 28 36 37 41 45", "27": "21 25 39 58 70 71 89 90",
    "28": "14 27 50 61 76", "32": "02 59 60 62 80", "44": "08 10 51 52 54 55 57 67 68 88", "52": "44 49 53 72 85",
    "53": "22 29 35 56", "75": "16 17 19 23 24 33 40 47 64 79 86 87",
    "76": "09 11 12 30 31 32 34 46 48 65 66 81 82", "84": "01 03 07 15 26 38 42 43 63 69 73 74",
    "93": "04 05 06 13 83 84", "94": "2A 2B 20",
}
_REGIONS = {department: region for region, found in _REGION_OF.items() for department in found.split()}
_OVERSEAS = {"971": "GP", "972": "MQ", "973": "GF", "974": "RE", "976": "YT"}
# « Lyon 3e », « Paris 11e arrondissement ».
_DISTRICT = re.compile(r"\s\d{1,2}\s?(?:er|e|eme|ieme)?(?:\sarrondissement)?$")

Point = tuple[float, float]


def ensure_travel_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS candidate_travel (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            city TEXT NOT NULL,
            postal_code TEXT NOT NULL DEFAULT '',
            country TEXT NOT NULL,
            mode TEXT NOT NULL
        )
        """
    )


# --- Places ---------------------------------------------------------------


@lru_cache(maxsize=64)
def _towns(code: str) -> dict[str, list[tuple[str, Point, int]]]:
    """Towns of a country by name, the largest first."""
    path = _FOLDER / f"{code}.txt"
    if not re.fullmatch(r"[A-Z]{2}", code) or not path.is_file():
        return {}
    towns: dict[str, list[tuple[str, Point, int]]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, region, latitude, longitude, people = line.split("|")
        towns.setdefault(name, []).append((region, (float(latitude), float(longitude)), int(people)))
    for same in towns.values():
        same.sort(key=lambda town: -town[2])
    return towns


def _france(department: str) -> tuple[str, str]:
    """Country of the file, then region, of a French department."""
    return _OVERSEAS.get(department, "FR"), _REGIONS.get(department, "")


@lru_cache(maxsize=16_384)
def locate(city: str, country_code: str, department: str = "") -> Point | None:
    """Centre of a town. ``department``: tells apart the French towns of the same name."""
    code, region = country_code.upper(), ""
    if code == "FR" and department:
        code, region = _france(department)
    name = plain_place(city)
    towns = _towns(code)
    for written in dict.fromkeys((name, _DISTRICT.sub("", name))):
        for known in (written, *_SAME_CITY.get(written, ())):
            same = towns.get(known)
            if same and region:
                same = [town for town in same if town[0] == region]
            # Two towns of the same name and about the same size: better no time than that of the other town.
            if same and (len(same) == 1 or same[0][2] > 5 * same[1][2]):
                return same[0][1]
    return None


def _department(text: str) -> str:
    """Of a French postal code."""
    found = re.search(r"(?<!\d)(\d{5})(?!\d)", text)
    return found.group(1)[: 3 if found.group(1).startswith("97") else 2] if found else ""


@lru_cache(maxsize=16_384)
def locate_text(location: str, country_code: str, area: str = "") -> tuple[Point, ...]:
    """Every place of an offer written as « Lyon, Rhône, France ». Empty when it names no known town."""
    from job_providers import stated_country_code

    code = country_code or stated_country_code(location)
    points = []
    for place in split_places(location)[:8] if code else []:
        department = area or _department(" ".join(place))
        point = next((found for part in place if (found := locate(part, code, department))), None)
        if point:
            points.append(point)
    return tuple(points)


# --- Time -----------------------------------------------------------------


def _straight(here: Point, there: Point) -> float:
    (a, b), (c, d) = ((radians(x), radians(y)) for x, y in (here, there))
    return 2 * _EARTH * asin(sqrt(sin((c - a) / 2) ** 2 + cos(a) * cos(c) * sin((d - b) / 2) ** 2))


def minutes(km: float, mode: str) -> int | None:
    """From door to door. The further, the faster the road or the train. None when nobody would do it so."""
    if km > FAR or (mode == "bike" and km > 30) or (mode == "walk" and km > 8):
        return None
    spent = {
        "car": 6 + 60 * km / (28 + 0.9 * min(km, 70)),
        "transit": 12 + 60 * km / (16 + 0.5 * km),
        "bike": 3 + 60 * km / 15,
        "walk": 60 * km / 4.5,
    }[mode]
    return max(5, 5 * round(spent / 5))


def journey(home: Point, places: Iterable[Point], mode: str) -> dict[str, Any] | None:
    """To the nearest of these places."""
    away = min((_straight(home, place) for place in places), default=None)
    if away is None:
        return None
    km = away * _DETOUR
    return {"km": round(km), "minutes": minutes(km, mode) if km >= 1 else 0, "mode": mode, "same_city": km < 1}


# --- Choice of the candidate -----------------------------------------------


def read_home(user_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT city, postal_code, country, mode FROM candidate_travel WHERE user_id = ?"),
            (int(user_id),),
        ).fetchone()
    return dict(row) if row else None


def _point_of(home: dict[str, Any]) -> Point | None:
    code = COUNTRY_NAME_TO_CODE.get(home["country"], "")
    return locate(home["city"], code, _department(home["postal_code"]) if code == "FR" else "")


def save_home(user_id: int, city: str, postal_code: str, country: str, mode: str) -> dict[str, Any]:
    home = {
        "city": " ".join(city.replace("\x00", "").split())[:100],
        "postal_code": " ".join(postal_code.replace("\x00", "").split())[:12],
        "country": normalize_country_name(country),
        "mode": mode,
    }
    if mode not in MODES or not _point_of(home):
        raise CompanyError("travel.error.city")
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO candidate_travel (user_id, city, postal_code, country, mode) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (user_id) DO UPDATE SET city = excluded.city, postal_code = excluded.postal_code,
                    country = excluded.country, mode = excluded.mode
                """
            ),
            (int(user_id), *home.values()),
        )
    return home


def forget_home(user_id: int) -> None:
    with connect() as conn:
        conn.execute(adapt_sql("DELETE FROM candidate_travel WHERE user_id = ?"), (int(user_id),))


def _of_offer(offer: dict[str, Any]) -> tuple[Point, ...]:
    """Of an offer of a company of DowsonBost, or of one written with a ``location``."""
    if "location" in offer:
        return locate_text(str(offer["location"] or ""), str(offer.get("_country") or "").upper(), str(offer.get("_area") or ""))
    code = COUNTRY_NAME_TO_CODE.get(str(offer.get("country") or ""), "")
    point = locate(str(offer.get("city") or ""), code, str(offer.get("department_code") or "") if code == "FR" else "")
    return (point,) if point else ()


def journeys(user_id: int) -> Callable[[dict[str, Any]], dict[str, Any] | None]:
    """Gives the journey to an offer; always None for someone who did not say where they live."""
    home = read_home(user_id)
    point = _point_of(home) if home else None
    if not home or not point:
        return lambda _offer: None

    def to(offer: dict[str, Any]) -> dict[str, Any] | None:
        if offer.get("work_mode") == "remote":
            return None
        return journey(point, _of_offer(offer), home["mode"])

    return to


def within(found: dict[str, Any] | None, longest: int) -> bool:
    return bool(found) and (found["same_city"] or (found["minutes"] is not None and found["minutes"] <= longest))
