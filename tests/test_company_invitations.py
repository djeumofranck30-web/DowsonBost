"""Filters on the detailed profile, and invitations to apply."""

from __future__ import annotations

import pytest

from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE,
    OFFER,
    admin,
    approved,
    candidate,
    client,
    company,
)

PROFILE = {
    "languages": [{"name": "Anglais", "level": "B1"}, {"name": "Espagnol", "level": ""}],
    "certifications": [{"name": "CACES R489", "issuer": "", "year": "2024"}],
    "driving_licences": ["B"],
    "available_from": "2030-05-01",
}
CHANGES = {key: value for key, value in CANDIDATE.items() if key not in ("email", "password")}
HELLO = {"message": "Bonjour Jeanne, souhaitez-vous postuler ?"}


@pytest.fixture()
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr("api.company.companies.notify", lambda *args, **values: sent.append((args, values)))
    return sent


@pytest.fixture()
def visible(candidate):  # noqa: F811
    candidate("PATCH", "/users/me", {**CHANGES, "background": PROFILE})
    candidate("PUT", "/me/visibility", {"visible": True})
    return candidate


def search(company, **filters):  # noqa: F811
    body = {"title": "Développeur Python", "min_score": 0, **filters}
    return company("POST", "/company/candidates/search", body)["candidates"]


@pytest.mark.parametrize(
    "filters,failed,unknown",
    [
        ({"certifications": ["CACES R489", "Permis B"]}, [], []),
        ({"certifications": ["Permis CE"]}, [], ["certifications"]),
        ({"languages": ["Anglais"], "language_level": "B1"}, [], []),
        ({"languages": ["Anglais"], "language_level": "C1"}, ["language_level"], []),
        ({"languages": ["Espagnol"], "language_level": "B1"}, [], ["language_level"]),
        ({"available_by": "2030-06-01"}, [], []),
    ],
)
def test_filters_read_the_profile(approved, visible, filters, failed, unknown):  # noqa: F811
    [found] = search(approved, **filters)
    assert (found["match"]["failed"], found["match"]["unknown"]) == (failed, unknown)
    # What is not written is not held against the candidate, unless the company asks for certainty.
    assert len(search(approved, **filters, confirmed_only=True)) == (0 if unknown else 1)


def test_a_later_availability_is_left_out_and_an_unknown_one_is_not(approved, visible):  # noqa: F811
    assert search(approved, available_by="2030-04-01") == []
    visible("PATCH", "/users/me", {**CHANGES, "background": {**PROFILE, "available_from": ""}})
    assert search(approved, available_by="2030-04-01")[0]["match"]["unknown"] == ["availability"]


def test_an_invitation_opens_the_offer_and_is_sent_once(approved, visible, mails):  # noqa: F811
    # Out of the search of the candidate: only the invitation shows it.
    offer = approved("POST", "/company/offers", {**OFFER, "contract_type": "CDD"})
    path = f"/company/candidates/{visible.user['id']}/invite"
    assert visible("GET", "/company-offers")["offers"] == []

    sent = approved("POST", path, {**HELLO, "offer_id": offer["id"]})
    approved("POST", path, {**HELLO, "offer_id": offer["id"]}, code=400)
    assert [args[1:] for args, _ in mails] == [("invitation", f"/offres/{offer['id']}")]
    [shown] = visible("GET", "/company-offers")["offers"]
    assert shown["id"] == offer["id"] and shown["invited"]
    messages = visible("GET", f"/me/company-conversations/{sent['conversation_id']}")["messages"]
    assert [m["body"] for m in messages] == [HELLO["message"]]
    assert search(approved)[0]["invited_offers"] == [offer["id"]]
    assert visible("GET", f"/company-offers/{offer['id']}")["invited"]


def test_invitation_refusals(approved, visible, mails):  # noqa: F811
    path = f"/company/candidates/{visible.user['id']}/invite"
    draft = approved("POST", "/company/offers", {**OFFER, "status": "draft"})
    approved("POST", path, {**HELLO, "offer_id": draft["id"]}, code=400)
    first, second = (approved("POST", "/company/offers", OFFER) for _ in range(2))
    visible("POST", f"/company-offers/{first['id']}/apply")
    approved("POST", path, {**HELLO, "offer_id": first["id"]}, code=400)

    third = approved("POST", "/company/offers", {**OFFER, "contract_type": "CDD"})
    chat = approved("POST", path, {**HELLO, "offer_id": third["id"]})["conversation_id"]
    visible("PUT", f"/me/company-conversations/{chat}/block", {"blocked": True})
    approved("POST", path, {**HELLO, "offer_id": second["id"]}, code=403)
    assert third["id"] not in [o["id"] for o in visible("GET", "/company-offers")["offers"]]


def test_hidden_candidates_cannot_be_invited(approved, candidate, mails):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    approved("POST", f"/company/candidates/{candidate.user['id']}/invite", {**HELLO, "offer_id": offer["id"]}, code=404)
    assert mails == []


def test_invitations_are_exported_and_deleted_with_the_offer(approved, visible, mails):  # noqa: F811
    from auth import get_user_by_id
    from services.gdpr_export import export_user_data

    offer = approved("POST", "/company/offers", OFFER)
    approved("POST", f"/company/candidates/{visible.user['id']}/invite", {**HELLO, "offer_id": offer["id"]})
    user = get_user_by_id(visible.user["id"])
    assert [i["title"] for i in export_user_data(user)["company_invitations"]] == [OFFER["title"]]
    approved("DELETE", f"/company/offers/{offer['id']}")
    assert export_user_data(user)["company_invitations"] == []
