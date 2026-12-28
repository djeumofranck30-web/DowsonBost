"""Time zone of a country, for the messages written without knowing the device of the person."""

from __future__ import annotations

from world_geo import COUNTRY_NAME_TO_CODE

DEFAULT_ZONE = "Europe/Paris"
# Capital of each country of Africa. The same list, read the other way, is in frontend/src/lib/country.ts.
ZONES = {
    "AO": "Africa/Luanda", "BF": "Africa/Ouagadougou", "BI": "Africa/Bujumbura", "BJ": "Africa/Porto-Novo",
    "BW": "Africa/Gaborone", "CD": "Africa/Kinshasa", "CF": "Africa/Bangui", "CG": "Africa/Brazzaville",
    "CI": "Africa/Abidjan", "CM": "Africa/Douala", "CV": "Atlantic/Cape_Verde", "DJ": "Africa/Djibouti",
    "DZ": "Africa/Algiers", "EG": "Africa/Cairo", "ER": "Africa/Asmara", "ET": "Africa/Addis_Ababa",
    "GA": "Africa/Libreville", "GH": "Africa/Accra", "GM": "Africa/Banjul", "GN": "Africa/Conakry",
    "GQ": "Africa/Malabo", "GW": "Africa/Bissau", "KE": "Africa/Nairobi", "KM": "Indian/Comoro",
    "LR": "Africa/Monrovia", "LS": "Africa/Maseru", "LY": "Africa/Tripoli", "MA": "Africa/Casablanca",
    "MG": "Indian/Antananarivo", "ML": "Africa/Bamako", "MR": "Africa/Nouakchott", "MU": "Indian/Mauritius",
    "MW": "Africa/Blantyre", "MZ": "Africa/Maputo", "NA": "Africa/Windhoek", "NE": "Africa/Niamey",
    "NG": "Africa/Lagos", "RW": "Africa/Kigali", "SC": "Indian/Mahe", "SD": "Africa/Khartoum",
    "SL": "Africa/Freetown", "SN": "Africa/Dakar", "SO": "Africa/Mogadishu", "SS": "Africa/Juba",
    "ST": "Africa/Sao_Tome", "SZ": "Africa/Mbabane", "TD": "Africa/Ndjamena", "TG": "Africa/Lome",
    "TN": "Africa/Tunis", "TZ": "Africa/Dar_es_Salaam", "UG": "Africa/Kampala", "ZA": "Africa/Johannesburg",
    "ZM": "Africa/Lusaka", "ZW": "Africa/Harare",
}  # fmt: skip


def zone_of(country: str) -> str:
    """``country``: its name as kept in the database."""
    return ZONES.get(str(COUNTRY_NAME_TO_CODE.get(country, "")).upper(), DEFAULT_ZONE)
