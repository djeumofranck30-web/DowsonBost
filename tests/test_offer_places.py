"""An offer is kept when it is in the zone chosen, and only then."""

from __future__ import annotations

import pytest

from france_geo import FRANCE_REGIONS
from job_filters import infer_job_contract, infer_job_work_mode, job_matches_geography
from job_providers import _job_from_google_organic
from offer_places import french_departments
from services.quick_ranking import _areas

DEPARTMENTS = {code: (name, region) for region, found in FRANCE_REGIONS.items() for code, name in found}


def in_france(code: str, *cities: str, **fields) -> dict:
    name, region = DEPARTMENTS[code]
    return {
        "country": "France",
        "selected_countries": ["France"],
        "admin_regions": [region],
        "selected_departments": [{"code": code, "name": name, "region": region}],
        "selected_cities": list(cities),
        "all_cities": not cities,
        **fields,
    }


def abroad(country: str, **geo) -> dict:
    zone = {"level1": [], "level2": [], "cities": [], "all_cities": False, **geo}
    return {"country": country, "selected_countries": [country], "geo_by_country": {country: zone}}


def kept(location: str, profile: dict, **job) -> bool:
    return job_matches_geography({"title": "Comptable", "location": location, **job}, profile)


@pytest.mark.parametrize(
    ("location", "department"),
    [
        ("Nantes, Pays de la Loire, France", "44"),
        ("Tours, Centre-Val de Loire, France", "37"),
        ("Grenoble, Auvergne-Rhône-Alpes, France", "38"),
        ("Bordeaux, Nouvelle-Aquitaine, France", "33"),
        ("Saint-Étienne, 42000, France", "42"),
        ("St-Chamond, Auvergne-Rhône-Alpes, France", "42"),
        ("Marseille, Bouches-du-Rhône", "13"),
        ("Annecy, Haute-Savoie", "74"),
        ("Levallois-Perret, IDF, France", "92"),
        ("Vienne, Isère", "38"),
        ("Poitiers, Vienne", "86"),
        ("Bastia, 20200, France", "2B"),
        ("9th arrondissement of Paris, 75009, Paris, France", "75"),
        ("Lyon 3e", "69"),
        ("London, UK; Lyon, France", "69"),
    ],
)
def test_an_offer_fits_its_department_and_no_other(location, department):
    assert {code for code in DEPARTMENTS if kept(location, in_france(code))} == {department}


@pytest.mark.parametrize(
    "location", ["", "France", "Remote", "69115 Heidelberg", "Mountain View, California", "Paris, Texas, United States"]
)
def test_no_department_is_guessed(location):
    assert french_departments(location) == frozenset()
    assert not any(kept(location, in_france(code)) for code in DEPARTMENTS)


def test_several_cities_fit_each_of_their_departments():
    found = {code for code in DEPARTMENTS if kept("Paris, Bordeaux, Lille", in_france(code))}
    assert found == {"75", "33", "59"}


@pytest.mark.parametrize(
    ("location", "city", "department", "fits"),
    [
        ("Lyon, 69003, France", "Lyon", "69", True),
        ("Villeurbanne, 69100, France", "Lyon", "69", False),
        ("Aulnay-sous-Bois, Seine-Saint-Denis", "Saint-Denis", "93", False),
        ("Saint-Ouen, 93400, France", "Saint-Denis", "93", False),
        ("Artigues-près-Bordeaux, Nouvelle-Aquitaine, France", "Bordeaux", "33", False),
    ],
)
def test_a_chosen_french_city(location, city, department, fits):
    assert kept(location, in_france(department, city)) is fits


LIEGE = abroad("Belgique", level1=["Wallonie"], cities=["Liège"])
WALLONIA = abroad("Belgique", level1=["Wallonie"], all_cities=True)
BERLIN = abroad("Allemagne", level1=["Berlin"], all_cities=True)
MUNICH = abroad("Allemagne", level1=["Bayern"], cities=["Munich"])
BAVARIA = abroad("Allemagne", level1=["Bayern"], all_cities=True)
STOCKHOLM = abroad("Suede", level1=["Stockholm"], cities=["Stockholm"])


