"""Lists shared by everyone: nothing personal in them, and an offer withdrawn leaves them at once."""

from __future__ import annotations

import threading
import time

import pytest

from services import company_offers, shared_reads
from services.offer_store import BOARD, replace_offers
from services.reports import _remove_offer, _suspend
from services.shared_reads import shared_list
from services.travel import save_home
from tests.test_company_api import OFFER, admin, approved, candidate, client, company  # noqa: F401 - fixtures
from tests.test_offer_store import board_offer


def test_read_once_for_everyone_who_asks_together():
    reads, answers = [], []

    def read():
        reads.append(1)
        time.sleep(0.05)
        return ["offer"]

    threads = [threading.Thread(target=lambda: answers.append(shared_list("k", read))) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(reads) == 1 and answers == [["offer"]] * 8
    assert not shared_reads._reading


def test_read_again_after_a_while(monkeypatch):
    assert shared_list("k", lambda: [1]) == [1]
    assert shared_list("k", lambda: [2]) == [1]
    monkeypatch.setattr(shared_reads, "SHARED_SEC", 0)
    assert shared_list("k", lambda: [2]) == [2]


def test_empty_or_failed_reads_are_not_kept():
    assert shared_list("k", list) == []
    with pytest.raises(ValueError):
        shared_list("k", lambda: [int("no answer")])
    assert shared_list("k", lambda: [1]) == [1]


def test_memory_is_bounded(monkeypatch):
    monkeypatch.setattr(shared_reads, "MAX_ROWS", 5)
    for key in "abc":
        shared_list(key, lambda: [0, 0])
    assert list(shared_reads._lists) == ["b", "c"]


@pytest.fixture()
def shared(approved, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    # Nothing is read again because time went by.
    monkeypatch.setattr(company_offers, "_LIST_SEC", 3600)
    replace_offers("lever:acme", BOARD, "Acme", [board_offer("1", "Alternance - Comptable", location="Lyon, France")])
    return approved("POST", "/company/offers", {**OFFER, "contract_type": "Alternance"})["id"]


PAGES = ("/apprenticeships", "/company-offers/all?title=comptable", "/company-offers/all")


def _numbers(candidate, page) -> list:  # noqa: F811
    return [offer["id"] for offer in candidate("GET", page)["offers"] if "id" in offer]


@pytest.mark.parametrize("withdraw", ["remove", "suspend", "close"])
def test_withdrawn_at_once(candidate, approved, shared, withdraw):  # noqa: F811
    assert _numbers(candidate, "/apprenticeships") == _numbers(candidate, "/company-offers/all") == [shared]
    if withdraw == "remove":
        _remove_offer(str(shared))
    elif withdraw == "suspend":
        _suspend(str(company_offers.open_offers(shared)[0]["company_id"]))
    else:
        approved("PUT", f"/company/offers/{shared}", {**OFFER, "status": "closed"})
    assert [_numbers(candidate, page) for page in PAGES] == [[], [], []]
    assert company_offers.open_offers(shared) == []


def test_new_offer_shown_at_once(candidate, approved, shared):  # noqa: F811
    assert _numbers(candidate, "/company-offers/all") == [shared]
    other = approved("POST", "/company/offers", OFFER)["id"]
    assert set(_numbers(candidate, "/company-offers/all")) == {shared, other}


def test_nothing_personal_is_shared(candidate, shared):  # noqa: F811
    save_home(candidate("GET", "/users/me")["id"], "Lyon", "69003", "France", "car")
    shown = [offer for page in PAGES for offer in candidate("GET", page)["offers"]]
    assert any(offer["travel"] for offer in shown if offer.get("url"))
    kept = [offer for _, offers in shared_reads._lists.values() for offer in offers]
    assert kept
    for offer in kept:
        assert not {"travel", "result_id", "application_status", "score"} & {*offer.view, *offer.job}
    for offer in company_offers._whole_list[2]:
        assert not {"travel", "application_status", "score", "match", "invited"} & set(offer)
