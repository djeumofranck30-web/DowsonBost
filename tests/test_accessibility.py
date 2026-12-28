"""Offers that say they welcome disabled people."""

from __future__ import annotations

import pytest

from france_travail import _job_from_offer
from services.accessibility import says_accessible
from services.offer_store import BOARD, replace_offers
from tests.test_company_api import OFFER, admin, approved, candidate, client, company  # noqa: F401 - fixtures
from tests.test_offer_store import board_offer


@pytest.mark.parametrize(
    "text",
    [
        "À compétences égales, priorité aux personnes en situation de handicap.",
        "Ce poste est ouvert à toutes et tous, y compris aux personnes en situation de handicap.",
        "Tous nos postes sont accessibles aux travailleurs handicapés",
        "RQTH bienvenue",
        "Contactez notre référente handicap",
        "We welcome applications from people with disabilities.",
        "Schwerbehinderte Bewerber werden bevorzugt",
    ],
)
def test_says_so(text):
    assert says_accessible(text)


@pytest.mark.parametrize(
    "text",
    [
        "Vous accompagnez des adultes en situation de handicap au quotidien.",
        "Vous accueillez les personnes en situation de handicap et organisez leurs activités.",
        "Nous recrutons un AESH pour accompagner des enfants en situation de handicap",
        "Poste non accessible aux personnes en situation de handicap",
        "Without regard to race, disability or age",
        "Vendeur en boutique",
    ],
)
def test_does_not(text):
    assert not says_accessible(text)


def test_france_travail_tells_it():
    offer = {"id": "1", "intitule": "Vendeur"}
    assert _job_from_offer({**offer, "accessibleTH": True})["_accessible"]
    assert _job_from_offer({**offer, "entreprise": {"entrepriseAdaptee": True}})["_accessible"]
    assert not _job_from_offer(offer)["_accessible"]


def test_filter(approved, candidate, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    told = board_offer("1", "Vendeur", description="Poste ouvert aux personnes en situation de handicap.")
    replace_offers("lever:acme", BOARD, "Acme", [told, board_offer("2", "Vendeur"), {**board_offer("3", "Caissier"), "_accessible": True}])
    approved("POST", "/company/offers", {**OFFER, "title": "Vendeur"})
    ours = approved("POST", "/company/offers", {**OFFER, "title": "Vendeur", "accommodations": ["hours", "premises", "other"]})["id"]

    def found(query: str) -> list:
        return [offer.get("url", "")[-1:] or offer["id"] for offer in candidate("GET", f"/company-offers/all?accessible=true{query}")["offers"]]

    assert found("&title=vendeur") == [ours, "1"]
    # No job is needed here: these offers are few.
    assert sorted(found("")[1:]) == ["1", "3"]
    # In the order of the form, without what does not exist.
    assert candidate("GET", f"/company-offers/{ours}")["accommodations"] == ["premises", "hours"]
