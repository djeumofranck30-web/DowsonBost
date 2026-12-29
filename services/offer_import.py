"""Several offers at once, from a spreadsheet saved as CSV.

The file is read twice: first to show the company what each line will become, then to save. A line with a mistake
never stops the others, and says what is wrong with it.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from typing import Any

from currencies import known_currency, pay_currency
from services.companies import CompanyError, get_company
from services.company_offers import _check_publishable, _clean_offer, save_offer
from services.schools import region_of
from world_geo import COUNTRY_NAME_TO_CODE, normalize_country_name

MAX_LINES = 100
MAX_BYTES = 1_000_000

# Column of the template -> field, with the other names people give it.
_COLUMNS = {
    "title": ("Titre", "poste", "intitule", "title", "job title"),
    "description": ("Description", "descriptif", "missions"),
    "contract_type": ("Contrat", "type de contrat", "contract", "contract type"),
    "city": ("Ville", "lieu", "city", "location"),
    "postal_code": ("Code postal", "cp", "postal code", "zip"),
    "country": ("Pays", "country"),
    "work_mode": ("Télétravail", "mode", "mode de travail", "work mode", "remote"),
    "required_skills": ("Compétences exigées", "competences", "competences obligatoires", "competences requises", "skills", "required skills"),
    "preferred_skills": ("Compétences souhaitées", "competences appreciees", "atouts", "preferred skills"),
    "min_experience_years": ("Années d'expérience", "experience", "experience years"),
    "min_diploma": ("Diplôme minimum", "diplome", "diploma"),
    "salary_min": ("Salaire minimum", "salaire min", "salary min"),
    "salary_max": ("Salaire maximum", "salaire max", "salary max"),
    "pay_currency": ("Monnaie", "devise", "currency"),
    "closes_on": ("Date de fin", "date limite", "closing date"),
    "openings": ("Nombre de postes", "postes", "postes a pourvoir", "openings"),
}
_EXAMPLE = {
    "title": "Comptable", "contract_type": "CDI", "city": "Lyon", "postal_code": "69002", "country": "France",
    "description": "Vous tenez la comptabilité générale et préparez les déclarations de TVA avec une équipe de trois personnes.",
    "work_mode": "Hybride", "required_skills": "Comptabilité, Excel", "preferred_skills": "Sage",
    "min_experience_years": "2", "min_diploma": "Bac +2", "salary_min": "28000", "salary_max": "34000",
    "pay_currency": "EUR",
    "closes_on": "31/12/2027",
    "openings": "1",
}
_WORK_MODES = {
    "onsite": ("presentiel", "sur place", "non", "no", "onsite", "on site"),
    "hybrid": ("hybride", "partiel", "hybrid"),
    "remote": ("teletravail", "a distance", "oui", "yes", "remote", "100%"),
}
_DIPLOMAS = {
    "none": ("", "aucun", "none", "sans"), "cap": ("cap", "bep", "cap / bep", "cap/bep"), "bac": ("bac", "baccalaureat"),
    "bac2": ("bac +2", "bac+2", "bts", "but", "dut"), "bac3": ("bac +3", "bac+3", "licence", "bachelor"),
    "bac5": ("bac +5", "bac+5", "master", "ingenieur"), "bac8": ("bac +8", "bac+8", "doctorat", "phd"),
}


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().split())


_FIELDS = {_plain(name): field for field, names in _COLUMNS.items() for name in names}


def template() -> bytes:
    """With an example, and the mark Excel needs to read the accents."""
    text = io.StringIO()
    rows = csv.writer(text, delimiter=";", lineterminator="\r\n")
    rows.writerow(names[0] for names in _COLUMNS.values())
    rows.writerow(_EXAMPLE[field] for field in _COLUMNS)
    return text.getvalue().encode("utf-8-sig")


def read_table(data: bytes, fields: dict[str, str]) -> list[dict[str, str]]:
    """Lines of a CSV, by field. Excel writes ``;`` and Windows letters, the others ``,`` and UTF-8."""
    if len(data) > MAX_BYTES:
        raise CompanyError("company.error.import_size")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")
    if "\x00" in text or data[:2] == b"PK":  # an .xlsx, or not a text at all
        raise CompanyError("company.error.import_format")
    head = text.lstrip("\ufeff\r\n").split("\n", 1)[0]
    delimiter = max(";,\t", key=head.count)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        raise CompanyError("company.error.import_format")
    names = [fields.get(_plain(cell), "") for cell in rows[0]]
    return [
        {name: cell.strip() for name, cell in zip(names, row) if name} for row in rows[1:]
    ] if any(names) else []


def _day(value: str) -> str:
    match = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", value)
    return f"{match[3]}-{int(match[2]):02}-{int(match[1]):02}" if match else value


def _known(value: str, names: dict[str, tuple[str, ...]], default: str) -> str:
    return next((key for key, words in names.items() if _plain(value) in words), default)


def _skills(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,;|\n]", value) if part.strip()]


def _currency(value: str) -> str:
    """``FCFA`` alone does not say which of the two: the country does."""
    word = value.strip().upper()
    return "EUR" if word in ("€", "EURO", "EUROS") else known_currency(word)


def _offer(line: dict[str, str], home: str = "France") -> dict[str, Any]:
    contract = line.get("contract_type", "")
    known = {"cdi": "CDI", "cdd": "CDD", "stage": "Stage", "alternance": "Alternance", "apprentissage": "Alternance",
             "interim": "Intérim", "freelance": "Freelance"}
    country = line.get("country") or home
    postal_code = line.get("postal_code", "")
    offer: dict[str, Any] = {
        "title": line.get("title", ""),
        "description": line.get("description", ""),
        "contract_type": known.get(_plain(contract), contract),
        "city": line.get("city", ""),
        "country": country,
        "work_mode": _known(line.get("work_mode", ""), _WORK_MODES, "onsite"),
        "required_skills": _skills(line.get("required_skills", "")),
        "preferred_skills": _skills(line.get("preferred_skills", "")),
        "min_experience_years": re.sub(r"\D.*", "", line.get("min_experience_years", "")),
        "min_diploma": _known(line.get("min_diploma", ""), _DIPLOMAS, "none"),
        "closes_on": _day(line.get("closes_on", "")),
        "openings": re.sub(r"\D.*", "", line.get("openings", "")),
        "min_score": 50,
    }
    # Without a currency: the one of the country, by month or by year as people say it there.
    currency = _currency(line.get("pay_currency", "")) or pay_currency(COUNTRY_NAME_TO_CODE.get(normalize_country_name(country), ""))
    offer["pay_currency"] = currency
    for key, other in (("salary_min", "pay_min"), ("salary_max", "pay_max")):
        offer[key if currency == "EUR" else other] = re.sub(r"\D", "", re.sub(r"[.,]\d{1,2}$", "", line.get(key, "")))
    if _plain(country) == "france" and postal_code:
        code = postal_code.replace(" ", "")
        offer["region"] = region_of(code)
        offer["department_code"] = _department(code)
    return offer


def _department(code: str) -> str:
    if code.startswith("20"):
        return "2A" if code < "20200" else "2B"
    return code[: 3 if code.startswith("97") else 2]


def read_file(data: bytes, home: str = "France") -> list[dict[str, Any]]:
    """``line``: its number in the spreadsheet. ``problem``: what stops it, or empty."""
    lines = read_table(data, _FIELDS)
    if not lines:
        raise CompanyError("company.error.import_empty")
    if len(lines) > MAX_LINES:
        raise CompanyError("company.error.import_lines", count=MAX_LINES)
    found = []
    for number, line in enumerate(lines, start=2):
        offer, problem = _offer(line, home), ""
        ready = savable = False
        try:
            clean, closes_on = _clean_offer(offer)
        except CompanyError as exc:
            problem = str(exc)
        else:
            savable = True
            try:
                _check_publishable(clean, closes_on)
                ready = True
            except CompanyError as exc:  # saved all the same, as a draft to finish
                problem = str(exc)
            offer = {**clean, "closes_on": closes_on}
        found.append({"line": number, "offer": offer, "ready": ready, "savable": savable, "saved": 0, "problem": problem})
    return found


def import_offers(company_id: int, data: bytes, *, save: bool, publish: bool) -> list[dict[str, Any]]:
    company = get_company(company_id) or {}
    lines = read_file(data, str(company.get("country") or "France"))
    for line in lines:
        if save and line["savable"]:
            try:
                status = "published" if publish and line["ready"] else "draft"
                saved = save_offer(company_id, line["offer"], status)
                line["saved"], line["status"] = saved["id"], saved["status"]
            except CompanyError as exc:
                line["problem"] = str(exc)
    return [
        {
            **{key: line[key] for key in ("line", "ready", "savable", "saved", "problem")},
            "status": line.get("status", ""),
            "title": str(line["offer"].get("title") or ""),
            "city": str(line["offer"].get("city") or ""),
            "contract_type": str(line["offer"].get("contract_type") or ""),
        }
        for line in lines
    ]
