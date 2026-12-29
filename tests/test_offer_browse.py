"""Free search among the offers of the companies, saved offers, several contracts, and search status."""

from __future__ import annotations

import json

import pytest

import services.job_search as job_search
from job_filters import apply_strict_job_filters, search_contracts, wanted_contracts
from services.gdpr_export import export_user_data
from services.offer_store import BOARD, replace_offers
from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE,
    OFFER,
    admin,
    approved,
    candidate,
    client,
    company,
)
from tests.test_offer_store import board_offer

CHANGES = {key: value for key, value in CANDIDATE.items() if key not in ("email", "password")}


@pytest.fixture()
def offers(approved):  # noqa: F811
    bakery = {
        **OFFER, "title": "Vendeur en boulangerie", "contract_type": "CDD", "work_mode": "onsite",
        "region": "Auvergne-Rhône-Alpes", "department_code": "69", "city": "Lyon", "required_skills": ["Accueil"],
    }
    ids = {
        "python": approved("POST", "/company/offers", OFFER)["id"],
        "bakery": approved("POST", "/company/offers", bakery)["id"],
    }
    approved("POST", "/company/offers", {**OFFER, "status": "draft"})
    return ids


@pytest.mark.parametrize(
    "query,found",
    [
        ("", ["bakery", "python"]),  # newest first, drafts left out
        ("?title=developpeur", ["python"]),
        ("?title=vendeuse", ["bakery"]),
        ("?title=plombier", []),
        ("?company=ACM", ["bakery", "python"]),
        ("?company=Autre", []),
        ("?place=lyon", ["bakery"]),
        ("?place=ile-de-france", ["python"]),
        ("?place=lyon;paris", ["bakery", "python"]),
        ("?place=lyon, france;nantes;", ["bakery"]),
        ("?place=nantes;brest", []),
        ("?contract=CDD", ["bakery"]),
        ("?contract=CDD&contract=CDI", ["bakery", "python"]),
        ("?work_mode=onsite", ["bakery"]),
        ("?page=2", []),
    ],
)
def test_candidates_search_every_open_offer(candidate, offers, query, found):  # noqa: F811
    answer = candidate("GET", f"/company-offers/all{query}")
    names = {number: name for name, number in offers.items()}
    assert [names[offer["id"]] for offer in answer["offers"]] == found
    # The company's sorting criteria stay private.
    assert not any({"min_score", "strict_filters"} & set(offer) for offer in answer["offers"])


def test_the_list_is_only_for_signed_in_candidates(client, approved, offers):  # noqa: F811
    assert client.get("/company-offers/all").status_code == 401
    approved("GET", "/company-offers/all", code=403)
    # Each offer keeps its own public page, for the search engines.
    assert client.get(f"/public-offers/{offers['python']}").status_code == 200


