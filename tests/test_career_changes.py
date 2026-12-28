"""Jobs near the one of the candidate."""

from __future__ import annotations

import pytest

from services import career_changes
from services.offer_store import BOARD, replace_offers
from tests.test_company_api import OFFER, admin, approved, candidate, client, company  # noqa: F401 - fixtures
from tests.test_offer_store import board_offer

NOBODY = {"id": 0}


def _near(title: str, cv: dict | None = None) -> list[str]:
    return [job["name"] for job in career_changes.suggest(NOBODY, cv, title)["jobs"]]


def test_the_list_is_whole():
    rome = {line.split("|")[0] for line in open("data/rome_jobs.csv", encoding="utf-8")}
    jobs = career_changes._jobs()
    # Said on the page.
    assert len(jobs) == 93
    assert set(jobs) <= rome
    used = {name for job in jobs.values() for name in job["uses"]}
    # Every trade is written with the same words as the jobs.
    assert {name for words in career_changes._USED.values() for name in words.split()} == used
    assert all(job["training"] in (0, 1, 2) and job["course"] and job["english"] for job in jobs.values())


@pytest.mark.parametrize(
    "title,first",
    [
        ("Caissière", "Vendeur en magasin"),
        ("Comptable", "Gestionnaire de paie"),
        ("Chauffeur livreur", "Chauffeur VTC"),
        ("Aide-soignante", "Auxiliaire de puériculture"),
        ("Professeur de français", "Formateur professionnel"),
    ],
)
def test_nearest_job(title, first):
    assert _near(title)[0] == first


def test_never_the_job_of_today():
    assert "Agent de sécurité" not in _near("Agent de sécurité")
    assert "Vendeur en magasin" not in _near("Vendeuse")


def test_no_step_down_for_an_engineer():
    jobs = career_changes.suggest(NOBODY, None, "Ingénieur mécanique")["jobs"]
    assert jobs and not [job for job in jobs if job["physical"] and not job["training"]]


def test_the_cv_adds_what_the_job_does_not_say():
    learn = lambda cv: next(job for job in career_changes.suggest(NOBODY, cv, "Vendeur")["jobs"] if job["code"] == "D1301")  # noqa: E731
    assert "lead" in learn(None)["to_learn"]
    assert "lead" in learn({"criteria": {"competences_techniques": ["Encadrement d'équipe"]}})["held"]


def test_unknown_job():
    assert career_changes.suggest(NOBODY, None, "Zorglub") == {"title": "Zorglub", "known": False, "jobs": []}


def test_offers_behind_each_job(approved, candidate, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    replace_offers("lever:acme", BOARD, "Acme", [board_offer("1", "Fleuriste H/F", location="Lyon, France"), board_offer("2", "Plombier")])
    approved("POST", "/company/offers", {**OFFER, "title": "Fleuriste"})
    assert candidate("GET", "/me/career-changes/offers?code=D1209&code=N1101") == {"D1209": 2, "N1101": 0}
    assert candidate("GET", "/me/career-changes/D1209") == {"figures": None, "scope": "", "region": "", "schools": []}
    candidate("GET", "/me/career-changes/Z9999", code=404)
    # Without a title: the last job of the profile, or the one looked for.
    assert candidate("GET", "/me/career-changes")["title"] == "Développeur Python"
