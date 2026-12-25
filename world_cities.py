"""City lists for international countries (OpenStreetMap / Overpass, cached)."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

import requests

from world_geo import COUNTRY_NAME_TO_CODE, normalize_country_name

_HTTP_HEADERS = {"User-Agent": "DowsonBost/1.0 (job-matching)"}
_OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
_MAX_CITIES = 600
_PLACE_TYPES = ("city", "town", "village")
_BUNDLED_CITIES_DIR = Path(__file__).resolve().parent / "data" / "world_cities"

# In-memory cache — only successful (non-empty) lookups are stored.
_city_cache: dict[tuple[str, str, str], tuple[str, ...]] = {}

# French UI labels -> OSM area name variants
LEVEL1_OSM_ALIASES: dict[str, tuple[str, ...]] = {
    "Quebec": ("Québec",),
    "Catalogne": ("Catalunya", "Catalonia"),
    "Andalousie": ("Andalucía", "Andalusia"),
    "Pays basque": ("Euskadi", "Basque Country"),
    "Castille-et-León": ("Castilla y León", "Castille and León"),
    "Castille-La Manche": ("Castilla-La Mancha", "Castille-La Mancha"),
    "Baleares": ("Illes Balears", "Balearic Islands"),
    "Canaries": ("Canarias", "Canary Islands"),
    "Wallonie": ("Wallonia", "Région Wallonne", "Waals Gewest"),
    "Flandre": ("Vlaanderen", "Flanders"),
    "Bruxelles-Capitale": ("Bruxelles", "Brussels", "Brussel"),
    "Lombardie": ("Lombardia",),
    "Latium": ("Lazio",),
    "Campanie": ("Campania",),
    "Vénétie": ("Veneto",),
    "Sicile": ("Sicilia", "Sicily"),
    "Piémont": ("Piemonte", "Piedmont"),
    "Émilie-Romagne": ("Emilia-Romagna",),
    "Toscane": ("Toscana", "Tuscany"),
    "Pouilles": ("Puglia", "Apulia"),
    "Marches": ("Marche",),
    "Sardaigne": ("Sardegna", "Sardinia"),
    "Bayern": ("Bavaria", "Bavière"),
    "Rhinland-Pfalz": ("Rheinland-Pfalz",),
    "Nordrhein-Westfalen": ("North Rhine-Westphalia",),
    "Hessen": ("Hesse",),
    "Niedersachsen": ("Lower Saxony",),
    "Sachsen": ("Saxony",),
    "Sachsen-Anhalt": ("Saxony-Anhalt",),
    "Thüringen": ("Thuringia",),
    "Argovie": ("Aargau",),
    "Bâle-Campagne": ("Basel-Landschaft",),
    "Bâle-Ville": ("Basel-Stadt", "Basel-City"),
    "Berne": ("Bern",),
    "Genève": ("Geneva", "Genf"),
    "Lucerne": ("Luzern",),
    "Saint-Gall": ("Sankt Gallen", "St. Gallen", "Saint Gallen"),
    "Tessin": ("Ticino",),
    "Asturies": ("Asturias",),
    "Cantabrie": ("Cantabria",),
    "Estrémadure": ("Extremadura",),
    "Galice": ("Galicia",),
    "Madrid": ("Comunidad de Madrid", "Community of Madrid"),
    "Murcie": ("Murcia", "Región de Murcia"),
    "Navarre": ("Navarra",),
    "Valence": ("Comunitat Valenciana", "Comunidad Valenciana", "Valencia"),
    "Ligurie": ("Liguria",),
    "Marrakech-Safi": ("Marrakesh-Safi",),
}


def _area_name_variants(name: str) -> tuple[str, ...]:
    cleaned = name.strip()
    if not cleaned:
        return ()
    variants = [cleaned]
    aliases = LEVEL1_OSM_ALIASES.get(cleaned, ())
    for alias in aliases:
        if alias not in variants:
            variants.append(alias)
    return tuple(variants)


def _run_overpass(query: str, *, timeout: int = 90) -> list[dict[str, Any]]:
    for url in _OVERPASS_URLS:
        try:
            response = requests.post(
                url,
                data={"data": query},
                headers=_HTTP_HEADERS,
                timeout=timeout,
            )
            if not response.ok:
                continue
            payload = response.json()
            elements = payload.get("elements") or []
            if elements:
                return elements
        except (requests.RequestException, ValueError, TypeError):
            continue
    return []


def _names_from_elements(elements: list[dict[str, Any]]) -> tuple[str, ...]:
    names = {
        str(item.get("tags", {}).get("name", "")).strip()
        for item in elements
        if item.get("tags", {}).get("name")
    }
    return tuple(sorted(names, key=str.casefold))


def _zone_slug(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "", name.strip())
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned[:120] or "zone"


def _load_bundled_zone_cities(
    country_code: str,
    level1: str,
    level2: str = "",
) -> tuple[str, ...]:
    code = country_code.strip().upper()
    zone = level1.strip()
    if not code or not zone:
        return ()
    slug = _zone_slug(zone)
    candidates = [
        _BUNDLED_CITIES_DIR / code / "zones" / f"{slug}.json",
    ]
    if level2.strip():
        candidates.append(
            _BUNDLED_CITIES_DIR / code / "zones" / f"{slug}__{_zone_slug(level2)}.json"
        )
    for path in candidates:
        if not path.is_file():
            continue
        try:
            with path.open(encoding="utf-8") as handle:
                payload = json.load(handle)
            raw = payload.get("cities") if isinstance(payload, dict) else payload
            if isinstance(raw, list):
                names = tuple(
                    sorted({str(name).strip() for name in raw if str(name).strip()}, key=str.casefold)
                )
                if names:
                    return names
        except (OSError, json.JSONDecodeError, TypeError):
            continue
    return ()


def _filter_bundled_country_by_zone(
    country_code: str,
    level1: str,
    level2: str = "",
) -> tuple[str, ...]:
    """Fallback: filter country city list by zone name appearing in city/admin labels."""
    bundled = _load_bundled_country_cities(country_code)
    if not bundled:
        return ()
    tokens = [_normalize_zone_token(level1), _normalize_zone_token(level2)]
    tokens = [token for token in tokens if token and len(token) >= 3]
    if not tokens:
        return ()
    matched = [
        city
        for city in bundled
        if any(token in _normalize_zone_token(city) for token in tokens)
    ]
    if len(matched) >= 3:
        return tuple(sorted(matched, key=str.casefold))
    return ()


def _normalize_zone_token(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.strip().casefold())


def _load_bundled_country_cities(country_code: str) -> tuple[str, ...]:
    path = _BUNDLED_CITIES_DIR / f"{country_code.upper()}.json"
    if not path.is_file():
        return ()
    try:
        with path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
        raw = payload.get("cities") if isinstance(payload, dict) else payload
        if not isinstance(raw, list):
            return ()
        names = tuple(
            sorted({str(name).strip() for name in raw if str(name).strip()}, key=str.casefold)
        )
        return names
    except (OSError, json.JSONDecodeError, TypeError):
        return ()


def _fetch_cities_overpass_country(country_code: str, limit: int = _MAX_CITIES) -> tuple[str, ...]:
    code = country_code.strip().upper()
    if not code:
        return ()
    query = f"""
