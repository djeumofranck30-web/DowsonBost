"""Work-study space: offers of the companies first, then those of the collected sources."""

from __future__ import annotations

import pytest

from job_filters import infer_job_contract
from services.offer_store import BOARD, replace_offers
from tests.test_company_api import OFFER, admin, approved, candidate, client, company  # noqa: F401 - fixtures
from tests.test_offer_store import board_offer, make_old

BOARD_OFFERS = [
    board_offer("1", "Alternance - Comptable", location="Bordeaux, France", published_at="2026-12-20T10:00:00Z"),
    board_offer("2", "Apprenti cuisinier", location="Lyon, France", published_at="2026-12-22T10:00:00Z"),
    board_offer("3", "Junior accountant", contract_type="Apprenticeship", published_at=1_790_000_000_000),
    board_offer("4", "Apprenti cuisinier", location="Lyon, France", published_at="2026-12-01T10:00:00Z"),
    # Not work-study, or not in France.
    board_offer("5", "Ingénieur électricité CFO / CFA"),
    board_offer("6", "Alternative investments analyst"),
    board_offer("7", "Comptable", description="Une première expérience en alternance est appréciée."),
    board_offer("8", "Alternance - Vendeur", location="Bruxelles, Belgique", _country="be"),
]


@pytest.fixture()
def offers(approved, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    replace_offers("lever:acme", BOARD, "Acme", BOARD_OFFERS)
    approved("POST", "/company/offers", OFFER)
    return approved("POST", "/company/offers", {**OFFER, "contract_type": "Alternance"})["id"]


def _found(answer) -> list:
    return [offer.get("url", "").rpartition("/")[2] or offer["id"] for offer in answer["offers"]]


def test_offers_of_the_site_come_first_then_the_newest(candidate, offers):  # noqa: F811
    answer = candidate("GET", "/apprenticeships")
    assert _found(answer) == [offers, "2", "1", "3"]
    assert answer["total"] == 4
    assert "score" in answer["offers"][0]
    assert not {"min_score", "strict_filters"} & set(answer["offers"][0])


@pytest.mark.parametrize(
    "query,found",
    [
        ("title=comptable", ["1", "3"]),  # also said in English
        ("place=lyon", ["2"]),
        ("place=nouvelle-aquitaine", ["1"]),  # the offer only names Bordeaux
        ("title=comptable&place=lyon", []),
        ("page=2", []),
    ],
)
def test_search(candidate, offers, query, found):  # noqa: F811
    assert _found(candidate("GET", f"/apprenticeships?{query}")) == found


def test_pages_go_on_from_one_kind_to_the_other(candidate, offers, monkeypatch):  # noqa: F811
    monkeypatch.setattr("services.apprenticeships.PAGE_SIZE", 2)
    pages = [_found(candidate("GET", f"/apprenticeships?page={page}")) for page in (1, 2, 3)]
    assert pages == [[offers, "2"], ["1", "3"], []]


def test_offers_no_longer_collected_are_left_out(candidate, offers):  # noqa: F811
    make_old()
    assert _found(candidate("GET", "/apprenticeships")) == [offers]


def test_only_for_signed_in_candidates(client, approved, offers):  # noqa: F811
    assert client.get("/apprenticeships").status_code == 401
    approved("GET", "/apprenticeships", code=403)


def test_electrical_currents_are_not_a_training_centre() -> None:
    assert infer_job_contract({"title": "Ingénieur électricité CFO / CFA", "contract_type": "CDI"}) == "CDI"
