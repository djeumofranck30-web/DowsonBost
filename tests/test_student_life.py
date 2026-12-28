"""Advisers, groups, invitations by name, follow-up, events, contracts, and schools of other countries."""

from __future__ import annotations

import shutil
from datetime import date, datetime, timedelta, timezone

import pytest

from database import connect
from services import companies, company_team, school_students, student_contracts
from services.data_retention import purge_old_data
from services.school_events import run_due_event_reminders
from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE,
    OFFER,
    Session,
    admin,
    approved,
    candidate,
    client,
    company,
)
from tests.test_offer_store import board_offer
from tests.test_schools import SCHOOL, join, school  # noqa: F401 - fixture

ADVISER = {"full_name": "Hugo Blanc", "password": "Secret123!"}


def soon(**wait):
    return (datetime.now(timezone.utc) + timedelta(**wait)).isoformat()


@pytest.fixture()
def adviser(client, school):  # noqa: F811
    link = school("POST", "/school/team/invitations", {"email": "hugo@cfa.fr"})["link"]
    token = link.split("#")[1]
    shown = client.post("/auth/team-invitation", json={"token": token}).json()
    assert (shown["kind"], shown["company"]) == ("school", "CFA des Ateliers")
    assert client.post("/auth/join-company", json={"token": token, **ADVISER}).status_code == 200
    return Session(client, "hugo@cfa.fr")


def test_advisers_share_the_school(school, adviser, candidate):  # noqa: F811
    assert adviser.user["account_type"] == "school"
    group = school("POST", "/school/groups", {"name": "BTS MCO 1"})["id"]
    assert [item["id"] for item in adviser("GET", "/school/students")["groups"]] == [group]
    adviser("POST", "/school/team/invitations", {"email": "x@cfa.fr"}, code=403)
    adviser("POST", "/school/link", code=403)
    [_, member] = school("GET", "/school/team")["members"]
    assert member["full_name"] == "Hugo Blanc"
    candidate("GET", "/school/team", code=403)
    school("DELETE", f"/school/team/{member['id']}")
    adviser("GET", "/school", code=401)


def test_groups(client, school, candidate, approved):  # noqa: F811
    first = school("POST", "/school/groups", {"name": " BTS  MCO "})["id"]
    assert school("POST", "/school/groups", {"name": "bts mco"})["id"] == first
    other = school("POST", "/school/groups", {"name": "CAP Cuisine"})["id"]
    school("POST", "/school/groups", {"name": "x"}, code=400)
    code = school("GET", "/school/students")["groups"][0]["code"]
    assert client.post("/auth/school-invitation", json={"code": code}).json()["group"] == "BTS MCO"
    joined = candidate("POST", "/me/school", {"code": code, "agreed": True, "show_name": True})["school"]
    assert joined["group"] == "BTS MCO"
    [mco, _] = school("GET", "/school/students")["groups"]
    assert (mco["students"], mco["found"]) == (1, None)  # too few for a figure

    offer = approved("POST", "/company/offers", {**OFFER, "contract_type": "Alternance"})["id"]
    assert school("POST", "/school/sent-offers", {"offer_id": offer, "groups": [other]})["students"] == 0
    assert candidate("GET", "/me/today")["school"] is None
    school("POST", "/school/sent-offers", {"offer_id": offer, "groups": [999]}, code=404)
    assert school("POST", "/school/sent-offers", {"offer_id": offer, "groups": [first]})["students"] == 1
    assert len(candidate("GET", "/me/today")["school"]["offers"]) == 1

    student = candidate.user["id"]
    school("PUT", f"/school/students/{student}/group", {"group_id": other})
    assert candidate("GET", "/me/school")["school"]["group"] == "CAP Cuisine"
    school("DELETE", f"/school/groups/{other}")
    assert candidate("GET", "/me/school")["school"]["group"] == ""


LIST = "Nom;Prénom;E-mail;Classe\nMartin;Jeanne;Candidate@example.org;BTS MCO\nPetit;Léa;lea@;BTS\nRoy;Paul;candidate@example.org;\n"


