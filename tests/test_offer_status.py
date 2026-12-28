"""Before applying: is the offer still online?"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
import requests

import france_travail
from persistence import best_open_offers, get_analysis_result, list_dashboard_results
from services import offer_status
from services.offer_status import CLOSED, OPEN, UNKNOWN, check_offer

PAGE = "https://emploi.test/1"


@pytest.fixture
def web(monkeypatch):
    """Addresses that answer; every other one is unreachable."""
    pages: dict[str, MagicMock] = {}

    def get(url, **_kwargs):
        if url not in pages:
            raise requests.ConnectionError(url)
        return pages[url]

    def add(url: str, text: str = "", status: int = 200, data=None) -> None:
        pages[url] = MagicMock(ok=status < 400, status_code=status, text=text)
        pages[url].json.return_value = data if data is not None else {}

    monkeypatch.setattr(offer_status.requests, "get", get)
    monkeypatch.setattr(offer_status, "fetch_page", get)
    return add


@pytest.mark.parametrize(
    ("link", "address"),
    [
        ("https://jobs.lever.co/swile/91d323f2-fb63-42c3-b416-bd5c936d4c72", "https://api.lever.co/v0/postings/swile/91d323f2-fb63-42c3-b416-bd5c936d4c72"),
        ("https://jobs.smartrecruiters.com/Talan/744000168774356-data", "https://api.smartrecruiters.com/v1/companies/Talan/postings/744000168774356"),
        ("https://job-boards.greenhouse.io/algolia/jobs/6288671004", "https://boards-api.greenhouse.io/v1/boards/algolia/jobs/6288671004"),
        ("https://careers.datadoghq.com/detail/7194969/?gh_jid=7194969", "https://boards-api.greenhouse.io/v1/boards/datadog/jobs/7194969"),
    ],
)
def test_the_recruiting_software_answers(web, link, address) -> None:
    job = {"url": link, "company": "Datadog"}
    assert check_offer(job) == UNKNOWN  # unreachable
    web(address)
    assert check_offer(job) == OPEN
    web(address, data={"active": False})
    assert check_offer(job) == CLOSED
    web(address, status=404)
    assert check_offer(job) == CLOSED
    web(address, status=500)
    assert check_offer(job) == UNKNOWN


def posting(until: str) -> str:
    return f'<script type="application/ld+json">{json.dumps({"@type": "JobPosting", "validThrough": until})}</script>'


@pytest.mark.parametrize(
    ("page", "status", "answer"),
    [
        ("", 404, CLOSED),
        ("", 403, UNKNOWN),
        ("<h1>Vendeur</h1>", 200, UNKNOWN),
        ("<p>Cette offre n&#39;est plus <b>disponible</b>.</p>", 200, CLOSED),
        ("<p>This job is no longer available</p>", 200, CLOSED),
        ("<script>var a = 'Cette offre a expiré'</script><h1>Vendeur</h1>", 200, UNKNOWN),
        ("<p>Les offres qui ne sont plus disponibles sont archivées.</p>", 200, UNKNOWN),
        (posting("2020-01-31T00:00"), 200, CLOSED),
        (posting("2999-01-31"), 200, OPEN),
        (posting("2020-01-31") + posting("2999-01-31"), 200, UNKNOWN),
    ],
)
def test_other_sites_are_read(web, page, status, answer) -> None:
    web(PAGE, page, status)
    assert check_offer({"url": PAGE}) == answer


def test_another_site_answers_when_the_first_says_nothing(web) -> None:
    web(PAGE, "", 404)
    copies = [{"source": "Adzuna", "url": PAGE}]
    assert check_offer({"url": "https://muet.test", "other_sources": copies}) == CLOSED
    assert check_offer({"url": ""}) == UNKNOWN


@pytest.mark.parametrize(("status", "answer"), [(200, OPEN), (204, CLOSED), (404, CLOSED), (500, UNKNOWN)])
def test_france_travail_is_asked_with_its_keys(monkeypatch, status, answer) -> None:
    keys = {"FRANCE_TRAVAIL_CLIENT_ID": "id", "FRANCE_TRAVAIL_CLIENT_SECRET": "secret"}
    monkeypatch.setattr(offer_status, "get_secret", lambda key, default="": keys.get(key, default))
    monkeypatch.setattr(france_travail, "_access_token", lambda *a, **k: "jeton")
    asked = []
    monkeypatch.setattr(
        france_travail.requests, "get", lambda url, **_k: asked.append(url) or MagicMock(status_code=status)
    )
    assert check_offer({"url": "https://candidat.francetravail.fr/offres/recherche/detail/201ABCD"}) == answer
    assert asked == ["https://api.francetravail.io/partenaire/offresdemploi/v2/offres/201ABCD"]


def test_a_closed_offer_is_marked_and_leaves_the_home_page(sqlite_db, monkeypatch) -> None:
    import api.applying as applying
    from tests.test_applying_api import _setup

    client, user, result_id = _setup("closed@example.com")
    user_id = int(user["id"])

    def ask(answer: str) -> bool:
        monkeypatch.setattr(applying, "check_offer", lambda _job: answer)
        assert client.post(f"/results/{result_id}/availability").json() == {"status": answer}
        return list_dashboard_results(user_id)[0]["job"]["offline"]

    assert len(best_open_offers(user_id)) == 1
    assert ask(CLOSED) is True
    assert best_open_offers(user_id) == []
    assert ask(UNKNOWN) is True  # no answer changes nothing
    assert ask(OPEN) is False
    assert "offline" not in get_analysis_result(user_id, result_id)["job"]
    other, _, _ = _setup("other@example.com")
    assert other.post(f"/results/{result_id}/availability").status_code == 404