[out:json][timeout:60];
area["ISO3166-1"="{code}"][admin_level=2]->.country;
(
  node["place"~"city|town|village"](area.country);
);
out tags {limit};
"""
    return _names_from_elements(_run_overpass(query, timeout=75))


def _fetch_cities_overpass_zone(
    country_code: str,
    zone_name: str,
    level2: str = "",
    limit: int = _MAX_CITIES,
) -> tuple[str, ...]:
    code = country_code.strip().upper()
    zone = zone_name.strip()
    if not code or not zone:
        return ()

    level2 = level2.strip()
    best: tuple[str, ...] = ()
    for variant in _area_name_variants(zone):
        for tag in ("name", "name:fr", "name:en", "name:nl", "name:de", "name:es", "name:it"):
            if level2:
                query = f"""
[out:json][timeout:60];
area["ISO3166-1"="{code}"][admin_level=2]->.country;
(
  area["{tag}"="{variant}"](area.country)->.parent;
  area["name"~"{level2}",i](area.parent)->.zone;
);
(
  node["place"~"city|town|village"](area.zone);
);
out tags {limit};
"""
            else:
                query = f"""
[out:json][timeout:60];
area["ISO3166-1"="{code}"][admin_level=2]->.country;
(
  area["{tag}"="{variant}"](area.country);
)->.zones;
(
  node["place"~"city|town|village"](area.zones);
);
out tags {limit};
"""
            names = _names_from_elements(_run_overpass(query, timeout=75))
            if len(names) > len(best):
                best = names
            if len(best) >= 20:
                return best[:limit]
    return best[:limit]


def _fetch_cities_nominatim_zone(
    country_code: str,
    zone_name: str,
    level2: str = "",
) -> tuple[str, ...]:
    """Fallback when Overpass returns few results (zone-level only)."""
    code = country_code.strip().lower()
    parts = [part.strip() for part in (level2, zone_name) if part.strip()]
    if not parts:
        return ()
    query = ", ".join(parts)
    try:
        response = requests.get(
            _NOMINATIM_URL,
            params={
                "q": query,
                "format": "json",
                "limit": 1,
                "countrycodes": code,
            },
            headers=_HTTP_HEADERS,
            timeout=25,
        )
        if not response.ok:
            return ()
        geocode = response.json()
        if not isinstance(geocode, list) or not geocode:
            return ()
        bbox = geocode[0].get("boundingbox")
        if not bbox or len(bbox) != 4:
            return ()
        viewbox = f"{bbox[2]},{bbox[3]},{bbox[0]},{bbox[1]}"
        names: set[str] = set()
        for feature in _PLACE_TYPES:
            place_response = requests.get(
                _NOMINATIM_URL,
                params={
                    "q": query,
                    "format": "json",
                    "limit": 50,
                    "featuretype": feature,
                    "viewbox": viewbox,
                    "bounded": 1,
                    "countrycodes": code,
                },
                headers=_HTTP_HEADERS,
                timeout=25,
            )
            if not place_response.ok:
                continue
            payload = place_response.json()
            if not isinstance(payload, list):
                continue
            for item in payload:
                if isinstance(item, dict):
                    name = str(item.get("name", "")).strip()
                    if name:
                        names.add(name)
        return tuple(sorted(names, key=str.casefold))
    except (requests.RequestException, ValueError, TypeError):
        return ()


def _cache_key(country_code: str, level1: str, level2: str) -> tuple[str, str, str]:
    return (
        country_code.upper(),
        level1.strip().casefold(),
        level2.strip().casefold(),
    )


def _store_cache(key: tuple[str, str, str], names: tuple[str, ...]) -> None:
    if names:
        _city_cache[key] = names


def fetch_cities_for_zone(
    country: str,
    level1: str = "",
    level2: str = "",
) -> tuple[str, ...]:
    """Return sorted city names for a country zone (cached)."""
    country = normalize_country_name(country)
    code = COUNTRY_NAME_TO_CODE.get(country, "")
    if not code:
        return ()

    key = _cache_key(code, level1, level2)
    cached = _city_cache.get(key)
    if cached:
        return cached

    zone1 = level1.strip()
    zone2 = level2.strip()

    if not zone1 and not zone2:
        bundled = _load_bundled_country_cities(code)
        if bundled:
            _store_cache(key, bundled)
            return bundled

    if zone1 or zone2:
        bundled_zone = _load_bundled_zone_cities(code, zone1, zone2)
        if bundled_zone:
            names = bundled_zone
        else:
            names = _fetch_cities_overpass_zone(code, zone1, zone2)
            if len(names) < 5:
                fallback = _fetch_cities_nominatim_zone(code, zone1, zone2)
                if fallback:
                    names = fallback
            if len(names) < 5:
                filtered = _filter_bundled_country_by_zone(code, zone1, zone2)
                if filtered:
                    names = filtered
    else:
        names = _fetch_cities_overpass_country(code)

    _store_cache(key, names)
    return names


def city_options_for_country_zone(
    country: str,
    level1: list[str],
    level2: list[str] | None = None,
) -> list[str]:
    """Build multiselect labels for all cities in selected zones."""
    level2 = level2 or []
    zones = [z.strip() for z in level1 if z.strip()]
    subdiv2 = [z.strip() for z in level2 if z.strip()]
    if not zones and not subdiv2:
        return list(fetch_cities_for_zone(country))

    multi_zone = len(zones) > 1
    options: list[str] = []
    seen: set[str] = set()

    if zones:
        for zone in zones:
            if subdiv2:
                for sub in subdiv2:
                    for name in fetch_cities_for_zone(country, zone, sub):
                        label = format_intl_city_option(name, zone, multi_zone, sub)
                        if label not in seen:
                            seen.add(label)
                            options.append(label)
            else:
                for name in fetch_cities_for_zone(country, zone):
                    label = format_intl_city_option(name, zone, multi_zone)
                    if label not in seen:
                        seen.add(label)
                        options.append(label)
    else:
        for sub in subdiv2:
            for name in fetch_cities_for_zone(country, "", sub):
                label = format_intl_city_option(name, sub, len(subdiv2) > 1)
                if label not in seen:
                    seen.add(label)
                    options.append(label)

    return sorted(options, key=str.casefold)


def format_intl_city_option(
    city_name: str,
    zone: str,
    multi_zone: bool,
    level2: str = "",
) -> str:
    suffix = level2 or zone
    if multi_zone and suffix:
        return f"{city_name} ({suffix})"
    return city_name


def parse_intl_city_option(label: str) -> str:
    label = label.strip()
    match = re.match(r"^(.+?) \((.+)\)$", label)
    if match:
        return match.group(1).strip()
    return label


def labels_for_selected_intl_cities(
    cities: list[str],
    level1: list[str],
    level2: list[str],
    available_options: list[str],
) -> list[str]:
    if not cities or not available_options:
        return []
    multi_zone = len([z for z in level1 if z.strip()]) > 1
    option_set = set(available_options)
    labels: list[str] = []
    for city in cities:
        matched = False
        for zone in level1:
            for sub in level2 or [""]:
                label = format_intl_city_option(city, zone, multi_zone, sub)
                if label in option_set:
                    labels.append(label)
                    matched = True
                    break
            if matched:
                break
        if not matched:
            for zone in level1:
                label = format_intl_city_option(city, zone, multi_zone)
                if label in option_set:
                    labels.append(label)
                    matched = True
                    break
        if not matched and city in option_set:
            labels.append(city)
    return list(dict.fromkeys(labels))


def country_geo_all_cities(geo: dict[str, Any]) -> bool:
    value = geo.get("all_cities", False)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def country_geo_cities(geo: dict[str, Any]) -> list[str]:
    if country_geo_all_cities(geo):
        return []
    return [str(c).strip() for c in (geo.get("cities") or geo.get("selected_cities") or []) if str(c).strip()]