def test_the_list_of_students(client, school, candidate, monkeypatch):  # noqa: F811
    mails = []
    monkeypatch.setattr(companies, "send_mail", lambda *args, **_: mails.append(args) or True)

    def send(save):
        answer = client.post(
            "/school/student-list", files={"file": ("eleves.csv", LIST.encode("cp1252"))}, data={"save": str(save).lower()},
            headers=school.headers,
        )
        assert answer.status_code == 200, answer.text
        return answer.json()

    found = send(False)
    assert [line["problem"] for line in found["lines"]] == ["", "email", "twice"] and not found["invited"]
    assert not school("GET", "/school/students")["invitations"]
    assert send(True)["invited"] == 1 and len(mails) == 1
    assert send(True)["invited"] == 0 and len(mails) == 1  # nobody is written to twice
    [waiting] = school("GET", "/school/students")["invitations"]
    assert (waiting["name"], waiting["group"]) == ("Jeanne Martin", "BTS MCO")

    code = mails[0][4].split("#")[1]
    assert client.post("/auth/school-invitation", json={"code": code}).json()["personal"]
    joined = candidate("POST", "/me/school", {"code": code, "agreed": True})  # no code by e-mail: the link proves it
    assert (joined["school"]["group"], joined["school"]["show_name"]) == ("BTS MCO", False)
    assert not school("GET", "/school/students")["invitations"]
    assert client.post("/auth/school-invitation", json={"code": code}).status_code == 404  # serves once


def test_a_list_without_addresses_or_too_old(client, school):  # noqa: F811
    wrong = client.post("/school/student-list", files={"file": ("a.csv", b"Nom\nRoy")}, headers=school.headers)
    assert wrong.status_code == 400
    client.post(
        "/school/student-list", files={"file": ("a.csv", b"email\na@example.com")}, data={"save": "true"}, headers=school.headers
    )
    with connect() as conn:
        conn.execute("UPDATE school_invitations SET created_at = '2020-01-01T00:00:00+00:00'")
    purge_old_data()
    assert not school("GET", "/school/students")["invitations"]


def test_follow_up_only_with_the_agreement(client, school, adviser, candidate, approved):  # noqa: F811
    join(candidate, school, show_name=True)
    student = f"/school/students/{candidate.user['id']}"
    assert school("GET", "/school/students")["followed"] == []
    adviser("POST", f"{student}/notes", {"body": "Bonjour"}, code=404)

    candidate("PATCH", "/me/school", {"follow": True})
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply", {"message": "", "agreed": True})
    [seen] = adviser("GET", "/school/students")["followed"]
    assert (seen["applications"], seen["interviews"], seen["cv"]) == (1, 0, True)
    assert "Acme" not in str(seen) and CANDIDATE["email"] not in str(seen)

    adviser("POST", f"{student}/notes", {"body": "Revoir la lettre"})
    adviser("PUT", f"{student}/meeting", {"meets_at": soon(days=2), "place": "Bureau 12"})
    adviser("PUT", f"{student}/meeting", {"meets_at": soon(days=-2)}, code=400)
    mine = candidate("GET", "/me/school")["school"]
    assert (mine["notes"][0]["body"], mine["notes"][0]["author"]) == ("Revoir la lettre", "Hugo Blanc")
    assert mine["progress"]["meets_place"] == "Bureau 12"
    [note] = school("GET", "/school/students")["followed"][0]["notes"]
    assert not note["mine"]

    for side, words in ((candidate, "CFA des Ateliers"), (adviser, "Jeanne Martin")):
        url = side("PUT", "/me/calendar", {"enabled": True})["url"]
        text = client.get(url.split("/api")[1]).text
        assert "Bureau 12" in text and words in text

    candidate("PATCH", "/me/school", {"follow": False})
    assert school("GET", "/school/students")["followed"] == []
    with connect() as conn:
        assert not conn.execute("SELECT * FROM school_notes").fetchall()
        assert conn.execute("SELECT meets_at FROM school_students").fetchone()["meets_at"] == ""


EVENT = {
    "title": "Forum de l'alternance", "description": "Venez avec vos offres.", "place": "Gymnase, Lyon",
    "audience": "mine", "companies": True, "seats": 1, "duration": 180,
}


def test_events(client, school, candidate, approved, company, monkeypatch):  # noqa: F811
    school("POST", "/school/events", {**EVENT, "starts_at": soon(days=-1)}, code=400)
    event = school("POST", "/school/events", {**EVENT, "starts_at": soon(hours=20)})["id"]
    path = f"/events/{event}"
    assert candidate("GET", "/events")["events"] == []  # of another school
    candidate("PUT", path, {}, code=404)
    join(candidate, school)
    [shown] = candidate("GET", "/events")["events"]
    assert (shown["title"], shown["coming"], shown["full"]) == (EVENT["title"], False, False)
    candidate("PUT", path, {})
    approved("PUT", path, {"message": "Nous cherchons deux apprentis"})
    [organised] = school("GET", "/school/events")["events"]
    assert (organised["students"], organised["firms"], organised["full"]) == (1, 1, True)
    student, firm = sorted(organised["coming"], key=lambda one: one["company"])
    assert (student["name"], student["email"]) == ("Jeanne Martin", "")
    assert (firm["company"], firm["message"]) == ("Acme", "Nous cherchons deux apprentis") and firm["email"]

    client.post("/auth/register", json={**CANDIDATE, "email": "lea@example.com"})
    late = Session(client, "lea@example.com")
    join(late, school)
    late("PUT", path, {}, code=400)

    told = []
    monkeypatch.setattr(companies, "notify", lambda user_id, kind, *_, **__: told.append((user_id, kind)) or True)
    assert run_due_event_reminders()["sent"] == 2 and run_due_event_reminders()["sent"] == 0
    told.clear()
    school("DELETE", f"/school/events/{event}")
    assert {kind for _, kind in told} == {"event_cancelled"} and len(told) == 2
    assert candidate("GET", "/events")["events"] == [] == approved("GET", "/events")["events"]


