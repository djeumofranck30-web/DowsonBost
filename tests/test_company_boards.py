"""Career boards read directly: addresses, countries, texts and alerts."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import job_providers
from company_boards import GREENHOUSE_BOARDS, LEVER_BOARDS, SMARTRECRUITERS_BOARDS
from job_filters import infer_job_contract, infer_job_experience_level
from job_providers import (
    CAREER_GOOGLE_QUERY_CAP,
    GOOGLE_QUERY_MAX_WORDS,
    _career_site_google_queries,
    search_jobs_direct_ats_boards,
)


def _answer(payload, status: int = 200) -> MagicMock:
    response = MagicMock(ok=status < 400, status_code=status)
    response.json.return_value = payload
    return response


@pytest.fixture
def boards(monkeypatch):
    """Only one company, whose addresses answer what the test chose."""

    def install(kind: str, answers: dict[str, MagicMock]) -> list[tuple[str, dict]]:
        for name in ("GREENHOUSE_BOARDS", "LEVER_BOARDS", "SMARTRECRUITERS_BOARDS"):
            monkeypatch.setattr(job_providers, name, (("acme", "Acme"),) if name == kind else ())
        for name in ("greenhouse_tokens", "lever_slugs", "smartrecruiters_companies"):
            monkeypatch.setattr(job_providers, name, lambda countries=None: ())
        monkeypatch.setattr(job_providers, "_reported_boards", {})
        calls: list[tuple[str, dict]] = []

        def fake_get(url, params=None, timeout=0):
            calls.append((url, params or {}))
            return answers[url]

        monkeypatch.setattr(job_providers.requests, "get", fake_get)
        return calls

    return install


GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
SMART = "https://api.smartrecruiters.com/v1/companies/acme/postings"


def _greenhouse_offer(number: int, title: str, place: str) -> dict:
    return {"id": number, "title": title, "absolute_url": f"https://acme.test/{number}", "location": {"name": place}}


def test_company_lists_have_no_duplicate() -> None:
    rows = [*GREENHOUSE_BOARDS, *LEVER_BOARDS, *SMARTRECRUITERS_BOARDS]
    assert len({name for _ident, name in rows}) == len(rows)


def test_foreign_offers_do_not_take_the_places_of_the_company(boards) -> None:
    abroad = [
        _greenhouse_offer(n, "Développeur Python", place)
        for n, place in enumerate(["Tokyo", "Chicago", "Bangalore, India", "SF, NY", "Paris, Texas, USA", "Remote", ""] * 2)
    ]
    local = [_greenhouse_offer(50, "Développeur Python", "London, UK; Lyon"), _greenhouse_offer(51, "Développeur", "Remote, France")]
    answers = {GREENHOUSE: _answer({"jobs": abroad + local})}
    answers |= {f"{GREENHOUSE}/{n}": _answer({"content": "&lt;p&gt;Missions &amp;amp; profil&lt;/p&gt;"}) for n in (50, 51)}
    boards("GREENHOUSE_BOARDS", answers)
    jobs = search_jobs_direct_ats_boards("Développeur Python", "Paris", countries=["France"])
    assert [job["url"] for job in jobs] == ["https://acme.test/50", "https://acme.test/51"]
    assert jobs[0]["description"] == "Missions & profil"
    assert not any(key.startswith("_") for job in jobs for key in job)


def test_smartrecruiters_links_open_a_page_and_carry_the_text(boards) -> None:
    offer = {
        "id": "7",
        "name": "Comptable H/F",
        "company": {"identifier": "AcmeGroup"},
        "location": {"country": "fr", "fullLocation": "Lille, Hauts-de-France, France"},
        "ref": f"{SMART}/7",
    }
    details = {"jobAd": {"sections": {"jobDescription": {"text": "<p>Tenue des comptes</p>"}}}}
    calls = boards("SMARTRECRUITERS_BOARDS", {SMART: _answer({"content": [offer]}), f"{SMART}/7": _answer(details)})
    (job,) = search_jobs_direct_ats_boards("Comptable", "", countries=["France"])
    assert job["url"] == "https://jobs.smartrecruiters.com/AcmeGroup/7"
    assert job["description"] == "Tenue des comptes"
    assert calls[0][1]["country"] == "fr"


def test_profile_filter_applies_before_and_after_reading_the_text(boards) -> None:
    offers = [_greenhouse_offer(n, "Comptable", "Paris, France") for n in (1, 2)]
    boards(
        "GREENHOUSE_BOARDS",
        {
            GREENHOUSE: _answer({"jobs": offers}),
            f"{GREENHOUSE}/1": _answer({"content": "refusée"}),
            f"{GREENHOUSE}/2": _answer({"content": "gardée"}),
        },
    )
    jobs = search_jobs_direct_ats_boards(
        "Comptable", "", countries=["France"], accept=lambda job: "refusée" not in job["description"]
    )
    assert [job["description"] for job in jobs] == ["gardée"]


def test_dead_address_is_reported_once_a_day(boards, monkeypatch) -> None:
    reported: list[str] = []
    monkeypatch.setattr(
        "services.admin_events.record_board_down", lambda **event: reported.append(event["company"])
    )
    boards("GREENHOUSE_BOARDS", {GREENHOUSE: _answer({}, status=404)})
    for _ in range(2):
        assert search_jobs_direct_ats_boards("Comptable", "", countries=["France"]) == []
    assert reported == ["Acme"]


def test_google_reads_every_query_to_the_end() -> None:
    for query in _career_site_google_queries("Ingénieur systèmes embarqués", "Paris, Lyon"):
        assert len(query.split()) <= GOOGLE_QUERY_MAX_WORDS


def test_google_covers_every_employer_over_the_days() -> None:
    every = set(_career_site_google_queries("comptable", "Paris", day=0))
    sent = {
        query
        for day in range(len(every))
        for query in _career_site_google_queries("comptable", "Paris", day=day)[:CAREER_GOOGLE_QUERY_CAP]
    }
    assert sent == every


@pytest.mark.parametrize(
    ("title", "text", "contract"),
    [
        ("Software Engineer", "At every stage of the project, 3-4 interview stages. Contract negotiations.", ""),
        ("Ingénieur", "Le secteur du contractant général.", ""),
        ("Stage développeur", "", "Stage"),
        ("Software Engineer Intern", "", "Stage"),
        ("Assistant RH", "Offre de stage de 6 mois.", "Stage"),
        ("Assistant RH", "Contrat en CDD de 6 mois.", "CDD"),
        ("Assistant RH en alternance", "Possibilité de CDI.", "Alternance"),
    ],
)
def test_contract_is_not_guessed_from_everyday_words(title, text, contract) -> None:
    assert infer_job_contract({"title": title, "description": text}) == contract


@pytest.mark.parametrize(
    ("title", "text", "level"),
    [
        ("Comptable", "Votre expertise, votre leadership et vos missions principales.", ""),
        ("Comptable", "Vous travaillez avec le directeur et le manager.", ""),
        ("Comptable", "Minimum 3 ans d'expérience.", "confirme"),
        ("Comptable", "Expérience de 2 à 5 ans.", "confirme"),
        ("Comptable", "0-2 ans d'expérience.", "junior"),
        ("Comptable", "At least 8 years of experience.", "senior"),
        ("Comptable", "5+ years of professional experience", "senior"),
        ("Comptable", "Notre groupe a fêté ses 10 ans.", ""),
        ("Comptable", "Poste ouvert aux jeunes diplômés.", "junior"),
        ("Lead développeur", "Débutants acceptés", "senior"),
    ],
)
def test_level_is_not_guessed_from_everyday_words(title, text, level) -> None:
    assert infer_job_experience_level({"title": title, "description": text}) == level
