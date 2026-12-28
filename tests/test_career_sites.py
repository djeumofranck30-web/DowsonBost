"""Career sites added by the administrators."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import job_providers
from services import career_sites, offer_store
from tests.test_admin_journal import _enter, _lines, client  # noqa: F401

SMART = "https://api.smartrecruiters.com/v1/companies/{}/postings"


@pytest.fixture()
def web(monkeypatch):
    """Acme has two offers on SmartRecruiters, under « Acme1 »; every other address is unknown."""
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    offers = [
        {"id": str(n), "name": title, "company": {"identifier": "Acme1", "name": "ACME"}, "location": {"country": "fr", "city": "Lille"}}
        for n, title in enumerate(("Comptable", "Vendeur"))
    ]
    asked = []

    def get(url, params=None, timeout=0):
        asked.append(url)
        known = url == SMART.format("Acme1")
        answer = MagicMock(ok=known, status_code=200 if known else 404)
        answer.json.return_value = {"totalFound": 2, "content": offers}
        return answer

    monkeypatch.setattr(career_sites.requests, "get", get)
    for name in ("GREENHOUSE_BOARDS", "LEVER_BOARDS", "SMARTRECRUITERS_BOARDS"):
        monkeypatch.setattr(job_providers, name, ())
    return asked


def test_found_by_name_added_read_then_removed(client, web):  # noqa: F811
    owner = _enter(client)
    (found,) = client.get("/api/admin/career-sites/search", params={"q": "Acme"}, headers=owner).json()["found"]
    assert (found["source"], found["offers"], found["examples"][0], found["known"]) == (
        "smartrecruiters:Acme1", 2, "Comptable · Lille", "")
    body = {"source": found["source"], "company": "Acme"}
    assert client.post("/api/admin/career-sites", json=body, headers=owner).status_code == 200
    # Read at once, without waiting for the next pass.
    (board,) = client.get("/api/admin/collection", headers=owner).json()["boards"]
    assert (board["company"], board["offers"], board["added"]) == ("Acme", 2, True)
    assert offer_store.count_offers() == 2
    assert client.post("/api/admin/career-sites", json=body, headers=owner).status_code == 400
    assert client.get("/api/admin/career-sites/search", params={"q": "Acme"}, headers=owner).json()["found"][0]["known"] == "Acme"

    assert client.post("/api/admin/career-sites/remove", json=body, headers=owner).json()["boards"] == []
    assert offer_store.count_offers() == 0
    assert client.post("/api/admin/career-sites/remove", json=body, headers=owner).status_code == 404
    assert [one["action"] for one in _lines(client, owner)[:2]] == ["career_site.remove", "career_site.add"]


@pytest.mark.parametrize(
    ("address", "asked"),
    [
        ("https://jobs.smartrecruiters.com/Acme1/744-comptable", SMART.format("Acme1")),
        ("jobs.lever.co/acme", "https://api.lever.co/v0/postings/acme"),
        ("https://job-boards.greenhouse.io/acme/jobs/1", "https://boards-api.greenhouse.io/v1/boards/acme/jobs"),
    ],
)
def test_an_address_leads_to_its_service_only(web, sqlite_db, address, asked):
    career_sites.find(address)
    assert web == [asked]


def test_nothing_else_is_asked(client, web):  # noqa: F811
    owner = _enter(client)
    for text in ("https://intranet.example.com/x", "http://127.0.0.1", "!!!"):
        assert client.get("/api/admin/career-sites/search", params={"q": text}, headers=owner).status_code == 400
    for source in ("smartrecruiters:../x", "other:acme", "smartrecruiters:Silent"):
        answer = client.post("/api/admin/career-sites", json={"source": source, "company": "X"}, headers=owner)
        assert answer.status_code == 400
    assert web == [SMART.format("Silent")]
