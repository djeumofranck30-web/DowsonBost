"""Interview simulation: five questions, then one review of every answer."""

from __future__ import annotations

import json

import pytest

from services.gdpr_export import export_user_data
from services.interview_practice import QUESTIONS
from tests.test_applying_api import _setup
from tests.test_company_api import OFFER, admin, approved, candidate, client, company  # noqa: F401 - fixtures

PREP = {"questions": [{"question": f"Question {n} ?", "conseil": f"Conseil {n}", "reponse": f"Réponse {n}"} for n in range(8)], "a_poser": []}
REVIEW = {
    "reponses": [{"note": note, "bien": "Clair", "conseil": "Un exemple", "mieux": "Je…"} for note in (5, 4, 3, "4", 9)],
    "bilan": "Bon début.", "priorites": ["Donner un exemple", 3, ""],
}
ANSWERS = ["J'ai tenu une boutique pendant trois ans.", "", "Je veux apprendre avec votre équipe.", "Oui, chaque jour.", "Dès janvier, sans préavis."]


@pytest.fixture()
def ai(monkeypatch):
    import api.practice as practice

    asked = []

    def fake(system: str, prompt: str, **_: object) -> str:
        asked.append(prompt)
        return json.dumps(REVIEW if "RÉPONSE 1" in prompt else PREP)

    monkeypatch.setattr(practice, "call_llm", fake)
    return asked


def test_simulation_of_a_job(candidate, ai):  # noqa: F811
    candidate("POST", "/me/interview-practices", {}, code=400)
    started = candidate("POST", "/me/interview-practices", {"title": "Vendeur"})
    assert (started["title"], len(started["questions"]), started["review"]) == ("Vendeur", QUESTIONS, None)
    # « Parlez-moi de vous » comes first, and the prepared answers are kept for the end.
    assert started["questions"][0] == {"question": "Question 0 ?", "advice": "Conseil 0"}
    assert candidate("GET", "/me/interview-practices") == {"practices": []}

    path = f"/me/interview-practices/{started['id']}"
    candidate("POST", f"{path}/review", {"answers": ["", "  "]}, code=400)
    done = candidate("POST", f"{path}/review", {"answers": ANSWERS})
    # Out of five each; the question left out counts for nothing.
    assert [line["mark"] for line in done["review"]["answers"]] == [5, 0, 3, 4, 5]
    assert done["score"] == 68
    assert done["review"]["priorities"] == ["Donner un exemple"]
    assert done["questions"][0]["answer"] == "Réponse 0"
    assert len(ai) == 2 and "Python, Docker" in ai[1] and "(pas de réponse)" in ai[1]
    # Read again for free.
    assert candidate("POST", f"{path}/review", {"answers": ANSWERS}) == done
    assert len(ai) == 2

    retry = candidate("POST", "/me/interview-practices", {"again": started["id"]})
    assert [item["question"] for item in retry["questions"]] == [item["question"] for item in done["questions"]]
    assert len(ai) == 2
    (line,) = candidate("GET", "/me/interview-practices")["practices"]
    assert (line["score"], line["source"]) == (68, "job")
    assert len(export_user_data(candidate.user)["interview_practices"]) == 2
    candidate("DELETE", path)
    candidate("GET", path, code=404)


def test_simulation_of_an_offer_of_the_site(approved, candidate, ai):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)["id"]
    started = candidate("POST", "/me/interview-practices", {"offer_id": offer})
    assert started["title"] == OFFER["title"] and started["company"]
    assert OFFER["description"][:40] in ai[0]
    candidate("POST", "/me/interview-practices", {"offer_id": 999}, code=404)


def test_the_preparation_of_an_offer_serves_again(sqlite_db, ai):
    browser, _, result_id = _setup("practice@example.com")
    first = browser.post("/me/interview-practices", json={"result_id": result_id}).json()
    assert first["source"] == f"result:{result_id}" and len(ai) == 1
    second = browser.post("/me/interview-practices", json={"result_id": result_id}).json()
    assert len(ai) == 1
    # Three questions were left: they come before those already answered.
    asked = {item["question"] for item in first["questions"]}
    assert len({item["question"] for item in second["questions"]} - asked) == 3
    stranger, _, _ = _setup("practice-stranger@example.com")
    assert stranger.get(f"/me/interview-practices/{first['id']}").status_code == 404
    assert stranger.post(f"/me/interview-practices/{first['id']}/review", json={"answers": ANSWERS}).status_code == 404


def test_nothing_is_lost_when_the_ai_fails(candidate, ai, monkeypatch):  # noqa: F811
    import api.practice as practice

    started = candidate("POST", "/me/interview-practices", {"title": "Vendeur"})
    monkeypatch.setattr(practice, "call_llm", lambda *a, **k: "désolé")
    path = f"/me/interview-practices/{started['id']}"
    assert "toujours là" in candidate("POST", f"{path}/review", {"answers": ANSWERS}, code=502)["detail"]
    assert candidate("GET", path)["review"] is None


def test_daily_limit(candidate, ai, monkeypatch):  # noqa: F811
    monkeypatch.setattr("api.throttle.MAX_PRACTICES_A_DAY", 1)
    first = candidate("POST", "/me/interview-practices", {"title": "Vendeur"})
    candidate("DELETE", f"/me/interview-practices/{first['id']}")
    assert "1 simulations par jour" in candidate("POST", "/me/interview-practices", {"title": "Vendeur"}, code=429)["detail"]
