"""Journeys from the home of the candidate to the offers."""

from __future__ import annotations

import pytest

from services import travel
from services.gdpr_export import export_user_data
from services.offer_store import BOARD, replace_offers
from tests.test_company_api import OFFER, admin, approved, candidate, client, company  # noqa: F401 - fixtures
from tests.test_offer_store import board_offer

HOME = {"city": "Lyon", "postal_code": "69003", "country": "France", "mode": "car"}
LYON = travel.locate("Lyon", "FR", "69")


@pytest.mark.parametrize(
    "city,department,km,car",
    [("Villeurbanne", "69", 4, 15), ("Vienne", "38", 32, 40), ("Bourgoin-Jallieu", "38", 53, 50), ("Paris", "75", 511, None)],
)
def test_time_of_a_journey(city, department, km, car):
    found = travel.journey(LYON, [travel.locate(city, "FR", department)], "car")
    assert (found["km"], found["minutes"]) == (km, car)


def test_each_way_of_travelling():
    assert [travel.minutes(4, mode) for mode in travel.MODES] == [15, 25, 20, 55]
    assert travel.minutes(20, "walk") is None
    assert travel.minutes(50, "bike") is None


@pytest.mark.parametrize(
    "location,same",
    [
        ("Lyon, 69003, France", ("Lyon", "69")),
        ("Lyon 3e Arrondissement, France", ("Lyon", "69")),
        ("St-Étienne Cedex 2, France", ("Saint-Étienne", "42")),
        ("Saint-Denis, 97400, France", ("Saint-Denis", "974")),
        ("Saint-Denis, 93200, France", ("Saint-Denis", "93")),
    ],
)
def test_places_of_an_offer(location, same):
    (point,) = travel.locate_text(location, "")
    assert travel.journey(point, [travel.locate(same[0], "FR", same[1])], "car")["km"] < 5


@pytest.mark.parametrize("location", ["Remote", "France", "Île-de-France, France", "Nulle-Part-sur-Mer, France", ""])
def test_no_time_when_the_place_is_not_told(location):
    assert travel.locate_text(location, "") == ()


def test_the_nearest_place_counts():
    places = travel.locate_text("Paris, France; Villeurbanne, France", "FR")
    assert travel.journey(LYON, places, "car")["km"] == 4


def test_offers_say_how_far_they_are(approved, candidate, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    near = board_offer("1", "Vendeur", location="Villeurbanne, 69100, France")
    far = board_offer("2", "Vendeur", location="Lille, 59000, France")
    replace_offers("lever:acme", BOARD, "Acme", [near, far])
    ours = approved("POST", "/company/offers", {**OFFER, "title": "Vendeur", "work_mode": "remote", "city": ""})["id"]
    office = approved("POST", "/company/offers", {**OFFER, "title": "Vendeur", "work_mode": "onsite", "city": "Paris"})["id"]
    search = "/company-offers/all?title=vendeur"
    assert {offer["travel"] for offer in candidate("GET", search)["offers"]} == {None}

    assert candidate("PUT", "/me/travel", HOME) == {"home": HOME}
    found = {offer.get("url", "")[-1:] or offer["id"]: offer["travel"] for offer in candidate("GET", search)["offers"]}
    assert found["1"] == {"km": 4, "minutes": 15, "mode": "car", "same_city": False}
    assert found["2"]["minutes"] is None
    assert found[ours] is None
    assert candidate("GET", f"/company-offers/{office}")["travel"]["km"] == 511
    # At home there is no journey.
    kept = candidate("GET", f"{search}&minutes=30")["offers"]
    assert [offer.get("url", "")[-1:] or offer["id"] for offer in kept] == [ours, "1"]

    assert candidate("GET", "/me/travel")["home"]["city"] == "Lyon"
    assert candidate("DELETE", "/me/travel") == {"home": None}
    assert candidate("GET", "/me/travel") == {"home": None}


def test_home_is_private(approved, candidate):  # noqa: F811
    candidate("PUT", "/me/travel", HOME)
    user = candidate("GET", "/users/me")
    assert "Lyon" not in str(user)
    assert export_user_data(user)["travel"] == HOME
    candidate("PUT", "/me/travel", {**HOME, "city": "Nulle-Part"}, code=400)
    candidate("PUT", "/me/travel", {**HOME, "mode": "rocket"}, code=400)