@pytest.mark.parametrize(
    ("location", "profile", "fits"),
    [
        ("Liège, Wallonie, Belgique", LIEGE, True),
        ("Charleroi, Wallonie, Belgique", LIEGE, False),
        ("Charleroi, , Belgium", WALLONIA, True),
        ("Anvers, Flandre, Belgique", WALLONIA, False),
        ("Berlin, BE, Germany", BERLIN, True),
        ("Hamburg, Germany", BERLIN, False),
        ("Amsterdam, Netherlands", BERLIN, False),
        ("München, BY, Germany", MUNICH, True),
        ("Nürnberg, BY, Germany", MUNICH, False),
        ("Nürnberg, BY, Germany", BAVARIA, True),
        ("Aachen, NRW, Germany", BAVARIA, False),
        ("Stockholm, Stockholm, Suède", STOCKHOLM, True),
        ("Täby, Stockholm, Suède", STOCKHOLM, False),
    ],
)
def test_a_zone_abroad(location, profile, fits):
    # The text of an offer often names the other offices of the company.
    text = "Bureaux à Liège, Berlin, Munich et Stockholm, en Wallonie et en Bayern."
    assert kept(location, profile, description=text) is fits


def test_remote_offers_without_a_place_are_for_those_who_want_remote_work():
    offer = {"description": "Poste en full remote", "source": "Jooble"}
    assert kept("France", in_france("69", work_mode="remote"), **offer)
    assert not kept("France", in_france("69", work_mode="tous"), **offer)
    assert not kept("Paris, France", in_france("69", work_mode="remote"), **offer)
    assert not kept("Remote, Germany", in_france("69", work_mode="remote"), **offer)


@pytest.mark.parametrize(
    ("title", "snippet", "location"),
    [
        ("Comptable - Marseille", "Rejoignez-nous", "Marseille, France"),
        ("Comptable", "Poste basé à Mérignac, CDI", "Merignac, France"),
        ("Accountant - Montréal, Canada", "Apply now", "Canada"),
        ("Comptable", "Rejoignez-nous", "N/A"),
    ],
)
def test_google_offers_never_take_the_place_searched(title, snippet, location):
    item = {"link": "https://jobs.ashbyhq.com/acme/123", "title": title, "snippet": f"{snippet}. Job, apply."}
    assert _job_from_google_organic(item, country="France")["location"] == location


@pytest.mark.parametrize(
    ("label", "title", "contract"),
    [
        ("CDD", "Comptable", "CDD"),
        ("Intérim", "Technicien - Temps plein", "Intérim"),
        ("MIS", "Comptable", "Intérim"),
        ("CDD", "Comptable en alternance", "Alternance"),
        ("CDI", "Comptable", "CDI"),
        ("Permanent contract", "Comptable", "CDI"),
        ("Fixed-term contract", "Comptable", "CDD"),
        ("Full-time", "Comptable", ""),
    ],
)
def test_contract_named_by_the_source(label, title, contract):
    assert infer_job_contract({"title": title, "contract_type": label, "description": ""}) == contract


@pytest.mark.parametrize(
    ("title", "contract"),
    [
        ("Ausbildung zum Kaufmann (m/w/d) 2027", "Alternance"),
        ("Auszubildende Pflegefachkraft", "Alternance"),
        ("Azubi Mechatroniker", "Alternance"),
        ("Duales Studium Informatik", "Alternance"),
        ("Apprentice Electrician", "Alternance"),
        ("Apprendista cuoco", "Alternance"),
        ("Aprendiz de cocina", "Alternance"),
        ("Leiter Ausbildung (m/w/d)", ""),
        ("Ausbilder Metall", ""),
        ("Elektriker mit abgeschlossener Ausbildung", ""),
        ("Apprenticeship Manager", ""),
        ("Praktikum Marketing", "Stage"),
        ("Ingeniero en prácticas", "Stage"),
        ("Tirocinio risorse umane", "Stage"),
        ("Estágio em contabilidade", "Stage"),
    ],
)
def test_work_study_and_internships_under_their_names_abroad(title, contract):
    assert infer_job_contract({"title": title, "contract_type": "", "description": ""}) == contract


def test_a_german_offer_asking_for_a_finished_training_is_not_work_study():
    offer = {"title": "Buchhalter", "contract_type": "", "description": "Sie haben eine abgeschlossene Ausbildung."}
    assert infer_job_contract(offer) == ""


def test_the_text_does_not_change_a_contract_named_by_the_source():
    offer = {"title": "Comptable", "contract_type": "CDI", "description": "Vous encadrez un alternant."}
    assert infer_job_contract(offer) == "CDI"


@pytest.mark.parametrize(
    ("text", "mode"),
    [
        ("Pas de télétravail", "onsite"),
        ("2 jours de télétravail par semaine", "hybrid"),
        ("Télétravail : 3 jours", "hybrid"),
        ("Full remote", "remote"),
        ("Équipe soudée", None),
    ],
)
def test_work_mode(text, mode):
    assert infer_job_work_mode({"title": "Comptable", "description": text}) == mode


def test_first_ranking_reads_the_departments_chosen_only():
    assert _areas(in_france("42")) == ["42"]
