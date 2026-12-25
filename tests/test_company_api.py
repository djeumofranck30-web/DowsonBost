"""Company area: sign-up, approval, offers, candidate search, applications and chat."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.companies import valid_siret

SIRET = "73282932000074"
COMPANY = {
    "email": "rh@acme.fr",
    "password": "Secret123!",
    "contact_name": "Rita Holm",
    "phone": "01 02 03 04 05",
    "name": "Acme",
    "country": "France",
    "registration_number": "732 829 320 00074",
    "sector": "Informatique",
    "size": "10-49",
    "address": "1 rue de la Paix",
    "postal_code": "75002",
    "city": "Paris",
    "website": "acme.fr",
}
OFFER = {
    "title": "Développeur Python",
    "description": "Vous développez nos services internes avec une équipe de cinq personnes à Paris.",
    "contract_type": "CDI",
    "country": "France",
    "region": "Île-de-France",
    "department_code": "75",
    "city": "Paris",
    "required_skills": ["Python"],
    "min_score": 60,
    "status": "published",
}
CANDIDATE = {
    "full_name": "Jeanne Martin",
    "email": "jeanne@example.com",
    "password": "Secret123!",
    "phone": "0611223344",
    "target_job_title": "Développeur Python",
    "selected_countries": ["France"],
    "admin_regions": ["Île-de-France"],
    "selected_departments": [{"code": "75", "name": "Paris", "region": "Île-de-France"}],
    "selected_cities": ["Paris"],
}


class Session:
    def __init__(self, client: TestClient, email: str) -> None:
        answer = client.post("/auth/login", json={"email": email, "password": "Secret123!"}).json()
        self.client, self.user = client, answer["user"]
        self.headers = {"Authorization": f"Bearer {answer['access_token']}"}

    def __call__(self, method: str, path: str, body=None, code: int = 200):
        response = self.client.request(method, path, json=body, headers=self.headers)
        assert response.status_code == code, response.text
        return response.json()


@pytest.fixture()
def client(sqlite_db):
    from api.main import app

    return TestClient(app)


@pytest.fixture()
def admin(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "boss@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "AdminPass123!")
    token = client.post(
        "/api/admin/login", json={"email": "boss@example.com", "password": "AdminPass123!"}
    ).json()["access_token"]
    session = Session.__new__(Session)
    session.client, session.headers = client, {"Authorization": f"Bearer {token}"}
    return session


@pytest.fixture()
def company(client):
    assert client.post("/auth/register-company", json=COMPANY).status_code == 200
    return Session(client, "rh@acme.fr")


@pytest.fixture()
def candidate(client):
    from persistence import upsert_active_cv_document

    assert client.post("/auth/register", json=CANDIDATE).status_code == 200
    session = Session(client, "jeanne@example.com")
    upsert_active_cv_document(
        session.user["id"], "cv", "Jeanne Martin, 06 11 22 33 44. Python, Docker.",
        {"competences_techniques": ["Python", "Docker"]},
    )
    return session


@pytest.fixture()
def approved(admin, company):
    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "approved"})
    return company


def test_siret_check_digit():
    assert valid_siret(SIRET)
    assert not valid_siret("73282932000075")
    assert not valid_siret("123")


@pytest.mark.parametrize(
    "change",
    [
        {"registration_number": "12345678901234"},
        {"city": ""},
        {"sector": "Magie"},
        {"phone": "12"},
        {"website": "javascript://alert.fr"},
    ],
)
def test_sign_up_refuses_incomplete_details(client, change):
    assert client.post("/auth/register-company", json={**COMPANY, **change}).status_code == 400


def test_sign_up_and_email_already_used(client, company):
    profile = company("GET", "/company")["company"]
    assert company.user["account_type"] == "company"
    assert (profile["status"], profile["registration_number"], profile["website"]) == (
        "pending", SIRET, "https://acme.fr",
    )
    assert client.post("/auth/register-company", json=COMPANY).status_code == 400
    assert client.post("/auth/register", json={**CANDIDATE, "email": "rh@acme.fr"}).status_code == 400


def test_each_side_keeps_to_its_routes(company, candidate):
    for method, path in (("GET", "/me/workspace"), ("GET", "/company-offers"), ("GET", "/analyses/1")):
        company(method, path, code=403)
    for path in ("/company", "/company/conversations"):
        candidate("GET", path, code=403)


def test_nothing_is_visible_before_approval(admin, company, candidate):
    candidate("PUT", "/me/visibility", {"visible": True})
    company("POST", "/company/offers", OFFER)
    company("POST", "/company/candidates/search", {}, code=403)
    company("POST", "/company/conversations", {"candidate_id": candidate.user["id"]}, code=403)
    assert candidate("GET", "/company-offers")["offers"] == []

    listed = admin("GET", "/api/admin/companies")["companies"]
    assert [(item["name"], item["status"], item["offers"]) for item in listed] == [("Acme", "pending", 1)]
    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "approved"})
    assert len(candidate("GET", "/company-offers")["offers"]) == 1


def test_changing_the_siret_needs_a_new_approval(approved):
    details = {key: value for key, value in COMPANY.items() if key not in ("email", "password")}
    assert approved("PUT", "/company", {**details, "description": "Bonjour"})["status"] == "approved"
    assert approved("PUT", "/company", {**details, "name": "Autre"})["status"] == "pending"


def test_offers_are_shown_by_match(approved, candidate):
    approved("POST", "/company/offers", {**OFFER, "title": "Développeur Python senior", "required_skills": ["Python", "Go"]})
    approved("POST", "/company/offers", OFFER)
    approved("POST", "/company/offers", {**OFFER, "contract_type": "Stage"})
    approved("POST", "/company/offers", {**OFFER, "status": "draft"})
    approved("POST", "/company/offers", {**OFFER, "status": "closed"})
    offers = candidate("GET", "/company-offers")["offers"]
    assert [offer["title"] for offer in offers] == ["Développeur Python", "Développeur Python senior"]
    assert offers[0]["match"]["score"] == 100 and offers[0]["company"]["name"] == "Acme"
    assert offers[1]["match"]["missing"] == ["Go"]


def test_incomplete_offer_stays_a_draft(approved):
    body = {"title": "Vendeur", "status": "published"}
    approved("POST", "/company/offers", body, code=400)
    draft = approved("POST", "/company/offers", {**body, "status": "draft"})
    approved("PUT", f"/company/offers/{draft['id']}", {**OFFER, "closes_on": "2020-01-01"}, code=400)
    published = approved("PUT", f"/company/offers/{draft['id']}", OFFER)
    assert published["status"] == "published" and published["published_at"]


def test_search_needs_the_candidate_agreement_and_hides_contact_details(approved, candidate):
    query = {"title": "Développeur Python", "required_skills": ["Python"]}
    assert approved("POST", "/company/candidates/search", query)["candidates"] == []
    approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]}, code=404)

    candidate("PUT", "/me/visibility", {"visible": True})
    [found] = approved("POST", "/company/candidates/search", query)["candidates"]
    assert found["name"] == "Jeanne M." and found["match"]["score"] == 100
    assert not {"email", "phone", "cv_text"} & set(found)
    for secret in ("jeanne@example.com", "11 22 33", "0611223344", "Martin"):
        assert secret not in str(found)

    candidate("PUT", "/me/visibility", {"visible": False})
    assert approved("POST", "/company/candidates/search", query)["candidates"] == []


def test_application_gives_the_full_file_until_withdrawn(approved, candidate):
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply")
    candidate("POST", f"/company-offers/{offer['id']}/apply", code=400)

    [row] = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"]
    full = approved("GET", f"/company/applications/{row['id']}")
    assert (full["name"], full["email"], full["score"]) == ("Jeanne Martin", "jeanne@example.com", 100)
    assert "Docker" in full["cv_text"]
    approved("PATCH", f"/company/applications/{row['id']}", {"status": "interview"})
    assert candidate("GET", "/company-offers")["applications"][0]["status"] == "interview"
    assert candidate("GET", "/company-applications")["applications"][0]["company"] == "Acme"
    counts = candidate("GET", "/applications/control-center")
    assert (counts["applied"], counts["waiting"], counts["response_rate"]) == (1, 0, 100)
    approved("DELETE", f"/company/offers/{offer['id']}", code=400)

    candidate("DELETE", f"/company-applications/{row['id']}")
    approved("GET", f"/company/applications/{row['id']}", code=404)


def test_offer_outside_the_profile_opens_only_when_invited(approved, candidate):
    offer = approved("POST", "/company/offers", {**OFFER, "contract_type": "CDD"})
    candidate("POST", f"/company-offers/{offer['id']}/apply", code=404)
    candidate("PUT", "/me/visibility", {"visible": True})
    approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"], "offer_id": offer["id"]})
    candidate("POST", f"/company-offers/{offer['id']}/apply")


def test_chat(approved, candidate, monkeypatch):
    mails = []
    monkeypatch.setattr("services.companies.notify", lambda *args, **values: mails.append((args[0], values)))
    candidate("PUT", "/me/visibility", {"visible": True})
    space = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]})["id"]
    assert candidate("GET", "/me/company-conversations")["conversations"] == []

    approved("POST", f"/company/conversations/{space}", {"body": "Bonjour"})
    approved("POST", f"/company/conversations/{space}", {"body": "Êtes-vous disponible ?"})
    assert mails == [(candidate.user["id"], {"sender": "Acme"})]
    assert candidate("GET", "/me/workspace")["company_unread"] == 2
    messages = candidate("GET", f"/me/company-conversations/{space}")["messages"]
    assert [message["body"] for message in messages] == ["Bonjour", "Êtes-vous disponible ?"]
    assert candidate("GET", "/me/workspace")["company_unread"] == 0

    candidate("POST", f"/me/company-conversations/{space}", {"body": "Oui"})
    assert approved("GET", "/company")["unread"] == 1
    candidate("PUT", f"/me/company-conversations/{space}/block", {"blocked": True})
    approved("POST", f"/company/conversations/{space}", {"body": "Encore moi"}, code=403)
    assert approved("POST", "/company/candidates/search", {"min_score": 0})["candidates"] == []


def test_a_company_cannot_read_another_one(client, admin, approved, candidate):
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply")
    application = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"][0]["id"]
    space = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]})["id"]
    client.post("/auth/register-company", json={**COMPANY, "email": "rh@rival.fr", "name": "Rival"})
    rival = Session(client, "rh@rival.fr")
    admin("POST", f"/api/admin/companies/{rival.user['id']}/status", {"status": "approved"})
    for path in (
        f"/company/offers/{offer['id']}",
        f"/company/offers/{offer['id']}/applications",
        f"/company/offers/{offer['id']}/candidates",
        f"/company/applications/{application}",
        f"/company/conversations/{space}",
    ):
        rival("GET", path, code=404)
    rival("PUT", f"/company/offers/{offer['id']}", OFFER, code=404)
    rival("DELETE", f"/company/offers/{offer['id']}", code=404)


def test_support_chat_with_the_administrator(admin, company):
    company("POST", "/api/support/messages", {"body": "Bonjour, mon compte ?"})
    [row] = admin("GET", "/api/admin/support/conversations")["conversations"]
    assert row["full_name"] == "Acme (Rita Holm)" and row["unread"] == 1
    assert admin("GET", "/api/admin/users") == []
    admin("GET", "/api/admin/statistics")


@pytest.mark.parametrize("leaver", ["company", "candidate"])
def test_deleting_an_account_removes_everything_shared(approved, candidate, leaver):
    from database import connect

    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply")
    space = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]})["id"]
    approved("POST", f"/company/conversations/{space}", {"body": "Bonjour"})
    exported = candidate("GET", "/users/me/export")
    assert exported["company_applications"] and exported["company_conversations"][0]["messages"]
    assert approved("GET", "/users/me/export")["company"]["name"] == "Acme"

    (approved if leaver == "company" else candidate)("DELETE", "/users/me")
    with connect() as conn:
        for table in ("company_applications", "company_conversations", "company_messages"):
            assert conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"] == 0, table


def test_notification_email_is_escaped(company, monkeypatch):
    from services.companies import notify

    sent = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr(
        "email_service.send_alert_email", lambda *args, **values: sent.append((args, values)) or (True, "")
    )
    notify(company.user["id"], "message", "/messages", sender="<b>X</b>\nBcc: a@b.c")
    (to, subject, body), _ = sent[0]
    assert to == "rh@acme.fr" and "\n" not in subject and "<b>X" not in body


@pytest.fixture()
def mails(monkeypatch):
    """(address, subject) of every e-mail sent."""
    sent = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr(
        "email_service.send_alert_email", lambda to, subject, *_a, **_k: sent.append((to, subject)) or (True, "")
    )
    return sent


def test_offer_without_required_skill_stays_a_draft(approved):
    approved("POST", "/company/offers", {**OFFER, "required_skills": []}, code=400)
    approved("POST", "/company/offers", {**OFFER, "required_skills": [], "status": "draft"})


def test_candidate_is_told_of_each_decision_once(approved, candidate, mails):
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply")
    row = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"][0]["id"]
    mails.clear()
    for status in ("shortlisted", "shortlisted", "received", "rejected"):
        approved("PATCH", f"/company/applications/{row}", {"status": status})
    assert mails == [
        ("jeanne@example.com", "Bonne nouvelle pour votre candidature : Développeur Python"),
        ("jeanne@example.com", "Réponse à votre candidature : Développeur Python"),
    ]


def test_administrator_is_told_of_a_company_to_approve(client, admin, company, mails):
    details = {key: value for key, value in COMPANY.items() if key not in ("email", "password")}
    company("PUT", "/company", {**details, "description": "Encore en attente"})
    assert mails == []
    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "approved"})
    mails.clear()
    company("PUT", "/company", {**details, "name": "Autre"})
    client.post("/auth/register-company", json={**COMPANY, "email": "rh@rival.fr", "name": "Rival"})
    assert [mail for mail in mails if mail[0] == "boss@example.com"] == [
        ("boss@example.com", "Entreprise à valider : Autre"),
        ("boss@example.com", "Entreprise à valider : Rival"),
    ]


def test_opened_application_is_no_longer_new(approved, candidate):
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply")
    [row] = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"]
    assert not row["seen"] and approved("GET", "/company")["offers"][0]["new_applications"] == 1
    approved("GET", f"/company/applications/{row['id']}")
    [row] = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"]
    assert row["seen"] and approved("GET", "/company")["offers"][0]["new_applications"] == 0


def test_expired_offer_is_marked(approved):
    from database import connect

    offer = approved("POST", "/company/offers", {**OFFER, "closes_on": "2999-01-01"})
    assert offer["expired"] is False
    with connect() as conn:
        conn.execute("UPDATE company_offers SET closes_on = '2020-01-01'")
    assert approved("GET", "/company")["offers"][0]["expired"] is True


def test_suspended_company_loses_access_to_candidates(admin, approved, candidate):
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply")
    row = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"][0]["id"]
    space = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]})["id"]
    status = f"/api/admin/companies/{approved.user['id']}/status"
    admin("POST", status, {"status": "refused"})
    for path in (
        f"/company/offers/{offer['id']}/applications",
        f"/company/applications/{row}",
        "/company/conversations",
        f"/company/conversations/{space}",
    ):
        approved("GET", path, code=403)
    approved("PATCH", f"/company/applications/{row}", {"status": "hired"}, code=403)
    approved("GET", f"/company/offers/{offer['id']}")
    admin("POST", status, {"status": "approved"})
    approved("GET", f"/company/applications/{row}")


def test_administrator_sees_companies_with_the_same_number(client, admin, company):
    client.post("/auth/register-company", json={**COMPANY, "email": "faux@rival.fr", "name": "Faux Acme"})
    listed = admin("GET", "/api/admin/companies")["companies"]
    assert {item["name"]: item["same_number"] for item in listed} == {"Acme": ["Faux Acme"], "Faux Acme": ["Acme"]}


@pytest.mark.parametrize(
    "results,expected",
    [
        ([{"nom_complet": "ACME SAS", "etat_administratif": "A",
           "siege": {"siret": SIRET, "etat_administratif": "A", "adresse": "1 RUE"}}], ("found", True)),
        ([{"nom_complet": "BOULANGERIE DURAND", "etat_administratif": "A", "siege": {},
           "matching_etablissements": [{"siret": SIRET, "etat_administratif": "F"}]}], ("closed", False)),
        ([], ("missing", False)),
        (None, ("unavailable", False)),
    ],
)
def test_siret_is_compared_with_the_register(admin, company, monkeypatch, results, expected):
    import requests

    class Answer:
        def raise_for_status(self):
            if results is None:
                raise requests.HTTPError("503")

        def json(self):
            return {"results": results}

    monkeypatch.setattr("services.company_registry.requests.get", lambda *_a, **_k: Answer())
    found = admin("GET", f"/api/admin/companies/{company.user['id']}/registry")
    assert (found["state"], found["same_name"]) == expected


def test_applications_and_chats_are_deleted_two_years_after_the_last_contact(approved, candidate):
    from datetime import datetime, timedelta, timezone

    from database import connect
    from services.data_retention import purge_old_data

    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply")
    space = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]})["id"]
    approved("POST", f"/company/conversations/{space}", {"body": "Bonjour"})
    now = datetime.now(timezone.utc)
    with connect() as conn:
        conn.execute("UPDATE company_applications SET created_at = '2020-01-01', updated_at = '2020-01-01'")
        conn.execute("UPDATE company_conversations SET created_at = '2020-01-01'")
    kept = purge_old_data(now + timedelta(days=700))
    assert (kept["company_applications"], kept["company_chats"]) == (0, 0)
    gone = purge_old_data(now + timedelta(days=740))
    assert (gone["company_applications"], gone["company_chats"]) == (1, 1)
