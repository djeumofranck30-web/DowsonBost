"""Where an offer is, read from its location: French departments, foreign regions and cities.

Names are compared whole. « Pays de la Loire » is not the department « Loire », and
« Saint-Étienne » does not hold « Ain ».
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from france_geo import FRANCE_REGIONS
from job_providers import _country_codes_by_name, city_names, plain_words, stated_country_code
from world_cities import LEVEL1_OSM_ALIASES, _load_bundled_country_cities, _load_bundled_zone_cities
from world_geo import COUNTRY_NAME_TO_CODE, country_geo_schema, normalize_country_name

_COMMUNES_PATH = Path(__file__).resolve().parent / "data" / "french_communes.json"
_CITIES_PATH = _COMMUNES_PATH.with_name("french_cities.txt")

# A name shared by several communes means the large one, unless the offer says more.
_MUCH_SMALLER = 10
# Inside a longer text (« Lyon 3e », « Greater Paris »), only well-known names count.
_KNOWN_CITY = 20_000
_LONGEST_NAME = 6  # words

_REGION_ALIASES: dict[str, tuple[str, ...]] = {
    "Île-de-France": ("idf", "region parisienne", "paris region", "greater paris"),
    "Hauts-de-France": ("hdf",),
    "Normandie": ("normandy",),
    "Bretagne": ("brittany",),
    "Bourgogne-Franche-Comté": ("bfc", "burgundy franche comte"),
    "Auvergne-Rhône-Alpes": ("ara", "aura"),
    "Nouvelle-Aquitaine": ("new aquitaine",),
    "Provence-Alpes-Côte d'Azur": ("paca", "provence alpes cote dazur"),
    "Corse": ("corsica",),
}
# Regions before 2016, still written in offers.
_FORMER_REGIONS: dict[str, tuple[str, ...]] = {
    "alsace": ("67", "68"),
    "aquitaine": ("24", "33", "40", "47", "64"),
    "auvergne": ("03", "15", "43", "63"),
    "bourgogne": ("21", "58", "71", "89"),
    "champagne ardenne": ("08", "10", "51", "52"),
    "franche comte": ("25", "39", "70", "90"),
    "languedoc roussillon": ("11", "30", "34", "48", "66"),
    "limousin": ("19", "23", "87"),
    "lorraine": ("54", "55", "57", "88"),
    "midi pyrenees": ("09", "12", "31", "32", "46", "65", "81", "82"),
    "nord pas de calais": ("59", "62"),
    "picardie": ("02", "60", "80"),
    "poitou charentes": ("16", "17", "79", "86"),
    "rhone alpes": ("01", "07", "26", "38", "42", "69", "73", "74"),
}
# Places of offers that are not communes.
_FRENCH_AREAS: dict[str, tuple[str, ...]] = {
    "evry": ("91",),
    "la defense": ("92",),
    "boulogne": ("92",),
    "marne la vallee": ("77", "93", "94"),
    "roissy": ("95",),
    "saint quentin en yvelines": ("78",),
    "sophia antipolis": ("06",),
}
# The same city in the languages offers are written in.
_CITY_NAMES: tuple[tuple[str, ...], ...] = (
    ("anvers", "antwerpen", "antwerp"),
    ("athenes", "athina", "athens"),
    ("bale", "basel"),
    ("barcelone", "barcelona"),
    ("berne", "bern"),
    ("bruges", "brugge"),
    ("bruxelles", "brussel", "brussels"),
    ("bucarest", "bucuresti", "bucharest"),
    ("cologne", "koln", "koeln"),
    ("copenhague", "kobenhavn", "copenhagen"),
    ("cracovie", "krakow", "cracow"),
    ("dusseldorf", "duesseldorf"),
    ("florence", "firenze"),
    ("francfort", "frankfurt", "frankfurt am main"),
    ("gand", "gent", "ghent"),
    ("geneve", "geneva", "genf"),
    ("genes", "genova", "genoa"),
    ("goteborg", "gothenburg"),
    ("hambourg", "hamburg"),
    ("hanovre", "hannover", "hanover"),
    ("la haye", "den haag", "the hague"),
    ("liege", "luik"),
    ("lisbonne", "lisboa", "lisbon"),
    ("londres", "london"),
    ("lucerne", "luzern"),
    ("milan", "milano"),
    ("mons", "bergen"),
    ("munich", "munchen", "muenchen"),
    ("naples", "napoli"),
    ("nuremberg", "nurnberg", "nuernberg"),
    ("prague", "praha"),
    ("rome", "roma"),
    ("seville", "sevilla"),
    ("turin", "torino"),
    ("valence", "valencia"),
    ("varsovie", "warszawa", "warsaw"),
    ("venise", "venezia", "venice"),
    ("vienne", "wien", "vienna"),
    ("zurich", "zuerich"),
)
_SAME_CITY = {name: frozenset(names) for names in _CITY_NAMES for name in names}
_ANYWHERE = frozenset(
    {"", "n a", "remote", "teletravail", "full remote", "a distance", "distanciel", "home office"}
)


def plain_place(value: str) -> str:
    """« St-Étienne Cedex 2 » -> « saint etienne »."""
    text = plain_words(value.replace("œ", "oe").replace("Œ", "Oe"))
    text = re.sub(r"\bcedex(?: \d+)?\b", " ", text)
    text = re.sub(r"\bst\b", "saint", re.sub(r"\bste\b", "sainte", text))
    return " ".join(text.split())


def split_places(location: str) -> list[list[str]]:
    """Places of an offer, each with its parts: city, region, country."""
    places = re.split(r"[;|\n]| or | ou ", location)
    return [
        [part.strip() for part in re.split(r"[,/()]|\s[-\u2013\u2014]\s", place) if part.strip()]
        for place in places
        if place.strip()
    ]


def names_a_place(location: str) -> bool:
    """False for « Remote », « France » or nothing at all: the offer gives no precise place."""
    names = _country_codes_by_name()
    return any(
        (name := plain_place(part)) not in _ANYWHERE and name not in names
        for place in split_places(location)
        for part in place
    )


# --- France -----------------------------------------------------------------------


@lru_cache(maxsize=1)
def _french_data() -> tuple[dict[str, dict[str, int]], dict[str, list[str]]]:
    payload = json.loads(_COMMUNES_PATH.read_text(encoding="utf-8"))
    return payload["communes"], payload["postal_codes"]


@lru_cache(maxsize=1)
def _french_departments() -> dict[str, str]:
    return {plain_place(name): code for found in FRANCE_REGIONS.values() for code, name in found}


@lru_cache(maxsize=1)
def _french_regions() -> dict[str, frozenset[str]]:
    regions = {name: frozenset(codes) for name, codes in _FORMER_REGIONS.items()}
    for region, departments in FRANCE_REGIONS.items():
        for name in (region, *_REGION_ALIASES.get(region, ())):
            regions[plain_place(name)] = frozenset(code for code, _name in departments)
    return regions


def _runs(text: str) -> Iterable[str]:
    """Groups of words of a text, the longest first."""
    words = text.split()
    for size in range(min(_LONGEST_NAME, len(words)), 0, -1):
        for start in range(len(words) - size + 1):
            yield " ".join(words[start : start + size])


def _communes_named(name: str) -> dict[str, int]:
    found = dict(_french_data()[0].get(name, {}))
    for code in _FRENCH_AREAS.get(name, ()):
        found[code] = max(found.get(code, 0), _KNOWN_CITY)
    return found


def _known_city_in(text: str) -> tuple[str, dict[str, int]]:
    for run in _runs(text):
        found = {code: size for code, size in _communes_named(run).items() if size >= _KNOWN_CITY}
        if found:
            return run, found
    return "", {}


def _postal_departments(part: str) -> tuple[set[str], bool]:
    """Departments of the postal codes or department numbers written in a part."""
    found: set[str] = set()
    known = set(_french_departments().values())
    numbers = re.findall(r"(?<!\d)\d{5}(?!\d)", part)
    for number in numbers:
        special = _french_data()[1].get(number)
        found.update(special or {number[:2]})
    if re.fullmatch(r"\d{2}|2[ABab]", part.strip()):
        found.add(part.strip().upper())
    return found & known, bool(numbers)


def _place_departments(parts: list[str]) -> tuple[frozenset[str], bool]:
    """(departments, whether the place is precise) of one French place."""
    codes: set[str] = set()
    zone: set[str] = set()
    named: set[str] = set()
    cities: list[dict[str, int]] = []
    has_postal = False
    for part in parts:
        found, postal = _postal_departments(part)
        codes |= found
        has_postal = has_postal or postal
        name = plain_place(re.sub(r"(?<!\d)\d{5}(?!\d)", " ", part))
        if not name or name in _country_codes_by_name():
            continue
        communes = _communes_named(name)
        department = _french_departments().get(name)
        if name in _french_regions():
            zone |= _french_regions()[name]
        elif department and max(communes.values(), default=0) >= _KNOWN_CITY:
            # Paris, or Vienne: a city and a department.
            cities.append({department: max(communes.values()), **communes})
        elif department:
            named.add(department)
        elif communes:
            cities.append(communes)
        else:
            _run, known_city = _known_city_in(name)
            if known_city:
                cities.append(known_city)
    in_france = "FR" in {_country_codes_by_name().get(plain_words(part)) for part in parts}
    if codes and (in_france or not has_postal or not cities):
        # « 69115 Heidelberg » : five digits alone do not prove a French place.
        if in_france or not has_postal or not any(re.search(r"[^\W\d]", part) for part in parts):
            return frozenset(codes), True
    if codes and cities and any(codes & set(city) for city in cities):
        return frozenset(codes), True

    exact = set().union(*(city for city in cities if len(city) == 1)) if cities else set()
    chosen = set(named)
    for city in cities:
        fits = {code: size for code, size in city.items() if not zone or code in zone}
        near = {code: size for code, size in fits.items() if code in named} or (
            {code: size for code, size in fits.items() if code in exact} if len(city) > 1 else {}
        )
        if near:
            chosen |= set(near)
            continue
        largest = max(fits.values(), default=0)
        if named and largest < _KNOWN_CITY:
            continue
        chosen |= {code for code, size in fits.items() if size * _MUCH_SMALLER >= largest}
    if chosen:
        return frozenset(chosen), True
    return frozenset(zone), False


@lru_cache(maxsize=1)
def _french_cities() -> list[tuple[str, str, str, str]]:
    """(name to compare, name, department, postal codes), the largest first."""
    rows = [line.split("|") for line in _CITIES_PATH.read_text(encoding="utf-8").splitlines()]
    return [(plain_place(name), name, code, postal) for name, code, postal in rows]


@lru_cache(maxsize=2048)
def french_cities_like(typed: str, limit: int = 8) -> tuple[tuple[str, str], ...]:
    """(name, department) of the communes someone is typing: « st et », « Lyon » or « 69003 »."""
    typed = typed.strip()
    if re.fullmatch(r"\d{5}", typed):
        return tuple((name, code) for _plain, name, code, postal in _french_cities() if typed in postal.split())[:limit]
    wanted = plain_place(typed)
    if len(wanted) < 2:
        return ()
    exact, starts, inside = [], [], []
    for plain, name, code, _postal in _french_cities():
        if plain == wanted:
            exact.append((name, code))
        elif plain.startswith(wanted):
            starts.append((name, code))
        elif f" {wanted}" in plain:
            inside.append((name, code))
    return tuple([*exact, *starts, *inside][:limit])


def _is_french(parts: list[str]) -> bool:
    stated = {_country_codes_by_name().get(plain_words(part)) for part in parts} - {None}
    return not stated or "FR" in stated


@lru_cache(maxsize=8192)
def french_places(location: str) -> tuple[tuple[tuple[str, ...], frozenset[str], bool], ...]:
    """(parts, departments, precise) of each French place of a location."""
    return tuple(
        (tuple(parts), *_place_departments(parts))
        for parts in split_places(location)
        if _is_french(parts)
    )


def french_departments(location: str) -> frozenset[str]:
    """Departments an offer is precisely in, empty when its location does not tell."""
    return frozenset().union(*(found for _p, found, precise in french_places(location) if precise))


def _part_is_city(part: str, city: str) -> bool:
    name = plain_place(re.sub(r"(?<!\d)\d{5}(?!\d)", " ", part))
    if name == city:
        return True
    # « Lyon 3e » is Lyon, « Artigues-près-Bordeaux » is not Bordeaux.
    if _communes_named(name) or name in _french_departments() or name in _french_regions():
        return False
    return f" {city} " in f" {name} "


def in_french_zone(location: str, departments: Iterable[str], cities: Iterable[str] = ()) -> bool:
    """Whether one of the places is in these departments and, if given, in these cities."""
    wanted = frozenset(departments)
    names = [plain_place(city) for city in cities]
    for parts, found, precise in french_places(location):
        # A region alone fits a candidate who searches all of it.
        if not found or not (found & wanted if precise else found <= wanted):
            continue
        if not names or any(_part_is_city(part, name) for part in parts for name in names):
            return True
    return False


# --- Other countries --------------------------------------------------------------


def _city_variants(name: str) -> frozenset[str]:
    plain = plain_place(name)
    return _SAME_CITY.get(plain, frozenset({plain}))


@lru_cache(maxsize=512)
def _region_names(region: str) -> frozenset[str]:
    names = {region, *LEVEL1_OSM_ALIASES.get(region, ())}
    for label, aliases in LEVEL1_OSM_ALIASES.items():
        if region in aliases:
            names.update((label, *aliases))
    return frozenset(variant for name in names for variant in _city_variants(name))


@lru_cache(maxsize=512)
def _region_cities(code: str, region: str) -> frozenset[str]:
    cities = _load_bundled_zone_cities(code, region)
    if len(cities) == 200 and cities == _load_bundled_country_cities(code)[:200]:
        return frozenset()  # five English regions: the list is the start of the country's
    return frozenset(name for city in cities for name in _city_variants(city))


@lru_cache(maxsize=64)
def _country_cities(code: str) -> frozenset[str]:
    return frozenset(name for city in city_names(code) for name in _SAME_CITY.get(city, (city,)))


def _holds(part: str, names: Iterable[str]) -> bool:
    return any(name and f" {name} " in f" {part} " for name in names)


def _in_regions(parts: list[str], code: str, regions: list[str], others: list[str]) -> bool:
    if any(_holds(part, _region_names(region)) for region in regions for part in parts):
        return True
    if any(part in _region_names(other) for other in others for part in parts):
        return False
    return any(part in _region_cities(code, region) for region in regions for part in parts)


def _in_cities(parts: list[str], code: str, cities: list[str], regions: list[str]) -> bool:
    stated = any(part in _country_codes_by_name() for part in parts)
    for city in cities:
        names = _city_variants(city)
        for index, part in enumerate(parts):
            if not (part in names or (part not in _country_cities(code) and _holds(part, names))):
                continue
            # « Täby, Stockholm » is in the region of Stockholm, not in the city, while
            # « Barcelona, Madrid » is two cities.
            region = next((name for name in regions if part in _region_names(name)), "")
            if not region or not any(
                before not in names
                and before not in _ANYWHERE
                and before not in _country_codes_by_name()
                and not re.search(r"\d", before)
                and (
                    before in _region_cities(code, region)
                    # A small town: the country is written, and « Dublin/London » has none.
                    or (stated and before not in _country_cities(code))
                )
                for before in parts[:index]
            ):
                return True
    return False


def in_country_zone(location: str, country: str, geo: dict[str, Any]) -> bool:
    """Whether one of the places of an offer is in the zone chosen in a country, France excepted."""
    country = normalize_country_name(country)
    code = COUNTRY_NAME_TO_CODE.get(country, "")
    regions = [str(name) for name in [*(geo.get("level1") or []), *(geo.get("level2") or [])] if name]
    cities = [] if geo.get("all_cities") else [str(name) for name in geo.get("cities") or [] if name]
    options = [str(name) for name in (country_geo_schema(country) or {}).get("level1_options") or []]
    others = [name for name in options if name not in regions]
    names = _country_codes_by_name()
    for raw in split_places(location):
        parts = [plain_place(part) for part in raw]
        stated = {names[part] for part in parts if part in names}
        if stated and code not in stated:
            continue
        if cities:
            fits = _in_cities(parts, code, cities, options or regions)
        elif regions:
            fits = _in_regions(parts, code, regions, others)
        else:
            fits = bool(stated) or any(part in _country_cities(code) for part in parts)
        if fits:
            return True
    return False


# --- Offers found by Google ---------------------------------------------------------


def place_in_text(title: str, text: str, country: str) -> str:
    """Place written in the title of a page or in its extract, empty when there is none."""
    country = normalize_country_name(country)
    code = COUNTRY_NAME_TO_CODE.get(country, "")
    for source in (title, text):
        for raw in re.split(r"[,;|/()\n.:]|\s[-\u2013\u2014]\s", source):
            stated = stated_country_code(raw).upper()
            if source is title and stated and stated != code:
                return raw.strip()
        plain = plain_place(source)
        if code == "FR":
            city, found = _known_city_in(plain)
            if found:
                return f"{city.title()}, {country}"
            names: Iterable[str] = [
                name for name in (*_french_departments(), *_french_regions()) if len(name) >= 6
            ]
        else:
            options = (country_geo_schema(country) or {}).get("level1_options") or []
            names = [name for name in _country_cities(code) if len(name) >= 5]
            names += [name for option in options for name in _region_names(str(option))]
        known = set(names)
        run = next((run for run in _runs(plain) if run in known), "")
        if run:
            return f"{run.title()}, {country}"
    return ""
