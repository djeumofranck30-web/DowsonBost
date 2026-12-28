"""Companies, schools and candidates of countries without euros nor postal codes."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from currencies import clean_pay, pay_currency
from services.ats_match import diploma_level
from services.offer_import import _offer, read_file
from services.offer_pages import _facts, job_posting
from tests.test_company_api import (  # noqa: F401 - fixtures
    COMPANY, OFFER, Session, admin, approved, candidate, client, company,
)
from tests.test_offer_store import board_offer
from tests.test_schools import SCHOOL
from world_geo import COUNTRY_NAME_TO_CODE

DAKAR = {
    **OFFER, "country": "Senegal", "region": "Dakar", "department_code": "", "city": "Dakar",
    "pay_min": 250_000, "pay_max": 400_000, "pay_currency": "XOF",
}


def test_every_african_country_can_be_chosen():
    africa = (
        "DZ AO BJ BW BF BI CM CV CF TD KM CG CD CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY MG MW ML MR MU MA MZ "
        "NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW"
    ).split()
    assert not set(africa) - set(COUNTRY_NAME_TO_CODE.values())


@pytest.mark.parametrize(
    "amount,currency,kept",
    [(300_000, "XOF", (300_000, 5_488)), (15_000, "MAD", (15_000, 16_216)), (45_000, "GBP", (45_000, 53_828)),
     (30_000, "EUR", (0, 0)), (30_000, "???", (0, 0)), ("x", "XOF", (0, 0)), (-5, "XOF", (0, 0)), (10**12, "XOF", (2_000_000_000, 1_000_000))],
)
def test_pay_kept_as_written_and_compared_in_euros(amount, currency, kept):
    assert clean_pay(amount, currency) == kept


def test_currency_of_a_country():
    assert [pay_currency(code) for code in ("sn", "CM", "cd", "FR", "")] == ["XOF", "XAF", "CDF", "EUR", "EUR"]


def test_offer_in_local_currency(approved, client):  # noqa: F811
    offer = approved("POST", "/company/offers", DAKAR)
    assert (offer["pay_min"], offer["pay_max"], offer["pay_currency"], offer["pay_period"]) == (250_000, 400_000, "XOF", "month")
    assert (offer["salary_min"], offer["salary_max"]) == (4_573, 7_318)  # to compare the offers
    public = client.get(f"/public-offers/{offer['id']}").json()["offer"]
    assert (public["pay_max"], public["pay_currency"]) == (400_000, "XOF")
    approved("POST", "/company/offers", {**DAKAR, "pay_max": 100}, 400)
    euros = approved("POST", "/company/offers", {**OFFER, "salary_min": 30_000})
    assert (euros["salary_min"], euros["pay_min"], euros["pay_currency"], euros["pay_period"]) == (30_000, 0, "", "year")


def test_public_page_tells_the_local_pay(approved):  # noqa: F811
    from services.company_offers import open_offers

    offer = open_offers(approved("POST", "/company/offers", DAKAR)["id"])[0]
    assert ("Salaire", "250 000 – 400 000 F CFA brut par mois") in _facts(offer)
    pay = job_posting(offer)["baseSalary"]
    assert pay["currency"] == "XOF" and pay["value"]["unitText"] == "MONTH" and pay["value"]["minValue"] == 250_000


def test_spreadsheet_in_the_currency_of_the_country():
    line = {"country": "Sénégal", "salary_min": "250 000"}
    assert (_offer(line)["pay_min"], _offer(line)["pay_currency"]) == ("250000", "XOF")
    assert _offer({**line, "pay_currency": "euros"})["salary_min"] == "250000"
    assert _offer({"salary_min": "28000"})["salary_min"] == "28000"


def test_postal_code_is_only_needed_where_everyone_has_one(client):  # noqa: F811
    abroad = {"email": "rh@dakar.sn", "country": "Senegal", "registration_number": "SN DKR 2026 B 1", "postal_code": "", "city": "Dakar"}
    assert client.post("/auth/register-company", json={**COMPANY, **abroad}).status_code == 200
    assert client.post("/auth/register-company", json={**COMPANY, "email": "a@acme.fr", "postal_code": ""}).status_code == 400
    assert client.post("/auth/register-school", json={**SCHOOL, **abroad, "email": "ecole@dakar.sn"}).status_code == 200
    assert client.post("/auth/register-school", json={**SCHOOL, "email": "b@cfa.fr", "postal_code": ""}).status_code == 400


def test_candidate_keeps_the_pay_they_wrote(candidate):  # noqa: F811
    me = candidate("GET", "/users/me")
    body = {"full_name": me["full_name"], "pay_min": 300_000, "pay_currency": "XOF", "salary_min": 0}
    user = candidate("PATCH", "/users/me", body)["user"]
    assert (user["pay_min"], user["pay_currency"], user["salary_min"]) == (300_000, "XOF", 5_488)
    assert '"pay_min": 300000' in json.dumps(candidate("GET", "/users/me/export"))
    user = candidate("PATCH", "/users/me", {"full_name": me["full_name"], "salary_min": 30_000})["user"]
    assert (user["pay_min"], user["pay_currency"], user["salary_min"]) == (0, "", 30_000)


def test_same_time_zones_on_the_page_and_on_the_server():
    from services.local_time import ZONES, zone_of
    from world_geo import COUNTRY_OPTIONS

    page = (Path(__file__).parents[1] / "frontend/src/lib/country.ts").read_text(encoding="utf-8")
    shown = dict(re.findall(r'"([A-Za-z_/-]+)": "([^"]+)"', page))
    assert set(shown.values()) <= set(COUNTRY_OPTIONS)
    assert all(zone_of(shown[zone]) == zone for zone in ZONES.values())
    assert zone_of("France") == zone_of("") == "Europe/Paris"


def test_a_candidate_starts_in_their_country(client):  # noqa: F811
    person = {"full_name": "Awa Diop", "email": "awa@example.com", "password": "Secret123!", "country": "Senegal"}
    assert client.post("/auth/register", json=person).status_code == 200
    awa = Session(client, person["email"])
    assert (awa.user["country"], awa.user["selected_countries"]) == ("Senegal", ["Senegal"])
    kept = {**person, "selected_countries": ["Senegal"]}
    assert awa("PATCH", "/users/me", {**kept, "postal_code": "BP 1234"})["user"]["postal_code"] == "BP 1234"
    awa("PATCH", "/users/me", {**kept, "postal_code": "?!"}, 400)


def test_work_study_and_internships_of_the_country(client, approved, monkeypatch):  # noqa: F811
    from services.offer_store import BOARD, replace_offers

    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    replace_offers("lever:acme", BOARD, "Acme", [
        board_offer("1", "Stage comptabilité", location="Lyon, France"),
        board_offer("2", "Stage vente", location="Dakar, Senegal", _country="sn"),
    ])
    approved("POST", "/company/offers", {**DAKAR, "title": "Aide comptable", "contract_type": "Stage"})
    approved("POST", "/company/offers", {**DAKAR, "title": "Comptable confirmé"})
    client.post("/auth/register", json={"full_name": "Awa Diop", "email": "awa@example.com", "password": "Secret123!", "country": "Senegal"})
    found = Session(client, "awa@example.com")("GET", "/apprenticeships")["offers"]
    assert [offer["title"] for offer in found] == ["Aide comptable", "Stage vente"]


def test_an_internship_outside_france_has_no_french_figure(client, admin):  # noqa: F811
    school = {**SCHOOL, "country": "Senegal", "registration_number": "NINEA 001", "postal_code": "", "city": "Dakar"}
    assert client.post("/auth/register-school", json=school).status_code == 200
    session = Session(client, SCHOOL["email"])
    answer = session("POST", "/contracts/internship", {"starts_on": "2027-03-01", "ends_on": "2027-06-30", "weekly_hours": 40})
    assert answer["abroad"] and answer["hours"] == 704 and "hourly" not in answer
    assert "local_rules" in [step["key"] for step in answer["steps"]]


def test_the_agreement_outside_france(monkeypatch):
    from api.student_life import ContractBody
    from services import student_contracts

    written: list[str] = []
    monkeypatch.setattr(student_contracts, "compile_latex", lambda text: written.append(text) or b"%PDF")
    data = ContractBody(kind="internship", starts_on="2027-03-01", ends_on="2027-04-30", pay="50 000 F CFA par mois").texts()
    student_contracts.agreement_abroad(data, {"hours": 300}, "Senegal")
    assert "50 000 F CFA par mois" in written[0]
    assert not re.search("SIRET|sécurité sociale|euros|D124", written[0])


def test_an_offer_file_takes_the_country_of_the_company():
    lines = read_file("Titre;Contrat;Ville;Salaire minimum\nComptable;CDI;Dakar;250000".encode(), "Senegal")
    offer = lines[0]["offer"]
    assert (offer["country"], offer["pay_currency"], offer["pay_min"]) == ("Senegal", "XOF", 250_000)
    assert read_file("Titre;Contrat;Ville\nComptable;CDI;Lyon".encode())[0]["offer"]["country"] == "France"


@pytest.mark.parametrize("text,level", [("bepc obtenu", "cap"), ("dts en gestion", "bac2"), ("dess banque", "bac5"), ("wassce", "bac"), ("maitrise de soi", "")])
def test_diplomas_of_africa(text, level):
    assert diploma_level(text) == level


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="LaTeX is not installed")
def test_the_agreement_outside_france_is_a_pdf():
    from api.student_life import ContractBody
    from services.student_contracts import agreement_abroad

    data = ContractBody(kind="internship", starts_on="2027-03-01", ends_on="2027-04-30", pay="50 000 F CFA & repas").texts()
    assert agreement_abroad(data, {"hours": 300}, "Senegal").startswith(b"%PDF")
