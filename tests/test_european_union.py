"""Offers of the European public employment services, asked in the language of the country."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

import public_job_services
from job_filters import apply_strict_job_filters, job_matches_geography
from job_providers import configured_providers, countries_with_few_offers
from public_job_services import search_offers
from services import cv_analysis, job_search
from services.job_titles import offer_languages
from world_geo import COUNTRY_OPTIONS, FRENCH_COUNTRY_SPELLINGS

FOREM = {
    "titreoffre": "Comptable (F/H/X)", "nomemployeur": "ACME", "lieuxtravaillocalite": ["MALMEDY"],
    "lieuxtravailregion": ["Belgique", "Province de Liège", "RÉGION WALLONNE"],
    "lieuxtravailregionnuts": ["BE", "BE33", "BE3"], "metier": "Comptable interne",
    "typecontrat": "Intérimaire avec option sur durée indéterminée", "langues": ["Allemand"],
    "url": "https://www.leforem.be/recherche-offres/offre-detail/1", "datedebutdiffusion": str(date.today() - timedelta(days=2)),
}
SWEDISH = {
    "headline": "Redovisningsekonom", "employer": {"name": "Acme AB"},
    "webpage_url": "https://arbetsformedlingen.se/platsbanken/annonser/1",
    "description": {"text": "Vi söker en ekonom."}, "duration": {"label": "Tills vidare"},
    "employment_type": {"label": "Vanlig anställning"}, "publication_date": f"{date.today() - timedelta(days=2)}T10:00:00",
    "workplace_address": {"municipality": "Solna", "region": "Stockholms län", "country": "Sverige"},
}


@pytest.fixture()
def asked(monkeypatch):
    calls = []

    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return {"results": [FOREM, {"titreoffre": "Sans adresse"}], "hits": [SWEDISH]}

    def get(url, params=None, **_kwargs):
        calls.append(params)
        return Answer()

    monkeypatch.setattr(public_job_services.requests, "get", get)
    return calls


def test_offers_of_belgium(asked):
    (offer,) = search_offers("Comptable CDI", "Liège, Belgique", "be", max_age_days=7)
    oldest = (date.today() - timedelta(days=7)).isoformat()
    assert asked[0]["where"] == (
        'search(titreoffre, "Comptable") and (search(lieuxtravaillocalite, "Liège")'
        f' or search(lieuxtravailregion, "Liège")) and datedebutdiffusion >= date\'{oldest}\''
    )
    assert (offer["location"], offer["contract_type"], offer["source"]) == (
        "Malmedy, Wallonie, Belgique", "Intérim", "Le Forem",
    )
    wallonia = {"country": "Belgique", "admin_regions": ["Wallonie"]}
    assert job_matches_geography(offer, wallonia)
    assert not job_matches_geography(offer, {"country": "France"})


def test_a_title_cannot_change_the_query(asked):
    search_offers('x") or search(url, "a', 'Mons") or ("', "be")
    assert asked[0]["where"].count('"') == 6


@pytest.mark.parametrize("place,clause", [("Belgique", '"BE"'), ("Wallonie, Belgique", '"BE3"')])
def test_a_region_of_belgium_is_asked_by_its_code(asked, place, clause):
    search_offers("Comptable", place, "be")
    assert asked[0]["where"].endswith(f"lieuxtravailregionnuts = {clause}")


@pytest.mark.parametrize(
    "label,contract",
    [
        ("Durée indéterminée", "CDI"), ("Durée déterminée", "CDD"), ("Remplacement", "CDD"),
        ("Offre de contrat à durée type interim. avec option durée indéterminée", "Intérim"),
        ("Offre de contrat d'Indépendant", "Freelance"), ("Offre de contrat de stagiaire", "Stage"),
        ("Flexi-Jobs", ""),
    ],
)
def test_belgian_contracts(label, contract):
    assert public_job_services._belgian_contract(label) == contract


def test_offers_of_sweden(asked):
    (offer,) = search_offers("Redovisningsekonom", "Stockholm, Suède", "se")
    assert asked[0]["q"] == "Redovisningsekonom Stockholm"
    assert (offer["location"], offer["contract_type"]) == ("Solna, Stockholm, Suède", "CDI")
    profile = {"country": "Suede", "contract_type": "CDI"}
    assert len(apply_strict_job_filters([offer], profile)[0]) == 1


def test_these_services_need_no_key():
    assert "public_services" in configured_providers(secrets={})
    few = countries_with_few_offers({})
    assert "Pologne" in few and not {"Belgique", "Suede"} & set(few)


def test_every_country_of_the_union_has_a_language():
    union = [name for name in COUNTRY_OPTIONS if offer_languages([name])]
    assert len(union) == 25  # and French for France and Luxembourg
    assert offer_languages(["France", "Suede"]) == (("Suede", "suédois"),)


def test_the_title_is_translated_only_when_needed(monkeypatch):
    prompts = []

    def answer(_system, prompt):
        prompts.append(prompt)
        return '{"metier": "Comptable", "variantes": [], "locaux": {"Suède": "Redovisningsekonom", "Mars": "x"}}'

    monkeypatch.setattr(cv_analysis, "call_llm", answer)
    assert "locaux" not in cv_analysis.build_job_search_plan("Comptable")
    plan = cv_analysis.build_job_search_plan("Comptable", offer_languages(["Suede"]))
    assert plan["locaux"] == {"Suede": "Redovisningsekonom"}
    assert "locaux" not in prompts[0] and "- Suede : suédois" in prompts[1]


def test_each_country_is_first_asked_in_its_language(monkeypatch):
    searches = []

    def search(_provider, query, country, *_args, **_kwargs):
        searches.append((query, country))
        return {}

    monkeypatch.setattr(job_search, "_search_jobs_at_country_locations", search)
    monkeypatch.setattr(job_search, "_with_company_career_sites", lambda *_a, **_k: {})
    monkeypatch.setattr(job_search, "search_jobs_with_fallback", lambda *_a, **_k: {"jobs": []})
    job_search.search_jobs_for_profile(
        "all", "Comptable", "France", {"country": "France", "selected_countries": ["France", "Suede"]},
        local_titles={"Suede": "Redovisningsekonom"},
    )
    assert searches == [("Redovisningsekonom", "Suede"), ("Comptable", "France"), ("Comptable", "Suede")]


def test_countries_are_written_with_their_accents_on_both_sides():
    """Stored without: the interface and the page of an offer add them."""
    path = Path(__file__).resolve().parents[1] / "frontend/src/locales/countries/fr.json"
    assert json.loads(path.read_text(encoding="utf-8")) == FRENCH_COUNTRY_SPELLINGS
    assert set(FRENCH_COUNTRY_SPELLINGS) <= set(COUNTRY_OPTIONS)
