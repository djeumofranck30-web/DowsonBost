"""Searching outside France: no engine answers for another country than the one asked."""

from __future__ import annotations

import pytest

import job_providers
from job_filters import job_matches_geography
from job_providers import countries_with_few_offers, country_code, engine_covers_country
from services import job_search
from world_geo import COUNTRY_CODE_TO_NAME, COUNTRY_OPTIONS

KEYS = {
    "ADZUNA_ENABLED": "1",
    "ADZUNA_APP_ID": "id",
    "ADZUNA_APP_KEY": "key",
    "JOOBLE_API_KEY": "key",
    "CAREERJET_API_KEY": "key",
    "FRANCE_TRAVAIL_CLIENT_ID": "id",
    "FRANCE_TRAVAIL_CLIENT_SECRET": "secret",
}


def test_every_country_of_the_form_has_its_own_code():
    assert all(country_code(name).upper() in COUNTRY_CODE_TO_NAME for name in COUNTRY_OPTIONS)
    assert (country_code("Pologne"), country_code("Côte d’Ivoire"), country_code("Atlantide")) == ("pl", "ci", "")


@pytest.mark.parametrize("engine", ["adzuna", "jooble", "optioncarriere", "france_travail", "hellowork"])
def test_an_engine_without_the_country_is_not_asked(monkeypatch, engine):
    monkeypatch.setattr(job_search, "get_secret", lambda name, default="": KEYS.get(name, default))

    def refuse(*_args, **_kwargs):
        raise AssertionError("asked about a country it does not cover")

    monkeypatch.setattr(job_search.requests, "get", refuse)
    monkeypatch.setattr(job_providers.requests, "get", refuse)
    monkeypatch.setattr(job_providers.requests, "post", refuse)
    assert job_search.search_jobs(engine, "Développeur", "", "Cameroun") == []


def test_adzuna_is_asked_on_the_site_of_the_country(monkeypatch):
    monkeypatch.setattr(job_search, "get_secret", lambda name, default="": KEYS.get(name, default))
    asked = []
    monkeypatch.setattr(
        job_search, "search_jobs_adzuna", lambda query, location, code, **_k: asked.append(code) or []
    )
    for country in ("Pologne", "Autriche", "Inde", "France"):
        job_search.search_jobs("adzuna", "Développeur", "", country)
    assert asked == ["pl", "at", "in", "fr"]


@pytest.mark.parametrize(
    ("country", "location", "kept"),
    [
        ("Pologne", "Lyon", False),
        ("Pologne", "Nantes, Loire-Atlantique", False),
        ("Pologne", "Warszawa", True),
        ("Autriche", "Wien, Österreich", True),
        ("Canada", "Montréal, QC", True),
        ("Belgique", "Bruxelles", True),
        ("Cameroun", "Douala", True),
        ("France", "Lyon", True),
    ],
)
def test_french_cities_are_not_offers_of_another_country(country, location, kept):
    profile = {"country": country, "countries": country}
    assert job_matches_geography({"title": "Dev", "location": location}, profile) is kept


def test_welcome_to_the_jungle_names_the_country_in_full():
    hit = {"offices": [{"city": "Berlin", "country_code": "DE"}]}
    assert job_providers._wttj_location(hit) == "Berlin, Allemagne"
    job = {"title": "Dev", "location": "Berlin, Allemagne"}
    assert not job_matches_geography(job, {"country": "Pologne", "countries": "Pologne"})


def test_candidates_are_warned_about_countries_no_key_covers():
    adzuna = {"adzuna_app_id": "id", "adzuna_app_key": "key"}
    few = countries_with_few_offers(adzuna)
    assert {"Cameroun", "Portugal"} <= set(few)
    assert not {"France", "Pologne", "Belgique"} & set(few)
    assert countries_with_few_offers({"serpapi_api_key": "key"}) == []
    assert "Belgique" in countries_with_few_offers({})
    assert engine_covers_country("wttj", "Cameroun")
