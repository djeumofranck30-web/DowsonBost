"""Several recruiters in one company: invitation, shared work, and what stays with the owner."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from database import adapt_sql, connect
from services import companies, company_team
from services.data_retention import purge_old_data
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

PAUL = "paul@acme.fr"


def invite(owner, email=PAUL) -> str:
    link = owner("POST", "/company/team/invitations", {"email": email})["link"]
    return link.split("/rejoindre#")[1]


def join(client, token, name="Paul Roy", code=200):  # noqa: F811
    answer = client.post("/auth/join-company", json={"token": token, "full_name": name, "password": "Secret123!"})
    assert answer.status_code == code, answer.text
    return answer.json()


@pytest.fixture()
def colleague(client, approved):  # noqa: F811
    assert join(client, invite(approved)) == {"email": PAUL}
    return Session(client, PAUL)


@pytest.fixture()
def application(approved, candidate):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)["id"]
    candidate("POST", f"/company-offers/{offer}/apply")
    [received] = approved("GET", f"/company/offers/{offer}/applications")["applications"]
    return {"offer": offer, "id": received["id"]}


def test_invitation_link(client, approved):  # noqa: F811
    first = invite(approved, "Paul@Acme.fr ")
    token = invite(approved)  # the second one replaces the first
    assert client.post("/auth/team-invitation", json={"token": first}).status_code == 404
    assert client.post("/auth/team-invitation", json={"token": token}).json() == {
        "company": "Acme", "email": PAUL, "kind": "company",
    }
    team = approved("GET", "/company/team")
    assert [(item["email"], item["expired"]) for item in team["invitations"]] == [(PAUL, False)]
    with connect() as conn:
        assert token not in str([dict(row) for row in conn.execute("SELECT * FROM company_team_invitations")])

    client.post("/auth/join-company", json={"token": token, "full_name": "P", "password": "Secret123!"})
    join(client, token)
    join(client, token, code=404)  # used once
    team = approved("GET", "/company/team")
    assert [(item["full_name"], item["owner"]) for item in team["members"]] == [("Rita Holm", True), ("Paul Roy", False)]
    assert team["invitations"] == []


def test_refused_invitations(client, company, admin, candidate, monkeypatch):  # noqa: F811
    company("POST", "/company/team/invitations", {"email": PAUL}, code=403)  # not approved yet
    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "approved"})
    company("POST", "/company/team/invitations", {"email": CANDIDATE["email"]}, code=400)
    candidate("GET", "/company/team", code=403)
    monkeypatch.setattr(company_team, "MAX_TEAM", 2)
    token = invite(company)
    company("POST", "/company/team/invitations", {"email": "lea@acme.fr"}, code=400)
    [waiting] = company("GET", "/company/team")["invitations"]
    company("DELETE", f"/company/team/invitations/{waiting['id']}")
    join(client, token, code=404)


def test_expired_invitation_is_refused_then_forgotten(client, approved):  # noqa: F811
    token = invite(approved)

    def expire(days: int) -> None:
        moment = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()
        with connect() as conn:
            conn.execute(adapt_sql("UPDATE company_team_invitations SET expires_at = ?"), (moment,))
        purge_old_data()

    expire(1)
    join(client, token, code=404)
    assert approved("GET", "/company/team")["invitations"][0]["expired"] is True
    expire(40)
    assert approved("GET", "/company/team")["invitations"] == []


def test_the_link_only_goes_by_email(approved, monkeypatch):  # noqa: F811
    mails = []
    monkeypatch.setattr(company_team, "email_configured", lambda: True)
    monkeypatch.setattr(companies, "send_mail", lambda *args, **_: mails.append(args) or True)
    assert approved("POST", "/company/team/invitations", {"email": PAUL}) == {"link": ""}
    [(email, _, _, kind, path, values)] = mails
    assert (email, kind, values["sender"], values["company"]) == (PAUL, "team", "Rita Holm", "Acme")
    assert path.startswith("/rejoindre#")

    monkeypatch.setattr(companies, "send_mail", lambda *args, **_: False)
    approved("POST", "/company/team/invitations", {"email": "lea@acme.fr"}, code=502)
    assert [item["email"] for item in approved("GET", "/company/team")["invitations"]] == [PAUL]


def test_recruiters_share_offers_applications_and_notes(approved, candidate, colleague, application):  # noqa: F811
    assert [offer["id"] for offer in colleague("GET", "/company")["offers"]] == [application["offer"]]
    path = f"/company/applications/{application['id']}"
    approved("POST", f"{path}/notes", {"body": "À rappeler"})
    colleague("POST", f"{path}/notes", {"body": "Rappelée"})
    colleague("PATCH", path, {"status": "shortlisted"})
    listed = f"/company/offers/{application['offer']}/applications"
    for reader, mine in ((approved, [True, False]), (colleague, [False, True])):
        [row] = reader("GET", listed)["applications"]
        assert row["status"] == "shortlisted"
        assert [(note["author"], note["body"]) for note in row["notes"]] == [
            ("Rita Holm", "À rappeler"), ("Paul Roy", "Rappelée"),
        ]
        assert [note["mine"] for note in row["notes"]] == mine
    approved("DELETE", f"/company/notes/{row['notes'][1]['id']}", code=404)

    offer = colleague("POST", "/company/offers", {**OFFER, "title": "Développeur Python confirmé"})
    assert approved("GET", f"/company/offers/{offer['id']}")["title"] == "Développeur Python confirmé"
    assert len(candidate("GET", "/company-offers")["offers"]) == 2

    # The statistics page adds up these offers: same figures for everybody.
    colleague("PATCH", path, {"status": "hired"})
    offers = colleague("GET", "/company")["offers"]
    assert offers == approved("GET", "/company")["offers"]
    assert (sum(o["applications"] for o in offers), sum(o["hired"] for o in offers)) == (1, 1)


def test_shared_chat_names_the_recruiter_to_the_company_only(approved, candidate, colleague, application):  # noqa: F811
    space = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]})["id"]
    approved("POST", f"/company/conversations/{space}", {"body": "Bonjour"})
    colleague("POST", f"/company/conversations/{space}", {"body": "Suite"})
    messages = colleague("GET", f"/company/conversations/{space}")["messages"]
    assert [(item["author"], item["mine"]) for item in messages] == [("Rita Holm", False), ("Paul Roy", True)]
    seen = candidate("GET", f"/me/company-conversations/{space}")["messages"]
    assert [item["body"] for item in seen] == ["Bonjour", "Suite"]
    assert not {"author", "author_id", "mine"} & set(seen[1])
    assert "Paul" not in str(candidate("GET", "/users/me/export")["company_conversations"])


def test_every_recruiter_is_told(approved, candidate, colleague, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(companies, "notify", lambda user_id, kind, *_args, **_values: told.append((user_id, kind)))
    offer = approved("POST", "/company/offers", OFFER)["id"]
    candidate("POST", f"/company-offers/{offer}/apply")
    assert told == [(approved.user["id"], "application"), (colleague.user["id"], "application"), (candidate.user["id"], "applied")]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PUT", "/company", {key: value for key, value in COMPANY.items() if key not in ("email", "password")}),
        ("PUT", "/company/page", {"culture": "Non"}),
        ("POST", "/company/posts", {"kind": "news", "title": "Non", "body": "Non"}),
        ("DELETE", "/company/logo", None),
        ("DELETE", "/company/banner", None),
        ("DELETE", "/company/photos/x", None),
        ("POST", "/company/team/invitations", {"email": "lea@acme.fr"}),
        ("DELETE", "/company/team/1", None),
        ("DELETE", "/company/team/invitations/1", None),
    ],
)
def test_what_only_the_owner_does(colleague, method, path, body):
    colleague(method, path, body, code=403)


def test_a_suspended_company_closes_for_everybody(admin, approved, colleague, application):  # noqa: F811
    admin("POST", f"/api/admin/companies/{approved.user['id']}/status", {"status": "refused"})
    colleague("GET", f"/company/applications/{application['id']}", code=403)


def test_a_colleague_leaves(client, approved, colleague, application):  # noqa: F811
    colleague("PUT", "/company/me", {"full_name": "Paul Leroy"})
    colleague("POST", f"/company/applications/{application['id']}/notes", {"body": "Bon profil"})
    copy = colleague("GET", "/users/me/export")
    assert copy["company_team"]["company"] == "Acme"
    assert [note["body"] for note in copy["company_application_notes"]] == ["Bon profil"]
    assert "company_offers" not in copy

    client.post("/auth/register-company", json={**COMPANY, "email": "rh@rival.fr", "name": "Rival"})
    rival = Session(client, "rh@rival.fr")
    rival("DELETE", f"/company/team/{colleague.user['id']}", code=404)
    rival("GET", f"/company/offers/{application['offer']}", code=404)
    approved("DELETE", f"/company/team/{approved.user['id']}", code=404)  # not the owner

    approved("DELETE", f"/company/team/{colleague.user['id']}")
    colleague("GET", "/company", code=401)  # at once, even with an open session
    [row] = approved("GET", f"/company/offers/{application['offer']}/applications")["applications"]
    assert [(note["author"], note["body"]) for note in row["notes"]] == [("", "Bon profil")]
    invite(approved)  # the address is free again


def test_the_team_goes_away_with_the_company(approved, colleague):  # noqa: F811
    invite(approved, "lea@acme.fr")
    approved("DELETE", "/users/me")
    with connect() as conn:
        for table in ("users", "companies", "company_members", "company_team_invitations"):
            assert conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"] == 0, table


def test_a_recruiter_reports_a_message_of_their_company(approved, candidate, colleague, application):  # noqa: F811
    space = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]})["id"]
    candidate("POST", f"/me/company-conversations/{space}", {"body": "Insulte"})
    message = colleague("GET", f"/company/conversations/{space}")["messages"][0]
    report = {"reason": "hate", "details": "Message insultant reçu.", "good_faith": True}
    colleague("POST", "/reports", {**report, "kind": "message", "target_id": str(message["id"])})
    colleague("POST", "/reports", {**report, "kind": "offer", "target_id": str(application["offer"])}, code=400)


def test_the_administrator_sees_the_team(admin, approved, colleague):  # noqa: F811
    [row] = admin("GET", "/api/admin/companies")["companies"]
    assert row["colleagues"] == 1
    colleague("POST", "/api/support/messages", {"body": "Bonjour"})
    assert "Acme (Paul Roy)" in str(admin("GET", "/api/admin/support/conversations"))


def test_the_email_does_not_pretend_that_they_have_an_account(monkeypatch):
    sent = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr("email_service.send_alert_email", lambda *args, **values: sent.append(values) or (True, ""))
    values = {"sender": "Rita Holm", "company": "Acme", "days": 7}
    assert companies.send_mail(PAUL, "", "fr", "team", "/rejoindre#abc", values, invited=True)
    text = sent[0]["text_body"]
    assert "Rita Holm vous a invité" in text and "/rejoindre#abc" in text
    assert "vous avez un compte" not in text