def test_figures_of_an_internship():
    short = student_contracts.internship("2027-03-01", "2027-04-23", 35)
    assert (short["hours"], short["paid"]) == (280, False)
    long = student_contracts.internship("2027-03-01", "2027-06-30", 35)
    assert long["paid"] and long["total"] == round(long["hours"] * 4.5, 2) and not long["too_long"]
    assert student_contracts.internship("2027-01-04", "2027-09-30", 35)["too_long"]


def test_pay_of_an_apprentice():
    lines = student_contracts.apprentice("2008-11-15", "2026-09-01", "2028-08-31")["lines"]
    assert [(line["from"], line["share"]) for line in lines] == [
        ("2026-09-01", 27), ("2026-12-01", 43), ("2027-09-01", 51),
    ]
    assert lines[0]["monthly"] == round(1897.35 * 0.27, 2)
    [adult] = student_contracts.apprentice("1995-01-01", "2027-01-04", "2027-12-31")["lines"]
    assert adult["share"] == 100
    with pytest.raises(companies.CompanyError):
        student_contracts.apprentice("2020-01-01", "2026-09-01", "2027-08-31")
    plan = {step["key"]: step["on"] for step in student_contracts.steps("apprenticeship", "2027-01-08")}
    assert plan["opco"] == "2027-01-14" and date.fromisoformat(plan["declaration"]) < date(2027, 1, 8)


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="LaTeX is not installed")
def test_the_papers(school, candidate):  # noqa: F811
    dates = {"starts_on": "2027-03-01", "ends_on": "2027-08-31", "born_on": "2008-11-15"}
    for kind in ("internship", "apprenticeship"):
        answer = school.client.post(
            "/contracts/pdf", json={"kind": kind, **dates, "student": "Léa & \\input{x} Petit", "missions": "Vente 100 %"},
            headers=school.headers,
        )
        assert answer.status_code == 200, answer.text
        assert answer.content.startswith(b"%PDF")
    candidate("POST", "/contracts/pdf", {"kind": "internship", **dates}, code=403)


def test_a_school_of_another_country(client, admin, monkeypatch):  # noqa: F811
    from services.offer_store import BOARD, replace_offers

    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    belgian = {**SCHOOL, "country": "Belgique", "registration_number": "BE 0123", "postal_code": "1000", "city": "Bruxelles"}
    assert client.post("/auth/register-school", json={**belgian, "registration_number": "1"}).status_code == 400
    assert client.post("/auth/register-school", json=belgian).status_code == 200
    school = Session(client, SCHOOL["email"])
    admin("POST", f"/api/admin/schools/{school.user['id']}/status", {"status": "approved"})
    replace_offers("lever:acme", BOARD, "Acme", [
        board_offer("1", "Stage comptabilité", location="Lyon, France"),
        board_offer("2", "Stage vente", location="Bruxelles, Belgique", _country="be"),
        board_offer("3", "Auszubildende Buchhaltung", location="Eupen, Belgique", _country="be"),
        board_offer("4", "Leiter Ausbildung", location="Eupen, Belgique", _country="be"),
    ])
    shown = {offer["title"]: offer["contract_type"] for offer in school("GET", "/school/offers")["offers"]}
    assert shown == {"Stage vente": "Stage", "Auszubildende Buchhaltung": "Alternance"}
    assert school("GET", "/school")["school"]["country"] == "Belgique"


def test_no_invitation_without_a_first_try(school, monkeypatch):  # noqa: F811
    """A failed e-mail can be sent again."""
    monkeypatch.setattr(companies, "send_mail", lambda *args, **_: False)
    found = school_students.import_list(school.user["id"], b"email\na@example.com", save=True)
    assert school_students.invite_all(school.user["id"], "CFA", found["waiting"], "fr") == 0
    again = school_students.import_list(school.user["id"], b"email\na@example.com", save=True)
    assert again["waiting"] == found["waiting"]
    assert company_team.MAX_TEAM > 1
