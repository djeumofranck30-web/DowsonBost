"""Salaries written in another currency, brought to euros per year to compare them.

The rates only serve the minimum salary filter: a few percent of drift changes little.
"""

from __future__ import annotations

import re
from typing import Any

# Units for one euro on 22 December 2026 (European Central Bank, open.er-api.com for the
# others). The CFA franc never moves.
EURO_RATES: dict[str, float] = {
    "EUR": 1,
    "USD": 1.07, "GBP": 0.836, "CHF": 0.925, "CAD": 1.53, "AUD": 1.65, "NZD": 1.99,
    "SGD": 1.39, "HKD": 8.37, "JPY": 173, "CNY": 7.17, "INR": 99, "BRL": 6.07, "MXN": 21.4,
    "PLN": 4.43, "CZK": 24.4, "HUF": 367, "RON": 5.35, "SEK": 11.3, "NOK": 10.6, "DKK": 7.48,
    "TRY": 55, "ZAR": 19.1, "AED": 3.93, "MAD": 11.1, "TND": 3.31, "DZD": 150, "EGP": 57.7,
    "NGN": 1457, "GHS": 12.9, "KES": 140, "RWF": 1594, "XAF": 655.957, "XOF": 655.957,
}

_CURRENCY_COUNTRIES = {
    "USD": "us", "GBP": "gb", "CHF": "ch li", "CAD": "ca", "AUD": "au", "NZD": "nz", "SGD": "sg",
    "HKD": "hk", "JPY": "jp", "CNY": "cn", "INR": "in", "BRL": "br", "MXN": "mx", "PLN": "pl",
    "CZK": "cz", "HUF": "hu", "RON": "ro", "SEK": "se", "NOK": "no", "DKK": "dk", "TRY": "tr",
    "ZAR": "za", "AED": "ae", "MAD": "ma", "TND": "tn", "DZD": "dz", "EGP": "eg", "NGN": "ng",
    "GHS": "gh", "KES": "ke", "RWF": "rw", "XAF": "cm cf td cg gq ga",
    "XOF": "bj bf ci gw ml ne sn tg",
}
COUNTRY_CURRENCY = {
    country: currency for currency, codes in _CURRENCY_COUNTRIES.items() for country in codes.split()
}

# Only for the pay that a company or a candidate writes themselves: these codes are too close to
# ordinary words to be looked for in the texts (exchange-rates.org, 28 December 2026; wise.com for
# the CDF, the MGA and the MZN; the CVE, the KMF and the STN never move).
_OTHER_RATES: dict[str, float] = {
    "AOA": 974, "BIF": 3211, "BWP": 15.4, "CDF": 2468, "CVE": 110.265, "DJF": 190, "ETB": 175, "GMD": 79.3,
    "GNF": 9574, "KMF": 491.968, "LSL": 19.1, "LYD": 6.97, "MGA": 5103, "MUR": 50.7, "MWK": 1860, "MZN": 71.5,
    "NAD": 19.1, "SCR": 15.5, "SDG": 642, "SOS": 610, "STN": 24.5, "SZL": 19.1, "TZS": 3000, "UGX": 4607, "ZMW": 24.4,
}
_PAY_RATES = {**EURO_RATES, **_OTHER_RATES}
_PAY_CURRENCY = {
    **COUNTRY_CURRENCY,
    "ao": "AOA", "bi": "BIF", "bw": "BWP", "cd": "CDF", "cv": "CVE", "dj": "DJF", "et": "ETB", "gm": "GMD",
    "gn": "GNF", "km": "KMF", "ls": "LSL", "ly": "LYD", "mg": "MGA", "mu": "MUR", "mw": "MWK", "mz": "MZN",
    "na": "NAD", "sc": "SCR", "sd": "SDG", "so": "SOS", "st": "STN", "sz": "SZL", "tz": "TZS", "ug": "UGX", "zm": "ZMW",
}

# Where an amount without a period is the pay of a month.
_PAID_BY_MONTH = frozenset(
    "XAF XOF MAD TND DZD EGP NGN GHS KES RWF PLN CZK HUF RON SEK NOK DKK CNY TRY BRL".split()
)
_PAY_BY_MONTH = _PAID_BY_MONTH | frozenset(_OTHER_RATES)
# A column of PostgreSQL holds no more.
_HIGHEST_PAY = 2_000_000_000
_PER_YEAR = {"hour": 1820, "day": 220, "week": 52, "month": 12, "year": 1}

_SYMBOLS = {"£": "GBP", "zł": "PLN", "R$": "BRL", "₹": "INR", "₦": "NGN", "US$": "USD", "C$": "CAD",
            "CA$": "CAD", "A$": "AUD", "€": "EUR"}
