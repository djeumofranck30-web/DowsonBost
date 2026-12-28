"""Company area: sign-up, approval, offers, candidate search, applications and chat."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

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


def test_offer_beyond_the_profile_takes_applications_only_when_invited(approved, candidate):
    offer = approved("POST", "/company/offers", {**OFFER, "required_skills": ["Rust"], "strict_filters": True})
    candidate("POST", f"/company-offers/{offer['id']}/apply", code=403)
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
    assert admin("GET", "/api/admin/users")["users"] == []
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


def test_several_applications_are_rejected_at_once(client, approved, candidate, request):
    from persistence import upsert_active_cv_document

    offers = [approved("POST", "/company/offers", OFFER)["id"] for _ in range(2)]
    people = []
    for name in ("paul", "lina", "omar"):
        assert client.post("/auth/register", json={**CANDIDATE, "email": f"{name}@example.com"}).status_code == 200
        people.append(Session(client, f"{name}@example.com"))
        upsert_active_cv_document(
            people[-1].user["id"], "cv", "Python, Docker.", {"competences_techniques": ["Python"]}
        )
    for person in (candidate, *people):
        person("POST", f"/company-offers/{offers[0]}/apply")
    candidate("POST", f"/company-offers/{offers[1]}/apply")
    listed = {a["candidate_id"]: a["id"] for a in approved("GET", f"/company/offers/{offers[0]}/applications")["applications"]}
    jeanne, paul, lina, omar = (listed[person.user["id"]] for person in (candidate, *people))
    elsewhere = approved("GET", f"/company/offers/{offers[1]}/applications")["applications"][0]["id"]
    approved("PATCH", f"/company/applications/{paul}", {"status": "hired"})
    approved("PATCH", f"/company/applications/{lina}", {"status": "rejected"})
    slot = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    approved("PUT", f"/company/applications/{jeanne}/interview", {"slots": [slot], "mode": "phone", "place": "0102030405"})
    mails = request.getfixturevalue("mails")  # now: with e-mails, a new account must confirm its address

    path = f"/company/offers/{offers[0]}/reject"
    chosen = {"application_ids": [jeanne, paul, lina, elsewhere]}
    assert approved("POST", path, chosen) == {"rejected": 1}
    assert mails == [("jeanne@example.com", "Réponse à votre candidature : Développeur Python")]
    after = {a["id"]: a for a in approved("GET", f"/company/offers/{offers[0]}/applications")["applications"]}
    assert {number: a["status"] for number, a in after.items()} == {
        jeanne: "rejected", paul: "hired", lina: "rejected", omar: "received",
    }
    assert (after[jeanne]["interview"] or {}).get("status") in (None, "cancelled")
    assert approved("GET", f"/company/offers/{offers[1]}/applications")["applications"][0]["status"] == "received"
    # A second click sends nothing more.
    assert approved("POST", path, chosen) == {"rejected": 0}
    assert len(mails) == 1
    approved("POST", path, {"application_ids": []}, 422)
    approved("POST", path, {"application_ids": list(range(101))}, 422)
    candidate("POST", path, chosen, 403)


def test_a_filled_job_is_finished_at_once(approved, candidate, request):
    offer = approved("POST", "/company/offers", OFFER)["id"]
    candidate("POST", f"/company-offers/{offer}/apply")
    [row] = approved("GET", f"/company/offers/{offer}/applications")["applications"]
    mails = request.getfixturevalue("mails")
    candidate("POST", f"/company/offers/{offer}/finish", {"application_ids": []}, 403)
    approved("POST", f"/company/offers/{offer + 1}/finish", {"application_ids": [row["id"]]}, 404)
    assert mails == []
    assert approved("POST", f"/company/offers/{offer}/finish", {"application_ids": [row["id"]]}) == {"rejected": 1}
    assert approved("GET", f"/company/offers/{offer}")["status"] == "closed"
    assert [to for to, _ in mails] == ["jeanne@example.com"]
    # Again: nobody is told twice.
    assert approved("POST", f"/company/offers/{offer}/finish", {"application_ids": [row["id"]]}) == {"rejected": 0}
    assert len(mails) == 1


def test_another_company_cannot_reject(client, admin, approved, candidate, request):
    offer = approved("POST", "/company/offers", OFFER)["id"]
    candidate("POST", f"/company-offers/{offer}/apply")
    row = approved("GET", f"/company/offers/{offer}/applications")["applications"][0]["id"]
    other = {**COMPANY, "email": "rh@autre.fr", "name": "Autre"}
    assert client.post("/auth/register-company", json=other).status_code == 200
    stranger = Session(client, "rh@autre.fr")
    admin("POST", f"/api/admin/companies/{stranger.user['id']}/status", {"status": "approved"})
    own = stranger("POST", "/company/offers", OFFER)["id"]
    mails = request.getfixturevalue("mails")  # now: with e-mails, a new account must confirm its address
    stranger("POST", f"/company/offers/{offer}/reject", {"application_ids": [row]}, 404)
    assert stranger("POST", f"/company/offers/{own}/reject", {"application_ids": [row]}) == {"rejected": 0}
    assert mails == []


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
    copy = approved("GET", "/users/me/export")
    assert copy["company"]["name"] == "Acme" and copy["company_offers"]
    assert (copy["company_conversations"], copy["company_application_notes"]) == ([], [])
    approved("PATCH", f"/company/applications/{row}", {"status": "hired"}, code=403)
    candidate("POST", f"/me/company-conversations/{space}", {"body": "Bonjour"}, code=403)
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


PDF = b"%PDF-1.4 the real CV of Jeanne"


def _download(session, path, code=200):
    response = session.client.get(path, headers=session.headers)
    assert response.status_code == code, response.text
    return response


def _upload(session, data, code=200):
    response = session.client.put("/me/cv-file", files={"file": ("cv.pdf", data)}, headers=session.headers)
    assert response.status_code == code, response.text
    return response.json()


def _stored_files() -> int:
    from database import connect

    with connect() as conn:
        return int(conn.execute("SELECT COUNT(*) AS n FROM cv_files").fetchone()["n"])


def test_the_real_cv_and_a_message_reach_the_company(client, admin, approved, candidate):
    offer = approved("POST", "/company/offers", OFFER)
    _upload(candidate, b"\xff\xfe not a CV", code=400)
    assert _upload(candidate, PDF)["file"]["kind"] == "pdf"
    candidate("POST", f"/company-offers/{offer['id']}/apply", {"message": "  Disponible en janvier.  "})
    application = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"][0]
    file = approved("GET", f"/company/applications/{application['id']}")
    assert (file["message"], file["cv_file"]) == ("Disponible en janvier.", "pdf")

    # The company keeps the CV it was sent, even once the candidate has a newer one.
    _upload(candidate, b"%PDF-1.4 newer")
    path = f"/company/applications/{application['id']}/cv"
    response = _download(approved, path)
    assert response.content == PDF
    assert response.headers["content-disposition"] == 'attachment; filename="CV-Jeanne-Martin.pdf"'
    assert _download(candidate, "/me/cv-file/content").content == b"%PDF-1.4 newer"

    other = {**COMPANY, "email": "rh@rival.fr", "name": "Rival"}
    assert client.post("/auth/register-company", json=other).status_code == 200
    rival = Session(client, "rh@rival.fr")
    _download(rival, path, code=403)
    admin("POST", f"/api/admin/companies/{rival.user['id']}/status", {"status": "approved"})
    _download(rival, path, code=404)
    _download(candidate, path, code=403)

    assert _stored_files() == 2
    mine = candidate("GET", "/company-applications")["applications"][0]
    candidate("DELETE", f"/company-applications/{mine['id']}")
    assert _stored_files() == 1
    _download(approved, path, code=404)
    candidate("DELETE", "/me/cv-file")
    assert _stored_files() == 0
    _download(candidate, "/me/cv-file/content", code=404)


def test_application_without_a_stored_file_keeps_the_text(approved, candidate):
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply")
    application = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"][0]
    file = approved("GET", f"/company/applications/{application['id']}")
    assert (file["cv_file"], file["message"]) == ("", "")
    assert "Python, Docker" in file["cv_text"]
    _download(approved, f"/company/applications/{application['id']}/cv", code=404)


def test_analysis_keeps_the_file_of_the_cv(candidate, monkeypatch):
    from services import analysis_worker
    from services.cv_files import current_cv_file, read_cv_file

    monkeypatch.setattr("persistence.save_analysis", lambda *args, **kwargs: 1)
    user_id = int(candidate.user["id"])
    job = {"id": 1, "user_id": user_id, "cv_fingerprint": "new", "pdf_blob": PDF}
    analysis_worker._persist_success(job, {"cv_text": "Python", "criteria": {}, "results": []}, [])
    assert read_cv_file(user_id) == (PDF, "pdf")
    # An automatic search starts from the text: the file stays.
    analysis_worker._persist_success(
        {**job, "pdf_blob": None}, {"cv_text": "Python", "criteria": {}, "results": []}, []
    )
    assert current_cv_file(user_id)


def test_count_follows_the_filters_and_only_counts_visible_candidates(company, admin, candidate):
    company("POST", "/company/candidates/count", OFFER, code=403)
    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "approved"})

    def count(**change):
        return company("POST", "/company/candidates/count", {**OFFER, **change})["count"]

    assert count() == 0
    candidate("PUT", "/me/visibility", {"visible": True})
    assert count(description="") == 1
    assert count(contract_type="CDD") == 0
    assert count(region="Bretagne", department_code="29", city="Brest") == 0
    assert count(required_skills=["Cobol"], strict_filters=True) == 0


@pytest.fixture()
def offer_mails(monkeypatch):
    from services import company_offer_alerts

    sent: list[tuple[str, str, str]] = []

    def send(email, subject, body, **kwargs):
        sent.append((email, subject, body))
        return True, ""

    monkeypatch.setattr(company_offer_alerts, "email_configured", lambda: True)
    monkeypatch.setattr(company_offer_alerts, "send_alert_email", send)
    return sent


def test_new_offer_is_announced_once_to_those_who_asked(approved, candidate, offer_mails):
    from database import connect
    from services.company_offer_alerts import run_due_company_offer_alerts

    def a_day_later():
        with connect() as conn:
            conn.execute(
                "UPDATE company_offers SET announced_at = '2020-01-01T00:00:00+00:00' WHERE announced_at IS NOT NULL"
            )
        return run_due_company_offer_alerts()

    approved("POST", "/company/offers", OFFER)
    assert run_due_company_offer_alerts() == {"offers": 1, "sent": 0, "failed": 0}

    candidate("PUT", "/me/company-alerts", {"enabled": True})
    assert candidate("GET", "/me/notifications")["company_offers_enabled"] is True
    assert candidate("GET", "/company-offers")["alerts"] is True
    assert a_day_later()["offers"] == 0

    first = approved("POST", "/company/offers", {**OFFER, "title": "Développeur Python <junior>"})
    approved("POST", "/company/offers", {**OFFER, "contract_type": "CDD"})
    approved("POST", "/company/offers", {**OFFER, "status": "draft"})
    assert a_day_later() == {"offers": 2, "sent": 1, "failed": 0}
    [(email, subject, body)] = offer_mails
    assert email == "jeanne@example.com" and "1 nouvelle" in subject
    assert f"/offres/{first['id']}\"" in body and "&lt;junior&gt;" in body and "<junior>" not in body

    # At most one e-mail a day.
    approved("POST", "/company/offers", OFFER)
    assert run_due_company_offer_alerts()["offers"] == 0
    assert a_day_later()["sent"] == 1


def test_offers_are_announced_again_when_no_email_could_leave(approved, candidate, offer_mails, monkeypatch):
    from services import company_offer_alerts

    approved("POST", "/company/offers", OFFER)
    candidate("PUT", "/me/company-alerts", {"enabled": True})
    with monkeypatch.context() as patch:
        patch.setattr(company_offer_alerts, "send_alert_email", lambda *a, **k: (False, "down"))
        assert company_offer_alerts.run_due_company_offer_alerts()["failed"] == 1
    assert company_offer_alerts.run_due_company_offer_alerts()["sent"] == 1


BELGIAN = {**COMPANY, "email": "hr@acme.be", "country": "Belgique", "registration_number": "", "vat_number": "be 0403.170.701"}


def test_every_country_of_the_european_union_has_its_vat_format():
    from services.eu_vat import VAT_PREFIXES, clean_vat_number
    from world_geo import COUNTRY_OPTIONS

    assert len(VAT_PREFIXES) == 27 and set(VAT_PREFIXES) <= set(COUNTRY_OPTIONS)
    assert clean_vat_number("EL 094259216", "Grece") == "EL094259216"
    assert clean_vat_number("NL 004495445 B01", "Pays-Bas") == "NL004495445B01"
    assert clean_vat_number("DE123456789", "Belgique") == ""
    assert clean_vat_number("123", "Suisse") == ""


def test_a_company_of_the_union_signs_up_with_its_vat_number(client):
    assert client.post("/auth/register-company", json=BELGIAN).status_code == 200
    company = Session(client, "hr@acme.be")
    assert company("GET", "/company")["company"]["vat_number"] == "BE0403170701"


@pytest.mark.parametrize(
    "change,code",
    [
        ({"vat_number": "DE123456789"}, 400),
        ({"vat_number": ""}, 400),
        ({"vat_number": "", "registration_number": "0403.170.701"}, 200),
        ({"country": "Suisse", "vat_number": "BE0403170701"}, 400),
    ],
)
def test_vat_or_registration_number_is_needed_outside_france(client, change, code):
    assert client.post("/auth/register-company", json={**BELGIAN, **change}).status_code == code


def test_changing_the_vat_number_needs_a_new_approval(client, admin):
    client.post("/auth/register-company", json=BELGIAN)
    company = Session(client, "hr@acme.be")
    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "approved"})
    details = {key: value for key, value in BELGIAN.items() if key not in ("email", "password")}
    assert company("PUT", "/company", details)["status"] == "approved"
    assert company("PUT", "/company", {**details, "vat_number": "BE0202239951"})["status"] == "pending"


def test_administrator_sees_companies_with_the_same_vat_number(client, admin):
    client.post("/auth/register-company", json=BELGIAN)
    client.post("/auth/register-company", json={**BELGIAN, "email": "x@rival.be", "name": "Faux Acme"})
    # Two companies without a VAT number have nothing in common.
    for name in ("Sans TVA 1", "Sans TVA 2"):
        client.post(
            "/auth/register-company",
            json={**BELGIAN, "email": f"{name[-1]}@petit.be", "name": name, "vat_number": "", "registration_number": f"RC{name}"},
        )
    listed = {item["name"]: item for item in admin("GET", "/api/admin/companies")["companies"]}
    assert listed["Acme"]["same_number"] == ["Faux Acme"] and listed["Acme"]["can_check"]
    assert listed["Sans TVA 1"]["same_number"] == [] and not listed["Sans TVA 1"]["can_check"]


@pytest.mark.parametrize(
    "answer,expected",
    [
        ({"isValid": True, "userError": "VALID", "name": "NV ACME", "address": "RUE 1\n1000 BRUXELLES"}, ("found", True)),
        ({"isValid": True, "userError": "VALID", "name": "---", "address": "---"}, ("found", False)),
        ({"isValid": False, "userError": "INVALID"}, ("missing", False)),
        ({"isValid": False, "userError": "MS_UNAVAILABLE"}, ("unavailable", False)),
    ],
)
def test_vat_number_is_compared_with_the_european_register(client, admin, monkeypatch, answer, expected):
    client.post("/auth/register-company", json=BELGIAN)
    company = Session(client, "hr@acme.be")
    asked = []

    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return answer

    monkeypatch.setattr("services.eu_vat.requests.get", lambda url, **_k: asked.append(url) or Answer())
    found = admin("GET", f"/api/admin/companies/{company.user['id']}/registry")
    assert (found["state"], found["same_name"]) == expected
    assert asked[0].endswith("/ms/BE/vat/0403170701")


def picture(size=(2400, 1800), mode="RGB", kind="JPEG", **options) -> bytes:
    from io import BytesIO

    from PIL import Image

    output = BytesIO()
    Image.new(mode, size, "orange").save(output, format=kind, **options)
    return output.getvalue()


def send_picture(session, method: str, path: str, data: bytes, code: int = 200):
    answer = session.client.request(method, path, files={"file": ("a.jpg", data)}, headers=session.headers)
    assert answer.status_code == code, answer.text
    return answer.json()


def stored_pictures() -> int:
    from database import connect

    with connect() as conn:
        return conn.execute("SELECT COUNT(*) AS n FROM company_images").fetchone()["n"]


def test_logo_and_offer_image_reach_the_candidate(client, approved, candidate):
    from io import BytesIO

    from PIL import Image

    logo = send_picture(approved, "PUT", "/company/logo", picture((900, 300), "RGBA", "PNG"))["logo"]
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, "Phone"  # taken sideways
    image = send_picture(approved, "POST", "/company/offer-images", picture(exif=exif))["image"]
    offer = approved("POST", "/company/offers", {**OFFER, "image": image})
    assert (offer["image"], approved("GET", "/company")["company"]["logo"]) == (image, logo)

    seen = candidate("GET", "/company-offers")["offers"][0]
    assert (seen["image"], seen["company"]["logo"]) == (image, logo)
    answer = client.get(f"/company-images/{image}")
    assert answer.headers["content-type"] == "image/webp"
    shown = Image.open(BytesIO(answer.content))
    assert (shown.format, shown.size, dict(shown.getexif())) == ("WEBP", (1200, 1600), {})
    assert Image.open(BytesIO(client.get(f"/company-images/{logo}").content)).size == (320, 107)


def test_a_copy_keeps_the_picture_when_the_first_offer_goes(client, approved):
    token = send_picture(approved, "POST", "/company/offer-images", picture())["image"]
    first = approved("POST", "/company/offers", {**OFFER, "image": token, "status": "draft"})
    copy = approved("POST", "/company/offers", {**first, "status": "draft"})
    assert copy["id"] != first["id"] and copy["image"] == token
    approved("DELETE", f"/company/offers/{first['id']}")
    assert client.get(f"/company-images/{token}").status_code == 200


def test_replaced_and_removed_images_are_deleted(client, approved):
    first, second = (send_picture(approved, "POST", "/company/offer-images", picture())["image"] for _ in "ab")
    offer = approved("POST", "/company/offers", {**OFFER, "image": first})
    path = f"/company/offers/{offer['id']}"
    assert approved("PUT", path, {**OFFER, "status": "closed"})["image"] == first  # not mentioned: kept
    assert approved("PUT", path, {**OFFER, "image": second})["image"] == second
    assert client.get(f"/company-images/{first}").status_code == 404
    approved("PUT", path, {**OFFER, "image": first}, code=400)
    assert approved("PUT", path, {**OFFER, "image": ""})["image"] == ""
    assert stored_pictures() == 0

    last = send_picture(approved, "POST", "/company/offer-images", picture())["image"]
    approved("PUT", path, {**OFFER, "image": last})
    for _ in range(8):  # never saved with an offer
        send_picture(approved, "POST", "/company/offer-images", picture((20, 20)))
    assert stored_pictures() == 6
    approved("DELETE", path)
    assert client.get(f"/company-images/{last}").status_code == 404

    send_picture(approved, "PUT", "/company/logo", picture())
    before = stored_pictures()
    send_picture(approved, "PUT", "/company/logo", picture())
    assert stored_pictures() == before
    assert approved("DELETE", "/company/logo")["logo"] == ""
    assert stored_pictures() == before - 1


@pytest.mark.parametrize("data", [b"", b"<svg onload='alert(1)'/>", picture()[:400], picture((40, 40), "P", "GIF"),
                                  picture((6000, 5000), "1", "PNG"), b"0" * (10 * 1024 * 1024 + 1)])
def test_unsuitable_image_files_are_refused(approved, data):
    send_picture(approved, "POST", "/company/offer-images", data, code=400)
    send_picture(approved, "PUT", "/company/logo", data, code=400)
    assert stored_pictures() == 0


def test_image_of_another_company_or_from_a_candidate(client, approved, candidate):
    image = send_picture(approved, "POST", "/company/offer-images", picture())["image"]
    send_picture(candidate, "POST", "/company/offer-images", picture(), code=403)
    assert client.post("/auth/register-company", json={**COMPANY, "email": "autre@acme.fr"}).status_code == 200
    Session(client, "autre@acme.fr")("POST", "/company/offers", {**OFFER, "image": image}, code=400)


def taken_down(token):
    return {
        "kind": "image", "target_id": token, "measure": "image",
        "ground": "rules", "basis": "Images", "explanation": "Cette image ne montre pas l'entreprise.",
    }


def test_administrator_takes_an_image_down(client, admin, approved, monkeypatch):
    from services import reports

    sent = []
    monkeypatch.setattr(reports, "_mail", lambda *values: sent.append(values))
    logo = send_picture(approved, "PUT", "/company/logo", picture())["logo"]
    image = send_picture(approved, "POST", "/company/offer-images", picture())["image"]
    offer = approved("POST", "/company/offers", {**OFFER, "image": image})
    shown = admin("GET", "/api/admin/companies")["companies"][0]["images"]
    assert shown == [
        {"token": logo, "kind": "logo", "title": ""}, {"token": image, "kind": "offer", "title": OFFER["title"]}
    ]

    approved("POST", "/api/admin/restrictions", taken_down(image), code=403)
    left = admin("POST", "/api/admin/restrictions", taken_down(image))["companies"][0]["images"]
    assert [item["token"] for item in left] == [logo]
    assert [(mail[0], mail[-1]) for mail in sent] == [("rh@acme.fr", "/support")]
    assert approved("GET", f"/company/offers/{offer['id']}")["image"] == ""
    assert client.get(f"/company-images/{image}").status_code == 404
    admin("POST", "/api/admin/restrictions", taken_down(logo))
    assert approved("GET", "/company")["company"]["logo"] == ""


def test_images_go_away_with_the_account(approved):
    from auth import delete_user_account

    send_picture(approved, "PUT", "/company/logo", picture())
    assert delete_user_account(approved.user["id"])[0]
    assert stored_pictures() == 0


def test_public_page_shows_the_company_and_its_open_offers(client, admin, company):
    path = f"/companies/{company.user['id']}"
    banner = send_picture(company, "PUT", "/company/banner", picture((3000, 1000)))["banner"]
    photos = [send_picture(company, "POST", "/company/photos", picture())["photos"][-1] for _ in "ab"]
    company("POST", "/company/offers", OFFER)
    company("POST", "/company/offers", {**OFFER, "title": "Brouillon", "status": "draft"})

    # Waiting for approval: only the company sees its page, without the offers.
    assert client.get(path).status_code == 404
    preview = company("GET", "/company/page")
    assert (preview["online"], preview["company"]["banner"], preview["offers"]) == (False, banner, [])

    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "approved"})
    page = client.get(path).json()  # no sign-in
    assert page["online"] and page["company"]["photos"] == photos
    assert [offer["title"] for offer in page["offers"]] == [OFFER["title"]]
    assert not {"min_score", "strict_filters", "status"} & set(page["offers"][0])
    text = client.get(path).text
    assert not any(secret in text for secret in ("rh@acme.fr", "Rita", "01 02 03 04 05", "rue de la Paix", SIRET))

    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "refused"})
    assert client.get(path).status_code == 404
    assert client.get("/companies/999").status_code == 404


def test_page_photos_have_a_limit_and_can_be_removed(client, admin, approved):
    from constants import COMPANY_MAX_PHOTOS

    for _ in range(COMPANY_MAX_PHOTOS):
        photos = send_picture(approved, "POST", "/company/photos", picture((40, 40)))["photos"]
    send_picture(approved, "POST", "/company/photos", picture((40, 40)), code=400)
    send_picture(approved, "POST", "/company/offer-images", picture((20, 20)))
    assert approved("GET", "/company")["company"]["photos"] == photos

    assert client.post("/auth/register-company", json={**COMPANY, "email": "autre@acme.fr"}).status_code == 200
    Session(client, "autre@acme.fr")("DELETE", f"/company/photos/{photos[0]}")
    assert client.get(f"/company-images/{photos[0]}").status_code == 200  # not theirs

    assert approved("DELETE", f"/company/photos/{photos[0]}")["photos"] == photos[1:]
    assert client.get(f"/company-images/{photos[0]}").status_code == 404
    banner = send_picture(approved, "PUT", "/company/banner", picture())["banner"]
    for token in (banner, photos[1]):  # by the administrator
        admin("POST", "/api/admin/restrictions", taken_down(token))
    page = client.get(f"/companies/{approved.user['id']}").json()["company"]
    assert (page["banner"], page["photos"]) == ("", photos[2:])


def test_photos_column_is_added_to_an_older_database(approved):
    from database import connect
    from services.company_images import ensure_company_image_table, list_photos

    with connect() as conn:
        conn.execute("ALTER TABLE company_images DROP COLUMN album")
        ensure_company_image_table(conn)
    assert list_photos(approved.user["id"]) == []


def test_offer_statistics(client, approved, candidate):
    from database import connect

    offer = approved("POST", "/company/offers", OFFER)["id"]
    draft = approved("POST", "/company/offers", {**OFFER, "status": "draft"})["id"]

    def view(offer_id: int, visitor: str, agent: str = "Mozilla/5.0 Firefox/140.0") -> None:
        headers = {"X-Forwarded-For": visitor, "User-Agent": agent}
        assert client.post(f"/company-offers/{offer_id}/view", headers=headers).status_code == 200

    def figures(offer_id: int) -> tuple:
        shown = approved("GET", f"/company/offers/{offer_id}")
        assert [(o["views"], o["days_to_hire"]) for o in approved("GET", "/company")["offers"] if o["id"] == offer_id] == [
            (shown["views"], shown["days_to_hire"])
        ]
        return shown["views"], shown["days_to_hire"]

    from api import throttle

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(throttle, "client_ip", lambda request: request.headers["x-forwarded-for"])
        view(offer, "1.1.1.1")
        view(offer, "1.1.1.1")  # the same visitor again
        view(offer, "2.2.2.2")
        view(offer, "3.3.3.3", "Mozilla/5.0 (compatible; Googlebot/2.1)")
        view(draft, "1.1.1.1")
        patch.setattr(throttle, "OFFER_VIEW_WINDOW_SECONDS", 0)
        view(offer, "1.1.1.1")
    assert figures(offer) == (3, None)
    assert figures(draft) == (0, None)
    seen = candidate("GET", f"/company-offers/{offer}")
    assert "views" not in seen and "days_to_hire" not in seen

    with connect() as conn:
        conn.execute("UPDATE company_offers SET published_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (offer,))
    candidate("POST", f"/company-offers/{offer}/apply")
    row = approved("GET", f"/company/offers/{offer}/applications")["applications"][0]["id"]
    approved("PATCH", f"/company/applications/{row}", {"status": "interview"})
    assert figures(offer) == (3, None)
    approved("PATCH", f"/company/applications/{row}", {"status": "hired"})
    days = figures(offer)[1]
    assert days > 2000
    assert {o["id"]: o["hired"] for o in approved("GET", "/company")["offers"]} == {offer: 1, draft: 0}
    # Publishing again to look for someone else does not change the first delay.
    approved("PUT", f"/company/offers/{offer}", {**OFFER, "status": "closed"})
    approved("PUT", f"/company/offers/{offer}", OFFER)
    assert figures(offer) == (3, days)
    approved("PATCH", f"/company/applications/{row}", {"status": "rejected"})
    assert figures(offer) == (3, None)


def test_candidate_gets_a_confirmation_of_the_application(approved, candidate, monkeypatch):
    sent = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr(
        "email_service.send_alert_email", lambda to, subject, *_a, **values: sent.append((to, subject, values["text_body"])) or (True, "")
    )
    offer = approved("POST", "/company/offers", OFFER)["id"]
    candidate("POST", f"/company-offers/{offer}/apply")
    assert [to for to, *_ in sent] == ["rh@acme.fr", "jeanne@example.com"]
    _, subject, text = sent[1]
    assert subject == "Candidature envoyée : Développeur Python"
    assert "Acme a bien reçu votre candidature" in text and "/candidatures" in text
    # Refused the second time: no second confirmation.
    candidate("POST", f"/company-offers/{offer}/apply", code=400)
    assert len(sent) == 2


def test_search_reads_again_what_changed_only(approved, candidate, monkeypatch):
    from persistence import upsert_active_cv_document
    from services import candidate_index

    read = []
    build = candidate_index.build_candidate
    monkeypatch.setattr(candidate_index, "build_candidate", lambda *args: read.append(1) or build(*args))

    def skills():
        [found] = approved("POST", "/company/candidates/search", {"title": "Développeur Python"})["candidates"]
        return found["skills"]

    candidate("PUT", "/me/visibility", {"visible": True})
    assert "Docker" in skills() and "Docker" in skills()
    assert len(read) == 1
    upsert_active_cv_document(candidate.user["id"], "cv2", "Python, Kubernetes", {"competences_techniques": ["Kubernetes"]})
    assert "Kubernetes" in skills() and "Docker" not in skills()
    assert len(read) == 2


def test_administrator_is_told_once_of_a_support_message(admin, company, candidate, mails):
    for body in ("Bonjour", "Vous êtes là ?"):
        candidate("POST", "/api/support/messages", {"body": body})
    company("POST", "/api/support/messages", {"body": "Question"})
    assert mails == [
        ("boss@example.com", "Message au support : Jeanne Martin"),
        ("boss@example.com", "Message au support : Acme (Rita Holm)"),
    ]
