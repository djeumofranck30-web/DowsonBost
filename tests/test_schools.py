"""Schools (CFA): approval, invitation link, and what they see of their students."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from database import connect
from services.data_retention import purge_old_data
from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE,
    OFFER,
    SIRET,
    Session,
    admin,
    approved,
    candidate,
    client,
    company,
)

SCHOOL = {
    "email": "contact@cfa.fr", "password": "Secret123!", "contact_name": "Nora Petit", "phone": "0400000000",
    "name": "CFA des Ateliers", "registration_number": SIRET, "postal_code": "69002", "city": "Lyon",
}


@pytest.fixture()
def school(client, admin):  # noqa: F811
    assert client.post("/auth/register-school", json=SCHOOL).status_code == 200
    session = Session(client, SCHOOL["email"])
    admin("POST", f"/api/admin/schools/{session.user['id']}/status", {"status": "approved"})
    return session


def join(student, school, **choice):
    return student("POST", "/me/school", {"code": school("GET", "/school")["code"], "agreed": True, **choice})["school"]


def figures(school):
    home = school("GET", "/school")
    return home["students"], home["found"], [(item["name"], item["found"]) for item in home["named"]]


@pytest.mark.parametrize("change", [{"registration_number": "123"}, {"city": ""}, {"name": " "}, {"phone": "1"}])
def test_sign_up_refuses_incomplete_details(client, change):  # noqa: F811
    assert client.post("/auth/register-school", json={**SCHOOL, **change}).status_code == 400


def test_nothing_opens_before_the_approval(client, admin):  # noqa: F811
    client.post("/auth/register-school", json=SCHOOL)
    assert client.post("/auth/register-school", json=SCHOOL).status_code == 400
    waiting = Session(client, SCHOOL["email"])
    assert waiting("GET", "/school")["code"] == ""
    waiting("POST", "/school/link", code=403)
    with connect() as conn:
        code = conn.execute("SELECT invite_code FROM schools").fetchone()["invite_code"]
    assert client.post("/auth/school-invitation", json={"code": code}).status_code == 404
    [listed] = admin("GET", "/api/admin/overview")["schools"]
    assert (listed["name"], listed["status"], "invite_code" in listed) == ("CFA des Ateliers", "pending", False)


def test_each_side_keeps_to_its_routes(school, candidate, company):  # noqa: F811
    for path in ("/me/workspace", "/me/school", "/company", "/company-offers"):
        school("GET", path, code=403)
    for other in (candidate, company):
        other("GET", "/school", code=403)
    company("GET", "/me/school", code=403)


def test_the_student_agrees_and_chooses_what_is_seen(client, school, candidate):  # noqa: F811
    code = school("GET", "/school")["code"]
    assert client.post("/auth/school-invitation", json={"code": code}).json() == {
        "name": "CFA des Ateliers", "city": "Lyon",
    }
    candidate("POST", "/me/school", {"code": code, "agreed": False}, code=400)
    assert candidate("GET", "/me/school") == {"school": None}

    joined = join(candidate, school)
    assert (joined["name"], joined["show_name"], joined["found"]) == ("CFA des Ateliers", False, False)
    assert figures(school) == (1, 0, [])
    assert CANDIDATE["email"] not in str(school("GET", "/school"))

    candidate("PATCH", "/me/school", {"show_name": True})
    candidate("PATCH", "/me/school", {"found": True})
    assert figures(school) == (1, 1, [(candidate.user["full_name"], True)])
    candidate("PATCH", "/me/school", {"found": False, "show_name": False})
    assert figures(school) == (1, 0, [])
    candidate("DELETE", "/me/school")
    assert figures(school) == (0, 0, [])


def test_a_new_student_searches_a_work_study_contract(client, school, candidate):  # noqa: F811
    new = {"full_name": "Léa Petit", "email": "lea@example.com", "password": "Secret123!"}
    assert client.post("/auth/register", json=new).status_code == 200
    student = Session(client, new["email"])
    assert student("GET", "/users/me")["contract_types"] == ["CDI"]
    join(student, school)
    assert student("GET", "/users/me")["contract_types"] == ["Alternance"]

    before = candidate("GET", "/users/me")["contract_types"]
    join(candidate, school)
    assert candidate("GET", "/users/me")["contract_types"] == before


def test_a_new_link_replaces_the_previous_one(client, school, candidate):  # noqa: F811
    join(candidate, school)
    old = school("GET", "/school")["code"]
    assert school("POST", "/school/link")["code"] == school("GET", "/school")["code"] != old
    assert client.post("/auth/school-invitation", json={"code": old}).status_code == 404
    assert figures(school)[0] == 1


@pytest.mark.parametrize("contract, counted", [("Alternance", 1), ("CDI", 0)])
def test_a_hire_is_counted_by_itself(school, candidate, approved, contract, counted):  # noqa: F811
    join(candidate, school)
    offer = approved("POST", "/company/offers", {**OFFER, "contract_type": contract})["id"]
    candidate("POST", f"/company-offers/{offer}/apply")
    [received] = approved("GET", f"/company/offers/{offer}/applications")["applications"]
    path = f"/company/applications/{received['id']}"
    approved("PATCH", path, {"status": "hired"})
    assert figures(school)[1] == counted
    approved("PATCH", path, {"status": "interview"})  # clicked by mistake
    assert figures(school)[1] == 0
    candidate("PATCH", "/me/school", {"found": True})  # what the student says is kept
    approved("PATCH", path, {"status": "hired"})
    approved("PATCH", path, {"status": "interview"})
    assert figures(school)[1] == 1


def test_changing_the_number_or_a_suspension_closes_the_data(client, school, admin, candidate):  # noqa: F811
    join(candidate, school, show_name=True)
    details = {key: SCHOOL[key] for key in ("contact_name", "phone", "name", "registration_number", "postal_code")}
    assert school("PUT", "/school", {**details, "city": "Villeurbanne"}) == {"status": "approved"}
    assert school("PUT", "/school", {**details, "city": "Lyon", "name": "Autre CFA"}) == {"status": "pending"}
    assert figures(school) == (0, 0, [])
    [listed] = admin("POST", f"/api/admin/schools/{school.user['id']}/status", {"status": "approved"})["schools"]
    assert (listed["students"], figures(school)[0]) == (1, 1)


def test_deleted_accounts_and_old_agreements(school, candidate):  # noqa: F811
    join(candidate, school)
    assert candidate("GET", "/users/me/export")["school"]["name"] == "CFA des Ateliers"
    assert school("GET", "/users/me/export")["school"]["city"] == "Lyon"
    purge_old_data(datetime.now(timezone.utc) + timedelta(days=700))
    assert figures(school)[0] == 1
    purge_old_data(datetime.now(timezone.utc) + timedelta(days=800))
    assert figures(school)[0] == 0
    join(candidate, school)
    school("DELETE", "/users/me")
    assert candidate("GET", "/me/school") == {"school": None}
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM school_students").fetchone()["n"] == 0


def test_the_administrator_sees_the_school_in_the_support(school, admin):  # noqa: F811
    school("POST", "/api/support/messages", {"body": "Bonjour"})
    [row] = [r for r in admin("GET", "/api/admin/support/conversations")["conversations"] if r["user_id"] == school.user["id"]]
    assert row["full_name"].startswith("CFA des Ateliers")


def test_a_school_reads_the_work_study_offers_and_its_week(school, approved, candidate, company, admin):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "contract_type": "Alternance", "region": "Auvergne-Rhône-Alpes"})
    approved("POST", "/company/offers", OFFER)
    [seen] = school("GET", "/school/apprenticeships?place=auvergne-rhone-alpes")["offers"]
    assert (seen["id"], seen["company"]["name"], "score" in seen, "min_score" in seen) == (offer["id"], "Acme", False, False)
    assert school("GET", "/school/week") == {"region": "Auvergne-Rhône-Alpes", "joined": 0, "found": 0, "offers": 1}
    join(candidate, school)
    candidate("PATCH", "/me/school", {"found": True})
    week = school("GET", "/school/week")
    assert (week["joined"], week["found"]) == (1, 1)
    with connect() as conn:
        conn.execute("UPDATE school_students SET joined_at = '2020-01-01T00:00:00+00:00', found_at = '2020-02-01T00:00:00+00:00'")
        conn.execute("UPDATE company_offers SET published_at = '2020-01-01T00:00:00+00:00'")
    assert school("GET", "/school/week")["joined"] == school("GET", "/school/week")["found"] == 0
    for path in ("/school/week", "/school/apprenticeships"):
        candidate("GET", path, code=403)


@pytest.mark.parametrize(
    "postal_code,region",
    [("69002", "Auvergne-Rhône-Alpes"), ("75 011", "Île-de-France"), ("20090", "Corse"), ("1", ""), ("", "")],
)
def test_the_region_comes_from_the_postal_code(postal_code, region):
    from services.schools import region_of

    assert region_of(postal_code) == region