def test_a_visitor_searches_without_an_account(client, offers, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    title = "Vendeur (H/F) - Lyon 3e"
    replace_offers("lever:acme", BOARD, "Acme", [board_offer("1", title, location="Lyon (69), France")])
    everything = client.get("/public-offers").json()
    assert [offer["id"] for offer in everything["offers"]] == [offers["bakery"], offers["python"]]
    assert not any({"min_score", "strict_filters", "score"} & set(offer) for offer in everything["offers"])

    ours, elsewhere = client.get("/public-offers?title=vendeur&place=lyon&minutes=30").json()["offers"]
    assert ours["id"] == offers["bakery"]
    # Its site is given once the account exists.
    assert elsewhere["title"] == title and elsewhere["url"] == ""
    several = client.get("/public-offers?title=vendeur&place=nantes;lyon").json()["offers"]
    assert [offer["title"] for offer in several] == [ours["title"], title]
    # Where the new account comes back to: this very offer.
    again = {"title": title, "company": elsewhere["company"], "place": elsewhere["location"]}
    assert [offer["title"] for offer in client.get("/public-offers", params=again).json()["offers"]] == [title]


def test_a_visitor_cannot_copy_every_offer(client, offers, monkeypatch):  # noqa: F811
    monkeypatch.setattr("api.throttle.PUBLIC_SEARCH_MAX_PER_IP", 2)
    assert [client.get("/public-offers").status_code for _ in range(3)] == [200, 200, 429]


def test_candidate_sees_scores_and_offers_outside_the_profile(candidate, offers):  # noqa: F811
    found = candidate("GET", "/company-offers/all")["offers"]
    assert [offer["id"] for offer in found] == [offers["bakery"], offers["python"]]
    assert found[1]["score"] > found[0]["score"]
    # Only what matches is in the list « for me ».
    assert [offer["id"] for offer in candidate("GET", "/company-offers")["offers"]] == [offers["python"]]


def test_wishes_do_not_stop_an_application_but_the_company_criteria_do(approved, candidate, offers):  # noqa: F811
    # Too far from the minimum score of the company.
    assert candidate("GET", f"/company-offers/{offers['bakery']}")["can_apply"] is False
    candidate("POST", f"/company-offers/{offers['bakery']}/apply", {}, code=403)
    # Right profile, another contract than the one in the profile.
    cdd = approved("POST", "/company/offers", {**OFFER, "contract_type": "CDD"})["id"]
    assert cdd not in [offer["id"] for offer in candidate("GET", "/company-offers")["offers"]]
    assert candidate("GET", f"/company-offers/{cdd}")["can_apply"] is True
    candidate("POST", f"/company-offers/{cdd}/apply", {})
    strict = approved(
        "POST", "/company/offers",
        {**OFFER, "required_skills": ["Python", "Docker", "Rust"], "min_score": 0, "strict_filters": True},
    )["id"]
    assert candidate("GET", f"/company-offers/{strict}")["can_apply"] is False


def test_saved_offers(client, approved, candidate, offers):  # noqa: F811
    def saved():
        return [(item["id"], item["online"]) for item in candidate("GET", "/me/saved-offers")["offers"]]

    for number in offers.values():
        candidate("PUT", f"/me/saved-offers/{number}")
        candidate("PUT", f"/me/saved-offers/{number}")
    assert sorted(saved()) == sorted((number, True) for number in offers.values())
    assert len(export_user_data(candidate.user)["saved_company_offers"]) == 2
    candidate("PUT", "/me/saved-offers/9999", code=404)
    # Applied to: followed among the applications instead.
    candidate("POST", f"/company-offers/{offers['python']}/apply", {})
    assert saved() == [(offers["bakery"], True)]
    bakery = approved("GET", f"/company/offers/{offers['bakery']}")
    approved("PUT", f"/company/offers/{offers['bakery']}", {**bakery, "status": "closed"})
    assert saved() == [(offers["bakery"], False)]
    approved("DELETE", f"/company/offers/{offers['bakery']}")
    assert saved() == []
    assert client.get("/me/saved-offers").status_code == 401


def test_several_contracts_in_the_profile(approved, candidate):  # noqa: F811
    cdd = approved("POST", "/company/offers", {**OFFER, "contract_type": "CDD"})["id"]
    assert candidate("GET", "/company-offers")["offers"] == []
    user = candidate("PATCH", "/users/me", {**CHANGES, "contract_types": ["CDD", "CDI"]})["user"]
    assert (user["contract_type"], user["contract_types"]) == ("CDI", ["CDI", "CDD"])
    assert [offer["id"] for offer in candidate("GET", "/company-offers")["offers"]] == [cdd]
    candidate("PATCH", "/users/me", {**CHANGES, "contract_types": ["CDI", "Bénévolat"]}, code=400)
    # An older interface only knows one contract.
    user = candidate("PATCH", "/users/me", {**CHANGES, "contract_type": "CDD"})["user"]
    assert user["contract_types"] == ["CDD"]


def test_offers_found_online_fit_any_chosen_contract():
    profile = {"contract_type": "CDI", "contract_types": ["CDI", "Freelance"], "salary_min": 40000, "daily_rate": 400}
    jobs = [
        {"title": f"Comptable {name}", "contract_type": name, "location": "Paris, France", "description": text}
        for name, text in (("CDI", ""), ("Freelance", "200 €/jour"), ("Freelance", "500 €/jour"), ("Stage", ""))
    ]
    kept, stats = apply_strict_job_filters(jobs, profile)
    # The day rate only counts for the freelance missions.
    assert [job["title"] for job in kept] == ["Comptable CDI", "Comptable Freelance"]
    assert (stats["rejected_contract"], stats["rejected_budget"]) == (1, 1)


@pytest.mark.parametrize(
    "contracts,searches",
    [
        (["CDD"], ["CDD"]),
        (["CDD", "CDI"], [""]),
        (["Alternance", "CDI"], ["CDI", "Alternance"]),
        (["Stage", "CDD", "CDI"], ["", "Stage"]),
        (["Stage", "Alternance"], ["Alternance", "Stage"]),
    ],
)
def test_searches_made_for_the_chosen_contracts(contracts, searches):
    assert search_contracts({"contract_types": contracts, "contract_type": contracts[0]}) == searches


def test_every_contract_is_searched_even_when_the_first_is_enough(monkeypatch):
    asked = []

    def answer(_provider, query, _country, _places, _metier, contract, *_args, **_kwargs):
        asked.append((query, contract))
        jobs = [{"title": f"{query} {n}", "company": "Acme", "location": "Paris, France", "url": f"{query}{n}"} for n in range(9)]
        return {"jobs": jobs, "providers_used": ["wttj"]}

    monkeypatch.setattr(job_search, "_search_jobs_at_country_locations", answer)
    monkeypatch.setattr(job_search, "_with_company_career_sites", lambda *_a, **_k: {})
    profile = {"contract_type": "CDI", "contract_types": ["CDI", "Alternance"], "country": "France"}
    job_search.cached_search_jobs(
        "wttj", "Comptable", "France", json.dumps(profile), "Comptable",
        contract_type="CDI", alternate_queries=("Aide comptable",), target_count=5,
    )
    assert asked == [("Comptable", "CDI"), ("Comptable alternance", "Alternance")]


def test_search_status(approved, candidate):  # noqa: F811
    def found(**filters):
        body = {"title": "Développeur Python", "min_score": 0, **filters}
        return [item["search_status"] for item in approved("POST", "/company/candidates/search", body)["candidates"]]

    candidate("PUT", "/me/visibility", {"visible": True})
    assert (found(), found(available_only=True)) == ([""], [])
    candidate("PUT", "/me/search-status", {"status": "open"})
    assert (found(), found(available_only=True)) == (["open"], [])
    candidate("PUT", "/me/search-status", {"status": "available"})
    assert found(available_only=True) == ["available"]
    # Not looking: nobody finds them nor writes first.
    candidate("PUT", "/me/search-status", {"status": "closed"})
    assert found() == []
    approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]}, code=404)
    candidate("PUT", "/me/search-status", {"status": "maybe"}, code=400)
    assert candidate("GET", "/users/me")["search_status"] == "closed"


def test_wanted_contracts_of_an_older_profile():
    assert wanted_contracts({"contract_type": "Stage"}) == ["Stage"]
    assert wanted_contracts({}) == ["CDI"]
