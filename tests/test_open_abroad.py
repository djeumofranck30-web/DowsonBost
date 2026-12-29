"""A company that accepts candidates of another country, and the right to work asked when applying."""

from services.offer_pages import _facts
from services.offer_questions import WORK_PERMIT, WORK_PERMIT_TEXT
from tests.test_company_api import (  # noqa: F401 - fixtures
    OFFER, admin, approved, candidate, client, company,
)


def test_offers_open_to_candidates_abroad(approved, candidate, client):  # noqa: F811
    from services.company_offers import open_offers

    plain = approved("POST", "/company/offers", OFFER)["id"]
    abroad = approved("POST", "/company/offers", {**OFFER, "open_abroad": True})["id"]
    every = {offer["id"]: offer["open_abroad"] for offer in candidate("GET", "/company-offers/all")["offers"]}
    assert every == {plain: False, abroad: True}
    found = candidate("GET", "/company-offers/all?abroad=true")
    assert [offer["id"] for offer in found["offers"]] == [abroad] and found["elsewhere"] == 0
    assert client.get(f"/public-offers/{abroad}").json()["offer"]["open_abroad"] is True
    assert "Candidats à l'étranger" in dict(_facts(open_offers(abroad)[0]))


def test_the_right_to_work_informs_and_refuses_nobody(approved, candidate):  # noqa: F811
    offers = [approved("POST", "/company/offers", {**OFFER, "min_score": 0})["id"] for _ in range(3)]
    for offer, answers in zip(offers, ({WORK_PERMIT: "no"}, {}, {WORK_PERMIT: "maybe"}), strict=True):
        candidate("POST", f"/company-offers/{offer}/apply", {"answers": answers})
    read = [approved("GET", f"/company/offers/{offer}/applications")["applications"] for offer in offers]
    assert all(len(applications) == 1 and not applications[0]["unexpected"] for applications in read)
    kept = [approved("GET", f"/company/applications/{applications[0]['id']}")["answers"] for applications in read]
    assert kept == [[{"text": WORK_PERMIT_TEXT, "kind": "yesno", "answer": "no", "ok": None}], [], []]


def test_same_question_on_the_page():
    from pathlib import Path

    page = Path(__file__).parents[1] / "frontend/src/components/OpenAbroad.tsx"
    assert f'msg("{WORK_PERMIT_TEXT}")' in page.read_text(encoding="utf-8")
