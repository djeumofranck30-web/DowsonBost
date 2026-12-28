"""Nobody learns who has an account, and a score does not depend on who the person is."""

from __future__ import annotations

import pytest

from services import company_team
from services.blind_cv import without_identity
from services.fairness import check_fairness
from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE,
    COMPANY,
    OFFER,
    Session,
    admin,
    approved,
    candidate,
    client,
    company,
)
from tests.test_schools import SCHOOL


@pytest.fixture()
def mails(monkeypatch):
    """What leaves, by address and kind. The confirmation codes stay with their address."""
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr(company_team, "email_configured", lambda: True)
    monkeypatch.setattr(
        "services.companies.send_mail",
        lambda email, _name, _locale, kind, *rest, **options: sent.append((email, kind)) or True,
    )
    monkeypatch.setattr(
        "email_service.send_email_confirmation_code", lambda email, code, **_: sent.append((email, code)) or (True, "")
    )
    return sent


def _sign_up(client, path, body):  # noqa: F811
    """Every answer somebody gets from the sign-up to a wrong code."""
    first = client.post(path, json=body)
    login = {"email": body["email"], "password": body["password"]}
    asked = client.post("/auth/login", json=login)
    wrong = client.post("/auth/login", json={**login, "code": "ZZZZZZZZ"})
    return [(r.status_code, r.text.replace(body["email"], "…")) for r in (first, asked, wrong)]


@pytest.mark.parametrize("path, body", [
    ("/auth/register", {"full_name": "Autre", "password": "Another123!"}),
    ("/auth/register-company", {**COMPANY, "password": "Another123!"}),
    ("/auth/register-school", {**SCHOOL, "password": "Another123!"}),
])
def test_an_address_already_taken_gets_the_answers_of_a_new_one(client, candidate, mails, path, body):  # noqa: F811
    known = _sign_up(client, path, {**body, "email": CANDIDATE["email"]})
    assert known == _sign_up(client, path, {**body, "email": "nobody@example.com"})
    assert [code for code, _ in known] == [200, 403, 403]
    # Only the owner of the mailbox is told, and their account is still theirs.
    assert [kind for email, kind in mails if email == CANDIDATE["email"]] == ["account_exists"]
    assert not [kind for _, kind in mails if kind.endswith("to_approve")][1:]
    assert Session(client, CANDIDATE["email"]).user["full_name"] == CANDIDATE["full_name"]


def test_without_mail_service_the_address_is_named(client, candidate):  # noqa: F811
    answer = client.post("/auth/register", json={"full_name": "Autre", "email": CANDIDATE["email"], "password": "Another123!"})
    assert answer.status_code == 400


def test_a_new_address_already_taken_looks_free(candidate, company, mails, monkeypatch):  # noqa: F811
    monkeypatch.setattr("email_service.send_email_change_code", lambda email, code, **_: (True, ""))
    ask = lambda email: candidate("POST", "/users/me/email", {"email": email, "password": "Secret123!"})["message"]  # noqa: E731
    assert ask(COMPANY["email"]).replace(COMPANY["email"], "…") == ask("free@example.com").replace("free@example.com", "…")
    assert (COMPANY["email"], "account_exists") in mails


def test_a_recruiter_does_not_learn_who_is_registered(approved, candidate, mails):  # noqa: F811
    answers = [
        approved("POST", "/company/team/invitations", {"email": email}) for email in (CANDIDATE["email"], "new@acme.fr")
    ]
    assert answers[0] == answers[1] == {"link": ""}
    assert [kind for _, kind in mails] == ["team_exists", "team"]
    assert len(approved("GET", "/company/team")["invitations"]) == 2


def test_the_ai_reads_the_work_and_not_the_person():
    text = without_identity(
        "Jeanne MARTIN\nMme Jeanne Martin, 34 ans\nMariée, 2 enfants\nNée le 02/03/1990\n12 rue des Lilas, 69002 Lyon\n"
        "jeanne.martin@example.com - 06 12 34 56 78\nNationalité : française\n25 ans d'expérience\n"
        "Rédactrice, Marie Claire, 2018 - 2020\nGarde d'enfants de 3 à 6 ans\nBudget de 1 200 000 euros",
        {"full_name": "Jeanne Martin"},
    )
    assert text.splitlines() == [
        "25 ans d'expérience", "Rédactrice, Marie Claire, 2018 - 2020", "Garde d'enfants de 3 à 6 ans",
        "Budget de 1 200 000 euros",
    ]


def test_the_score_is_the_same_whoever_the_person_is(admin):  # noqa: F811
    report = admin("GET", "/api/admin/fairness")
    assert report["compared"] == check_fairness()["compared"] > 50
    assert (report["score_changed"], report["ai_reads_it"]) == (0, 0)


def test_a_person_can_be_asked_to_read_a_file_under_the_minimum(approved, candidate):  # noqa: F811
    offer = approved("POST", "/company/offers", {
        **OFFER, "required_skills": ["Cobol", "Fortran"], "min_experience_years": 20, "min_score": 100,
    })
    path = f"/company-offers/{offer['id']}/apply"
    candidate("POST", path, {"message": "Bonjour"}, code=403)
    candidate("POST", path, {"message": "Bonjour", "review": True})
    assert approved("GET", f"/company/offers/{offer['id']}/applications")["applications"][0]["asked_review"]


def test_security_contact(client, monkeypatch):  # noqa: F811
    assert client.get("/.well-known/security.txt").status_code == 404
    monkeypatch.setenv("PRIVACY_CONTACT_EMAIL", "contact@example.com")
    assert "Contact: mailto:contact@example.com" in client.get("/.well-known/security.txt").text
