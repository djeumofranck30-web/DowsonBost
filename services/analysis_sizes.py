"""How many offers each kind of analysis compares with the CV: chosen by the administrators.

Each offer compared is paid to the AI service, so these numbers make the cost of an analysis.
"""

from __future__ import annotations

import json
import time
from typing import Any

from constants import ANALYSIS_DEPTH_OPTIONS, ANALYSIS_DEPTH_POOL
from database import adapt_sql, connect
from persistence import init_persistence_tables
from services.companies import CompanyError

_KEY = "analysis_sizes"
CACHE_SEC = 10
SMALLEST = 5
# A slip of the finger (300 for 30) must not multiply the bill.
LARGEST = 150

# Tokens of an average analysis, read then written: the CV once, then each offer with its share of the
# instructions, sent again for each group of offers. An offer is counted at 2,500 characters.
_FIXED_TOKENS = (3_400, 2_000)
_OFFER_TOKENS = (1_200, 300)
_PRICED_MODEL = {
    "groq": "openai/gpt-oss-20b",
    "claude": "claude-haiku-5-5",
    "mistral": "mistral-small-latest",
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
}

_cache: tuple[float, dict[str, int]] | None = None


def forget() -> None:
    global _cache
    _cache = None


def sizes() -> dict[str, int]:
    global _cache
    if _cache and time.monotonic() - _cache[0] < CACHE_SEC:
        return _cache[1]
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT value FROM admin_settings WHERE name = ?"), (_KEY,)).fetchone()
    found = ANALYSIS_DEPTH_POOL | (json.loads(row["value"]) if row else {})
    _cache = (time.monotonic(), found)
    return found


def change(wanted: dict[str, int]) -> str:
    """Returns the line of the journal."""
    numbers = [wanted[depth] for depth in ANALYSIS_DEPTH_OPTIONS]
    if any(not SMALLEST <= number <= LARGEST for number in numbers):
        raise CompanyError(f"Choisissez entre {SMALLEST} et {LARGEST} offres pour chaque analyse.")
    if not numbers[0] < numbers[1] < numbers[2]:
        raise CompanyError("La rapide doit avoir moins d’offres que la normale, et la normale moins que l’étendue.")
    init_persistence_tables()
    with connect() as conn:
        conn.execute(
            adapt_sql(
                "INSERT INTO admin_settings (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value"
            ),
            (_KEY, json.dumps(dict(zip(ANALYSIS_DEPTH_OPTIONS, numbers, strict=True)))),
        )
    forget()
    return "Rapide {}, normale {}, étendue {}".format(*numbers)


def for_admin() -> dict[str, Any]:
    """The numbers, and the estimated euros of 1,000 analyses: ``fixed`` + ``per_offer`` × offers."""
    from services import ai_costs, ai_services

    active = ai_services.saved()["active"]
    service = active or next((one for one in _PRICED_MODEL if ai_services.keys_of(one)), "groq")
    known = ai_costs.settings()
    read, written = known["prices"][_PRICED_MODEL[service]]

    def euros(tokens: tuple[int, int]) -> float:
        return (tokens[0] * read + tokens[1] * written) / 1_000 / known["dollars"]

    return {
        "sizes": sizes(), "smallest": SMALLEST, "largest": LARGEST,
        "service": ai_services.SERVICES[service].name,
        "fixed": euros(_FIXED_TOKENS), "per_offer": euros(_OFFER_TOKENS),
    }