_CURRENCY = (
    r"US\$|CA\$|C\$|A\$|R\$|[£€$₹₦¥]|zł|\bkr\b|(?i:\bF\s?CFA\b|\beuros?\b|\beur\b|\bdhs?\b)|\b(?:"
    + "|".join(EURO_RATES)
    + r")\b"
)
_NUMBER = r"\d{1,3}(?:[ \u00a0\u202f.,'’]\d{3})+(?!\d)|\d+(?:[.,]\d{1,2})?(?!\d)"
_MONEY_RE = re.compile(
    rf"(?P<before>{_CURRENCY})?\s?(?P<low>{_NUMBER})\s?(?P<low_k>[kK]\b)?"
    rf"(?:\s?(?:{_CURRENCY})?\s?(?:-|–|—|à|to|bis|a)\s?(?:{_CURRENCY})?\s?(?:{_NUMBER})\s?(?P<high_k>[kK]\b)?)?"
    rf"\s?(?P<after>{_CURRENCY})?"
)
_PERIOD_RE = re.compile(
    r"^[^.;\n\d]{0,18}?(?:/|\b(?:par|per|an?|pro|al|por|the)\s)?\s?(?:"
    r"(?P<hour>h\b|heure|hour|stunde|hora\b|ora\b)|(?P<day>jour|day|tag\b|d[ií]a\b|giorno)|"
    r"(?P<week>semaine|week|woche|semana|settimana)|"
    r"(?P<month>mois\b|mensuel|month|monat|mes\b|m[eê]s\b|mese\b|mensual|mensile|p\.?m\b)|"
    r"(?P<year>an\b|année|annuel|year|annum|annual|jahr|j[aä]hrlich|año|anno\b|ano\b|p\.?a\b))",
    re.IGNORECASE,
)


def _currency_of(symbol: str, local: str) -> str:
    if symbol in _SYMBOLS:
        return _SYMBOLS[symbol]
    word = re.sub(r"\s", "", symbol).upper()
    if word == "$":
        return local if local in ("CAD", "AUD", "NZD", "SGD", "HKD", "MXN") else "USD"
    if word == "KR":
        return local if local in ("SEK", "NOK", "DKK") else ""
    if word == "¥":
        return local if local == "CNY" else "JPY"
    if word in ("DH", "DHS"):
        return local if local == "AED" else "MAD"
    if word == "FCFA":
        return "XAF"
    return "EUR" if word.startswith("EUR") else word


def _number(text: str, thousands: bool) -> float:
    grouped = re.fullmatch(r"\d{1,3}(?:[ \u00a0\u202f.,'’]\d{3})+", text)
    value = float(re.sub(r"\D", "", text) if grouped else text.replace(",", "."))
    return value * 1000 if thousands else value


def take_foreign_salaries(text: str, country: str = "") -> tuple[list[int], str]:
    """Yearly pay in euros of each amount in another currency, and the text without them.

    ``country`` (ISO code) tells which dollar or krona is meant.
    """
    local = COUNTRY_CURRENCY.get(country, "EUR")
    stated: list[int] = []
    guessed: list[int] = []

    def _take(match: re.Match[str]) -> str:
        symbol = match["before"] or match["after"]
        currency = _currency_of(symbol, local) if symbol else "EUR"
        if currency == "EUR":
            return match[0]
        rate = EURO_RATES.get(currency)
        if rate is None:
            return " "
        amount = _number(match["low"], bool(match["low_k"] or match["high_k"])) / rate
        found = _PERIOD_RE.match(text[match.end() : match.end() + 40])
        period = found.lastgroup if found else ("month" if currency in _PAID_BY_MONTH else "year")
        yearly = round(amount * _PER_YEAR[str(period)])
        # Below: a bonus or a price. Above: the turnover of the company.
        if (1_000 if currency in _PAID_BY_MONTH else 12_000) <= yearly <= 400_000:
            (stated if found else guessed).append(yearly)
        return " "

    rest = _MONEY_RE.sub(_take, text)
    return stated or guessed, rest


def pay_period(currency: str) -> str:
    """``month`` or ``year``: how people talk about a pay in this currency."""
    return "month" if currency in _PAY_BY_MONTH else "year"


def pay_currency(country_code: str) -> str:
    return _PAY_CURRENCY.get(country_code.lower(), "EUR")


def clean_pay(amount: Any, currency: Any) -> tuple[int, int]:
    """A pay written in another currency than the euro, and the same in euros per year, to compare it."""
    if currency == "EUR" or currency not in _PAY_RATES:
        return 0, 0
    try:
        amount = max(0, min(_HIGHEST_PAY, int(amount or 0)))
    except (TypeError, ValueError):
        return 0, 0
    return amount, min(1_000_000, round(amount * _PER_YEAR[pay_period(currency)] / _PAY_RATES[currency]))


def known_currency(value: Any) -> str:
    """Empty: not chosen, the amounts are in euros per year."""
    return str(value) if value in _PAY_RATES else ""


def pay_options(codes: dict[str, str]) -> dict[str, Any]:
    """For the forms. ``codes``: the ISO code of each country, by name."""
    return {
        "currencies": {code: {"rate": rate, "period": pay_period(code)} for code, rate in _PAY_RATES.items()},
        "of_countries": {name: pay_currency(code) for name, code in codes.items() if pay_currency(code) != "EUR"},
    }
