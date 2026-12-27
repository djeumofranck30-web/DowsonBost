"""Offers collected in advance: what is kept, for how long, and when a search uses them."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest

import france_travail
import job_providers
from database import adapt_sql, connect
from job_providers import JOB_PROVIDER_FRANCE_TRAVAIL, search_jobs_direct_ats_boards
from services import job_search, offer_collection
from services.offer_store import (
    BOARD,
    SEARCH,
    count_offers,
    find_offers,
    purge_offers,
    replace_offers,
    searches_to_collect,
    stored_boards,
)

KEYS = {"FRANCE_TRAVAIL_CLIENT_ID": "id", "FRANCE_TRAVAIL_CLIENT_SECRET": "secret"}


@pytest.fixture(autouse=True)
def store(sqlite_db, monkeypatch):
    from persistence import init_persistence_tables

    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    init_persistence_tables()


def board_offer(name: str, title: str = "Comptable", **fields) -> dict:
    return {
        "title": title,
        "company": "Acme",
        "location": "Paris, France",
        "url": f"https://acme.test/{name}",
        "description": "",
        "contract_type": "",
        "source": "Site carrière",
        "published_at": 1_790_000_000_000,
        "_country": "fr",
        "_details_url": f"https://api.acme.test/{name}",
        **fields,
    }


def make_old(hours: int = 100) -> None:
    from services.offer_store import _ago

    with connect() as conn:
        conn.execute(adapt_sql("UPDATE offer_sources SET collected_at = ?"), (_ago(hours=hours),))


def test_a_closed_offer_disappears_with_the_next_collection() -> None:
    replace_offers("lever:acme", BOARD, "Acme", [board_offer("1"), board_offer("2")])
    replace_offers("lever:acme", BOARD, "Acme", [board_offer("2", title="Comptable senior")])
    assert purge_offers() == 1
    (job,) = stored_boards(["lever:acme", "lever:other"], ["comptable"], ["fr"])["lever:acme"]
    assert (job["title"], job["published_at"]) == ("Comptable senior", 1_790_000_000_000)


def test_old_offers_are_neither_used_nor_kept() -> None:
    replace_offers("lever:acme", BOARD, "Acme", [board_offer("1")])
    make_old()
    assert stored_boards(["lever:acme"], [], []) == {}
    assert find_offers([("comptable",)], ["fr"], []) == []
    purge_offers()
    assert count_offers() == 0


def test_boards_are_read_from_the_store_and_their_text_only_once(monkeypatch) -> None:
    monkeypatch.setattr(job_providers, "GREENHOUSE_BOARDS", ())
    monkeypatch.setattr(job_providers, "SMARTRECRUITERS_BOARDS", ())
    monkeypatch.setattr(job_providers, "LEVER_BOARDS", (("acme", "Acme"),))
    for name in ("greenhouse_tokens", "smartrecruiters_companies", "lever_slugs"):
        monkeypatch.setattr(job_providers, name, lambda _countries: ())
    read = MagicMock(return_value={"content": "<p>Tenue des comptes</p>"})
    monkeypatch.setattr(job_providers, "_board_json", read)
    replace_offers(
        "lever:acme",
        BOARD,
        "Acme",
        [board_offer("1"), board_offer("2", title="Vendeur"), board_offer("3", _country="us")],
    )
    for _ in range(2):
        job_providers.clear_board_cache()
        (job,) = search_jobs_direct_ats_boards("Comptable", "", countries=["France"])
        assert (job["url"], job["description"]) == ("https://acme.test/1", "Tenue des comptes")
        assert not [name for name in job if name[0] == "_"]
    read.assert_called_once()  # the text; the list itself was never asked


def ft_offer(number: int, department: str = "33", contract: str = "CDI") -> dict:
    return {
        "id": f"{number}X",
        "intitule": "Comptable (H/F)",
        "description": "Écrire à rh@acme.test ou au 05 56 00 00 00.",
        "dateCreation": f"{date.today() - timedelta(days=2)}T08:00:00.000Z",
        "lieuTravail": {"libelle": f"{department} - Ville", "codePostal": f"{department}000"},
        "typeContrat": contract,
    }


@pytest.fixture
def api(monkeypatch):
    """France Travail with 151 offers for each search."""
    offers = [ft_offer(n, "33" if n < 3 else "75", "CDI" if n else "CDD") for n in range(151)]
    calls: list[dict] = []

    def get(_url, *, params, **_kwargs):
        calls.append(params)
        first, last = map(int, params["range"].split("-"))
        response = MagicMock(ok=True, status_code=206)
        response.json.return_value = {"resultats": offers[first : last + 1]}
        return response

    monkeypatch.setattr(france_travail, "_access_token", lambda *a, **k: "jeton")
    monkeypatch.setattr(france_travail.requests, "get", get)
    monkeypatch.setattr(france_travail.time, "sleep", lambda _s: None)
    monkeypatch.setattr("services.offer_collection.get_secret", lambda key, default="": KEYS.get(key, default))
    monkeypatch.setattr(job_search, "get_secret", lambda key, default="": KEYS.get(key, default))
    monkeypatch.setattr(offer_collection, "whole_boards", lambda: [])
    return calls


def search(place: str = "Gironde, France") -> list[dict]:
    return job_search.search_jobs(JOB_PROVIDER_FRANCE_TRAVAIL, "Comptable H/F", place, "France", "CDI", 0)


def test_a_search_made_once_is_ready_for_the_next_candidates(api) -> None:
    search()
    assert len(api) == 1  # first time: asked live, and remembered
    assert searches_to_collect() == [("france_travail:comptable", "Comptable")]
    counts = offer_collection.run_due_offer_collection()
    assert (counts["searches"], counts["offers"], len(api)) == (2, 151, 5)  # and the work-study offers

    jobs = search()
    assert {job["url"].rsplit("/", 1)[1] for job in jobs} == {"1X", "2X"}  # Gironde and CDI only
    assert len(api) == 5
    # The licence leaves the contact details out.
    assert "rh@" not in jobs[0]["description"] and "05 56" not in jobs[0]["description"]
    assert offer_collection.run_due_offer_collection()["searches"] == 0  # not twice in four hours


def test_titles_of_the_candidates_are_collected_before_their_first_analysis(api) -> None:
    from auth import register_user

    ok, message = register_user(
        "Jane Doe", "jane@example.com", "Secret123!",
        target_job_title="Comptable", contract_type="CDI", experience_level="confirme",
        selected_countries=["France"], admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, message
    assert offer_collection.run_due_offer_collection()["searches"] >= 1


def test_very_common_title_is_asked_live_for_one_area(api, monkeypatch) -> None:
    monkeypatch.setattr(france_travail, "MAX_PAGES", 1)
    search()
    offer_collection.run_due_offer_collection()
    before = len(api)
    search()
    assert len(api) == before + 1


def test_failed_collection_keeps_the_previous_offers(api, monkeypatch) -> None:
    replace_offers("france_travail:comptable", SEARCH, "Comptable", [board_offer("1")])
    make_old(hours=5)
    monkeypatch.setattr(offer_collection, "collect_offers", MagicMock(side_effect=RuntimeError("503")))
    counts = offer_collection.run_due_offer_collection()
    assert (counts["searches"], counts["offers"]) == (0, 1)


def test_whole_smartrecruiters_board_or_nothing(monkeypatch) -> None:
    pages = {
        0: {"totalFound": 101, "content": [{"id": str(n), "name": "Vendeur"} for n in range(100)]},
        100: {"totalFound": 101, "content": [{"id": "100", "name": "Vendeur"}]},
    }
    monkeypatch.setattr(job_providers, "_board_json", lambda _u, _c, params: pages.get(params["offset"]))
    assert len(job_providers._fetch_whole_smartrecruiters_board("acme", "Acme")) == 101
    del pages[100]
    assert job_providers._fetch_whole_smartrecruiters_board("acme", "Acme") == []


def test_store_can_be_switched_off(monkeypatch) -> None:
    replace_offers("lever:acme", BOARD, "Acme", [board_offer("1")])
    monkeypatch.setenv("OFFER_STORE_ENABLED", "0")
    assert stored_boards(["lever:acme"], [], []) == {}
    assert offer_collection.run_due_offer_collection() == {}
