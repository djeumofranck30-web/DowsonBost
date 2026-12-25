"""European VAT numbers: format for each country, and the official check (VIES, free, no key)."""

from __future__ import annotations

import re
from typing import Any

import requests

from observability import get_logger
from world_geo import COUNTRY_CODE_TO_NAME

logger = get_logger(__name__)

VIES_URL = "https://ec.europa.eu/taxation_customs/vies/rest-api/ms/{}/vat/{}"
TIMEOUT_SECONDS = 12

# ISO code of the country -> what follows the prefix. Greece writes EL, the others their ISO code.
_FORMATS = {
    "AT": r"U\d{8}", "BE": r"[01]\d{9}", "BG": r"\d{9,10}", "CY": r"\d{8}[A-Z]", "CZ": r"\d{8,10}",
    "DE": r"\d{9}", "DK": r"\d{8}", "EE": r"\d{9}", "ES": r"[A-Z\d]\d{7}[A-Z\d]", "FI": r"\d{8}",
    "FR": r"[A-Z\d]{2}\d{9}", "GR": r"\d{9}", "HR": r"\d{11}", "HU": r"\d{8}",
    "IE": r"\d[A-Z\d+*]\d{5}[A-Z]{1,2}", "IT": r"\d{11}", "LT": r"\d{9}|\d{12}", "LU": r"\d{8}",
    "LV": r"\d{11}", "MT": r"\d{8}", "NL": r"\d{9}B\d{2}", "PL": r"\d{10}", "PT": r"\d{9}",
    "RO": r"\d{2,10}", "SE": r"\d{12}", "SI": r"\d{8}", "SK": r"\d{10}",
}
_CODES = {COUNTRY_CODE_TO_NAME[code]: code for code in _FORMATS}
# Country, as named in the forms -> prefix of its VAT numbers.
VAT_PREFIXES = {country: "EL" if code == "GR" else code for country, code in sorted(_CODES.items())}


def clean_vat_number(value: str, country: str) -> str:
    """« be 0403.170.701 » -> « BE0403170701 »; empty when it is not a number of this country."""
    prefix = VAT_PREFIXES.get(country)
    if not prefix:
        return ""
    number = re.sub(r"[\s.\-/]", "", value).upper().removeprefix(prefix)
    if prefix == "BE" and len(number) == 9:  # numbers given before 2005 have lost their zero
        number = f"0{number}"
    return f"{prefix}{number}" if re.fullmatch(_FORMATS[_CODES[country]], number) else ""


def look_up_vat(vat_number: str) -> dict[str, Any]:
    """Same answers as ``company_registry.look_up_siret``.

    Some countries, such as Germany and Spain, confirm the number without the name.
    """
    try:
        response = requests.get(VIES_URL.format(vat_number[:2], vat_number[2:]), timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        answer = response.json()
        valid, problem = answer.get("isValid"), str(answer.get("userError") or "")
    except (requests.RequestException, ValueError, AttributeError) as exc:
        logger.warning("VIES unavailable: %s", exc)
        return {"state": "unavailable"}
    if valid:
        name, address = (
            " ".join(str(answer.get(key) or "").replace("---", "").split()) for key in ("name", "address")
        )
        return {"state": "found", "name": name, "address": address}
    # Any other code (MS_UNAVAILABLE, TIMEOUT…) means that the country did not answer.
    return {"state": "missing" if problem in ("INVALID", "INVALID_INPUT") else "unavailable"}
