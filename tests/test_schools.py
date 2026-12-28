"""Schools (CFA): approval, invitation link, and what they see of their students."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from database import adapt_sql, connect
from persistence import upsert_active_cv_document
from services.companies import now_iso
from services.data_retention import purge_old_data
from services.offer_store import BOARD, replace_offers
from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE,
    COMPANY,
    OFFER,
    SIRET,
    Session,
    admin,
    approved,
    candidate,
    client,
    company,
)
from tests.test_offer_store import board_offer

BOARD_OFFERS = [
    board_offer("1", "Alternance - Comptable", location="Bordeaux, France", published_at="2025-12-20T10:00:00Z"),
    board_offer("2", "Stage comptabilité", location="Lyon, France", published_at="2025-12-22T10:00:00Z"),
    board_offer("3", "Comptable", contract_type="CDI", location="Lyon, France", published_at="2025-12-21T10:00:00Z"),
    board_offer("4", "Comptable", contract_type="CDI", location="Bruxelles, Belgique", _country="be"),
    board_offer("5", "Stage vente", location="Bruxelles, Belgique", _country="be"),
]

SCHOOL = {
    "email": "contact@cfa.fr", "password": "Secret123!", "contact_name": "Nora Petit", "phone": "0400000000",
    "name": "CFA des Ateliers", "registration_number": SIRET, "postal_code": "69002", "city": "Lyon",
}


@pytest.fixture()
def school(client, admin):  # noqa: F811
    assert client.post("/auth/register-school", json=SCHOOL).status_code == 200
    session = Session(client, SCHOOL["email"])
    admin("POST", f"/api/admin/schools/{session.user['id']}/status", {"status": "approved"})
    session("PUT", "/school/email-domains", {"domains": ["example.com"]})  # of the students of these tests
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
        "name": "CFA des Ateliers", "city": "Lyon", "domains": ["example.com"], "group": "", "personal": False,
    }
    candidate("POST", "/me/school", {"code": code, "agreed": False}, code=400)
    assert candidate("GET", "/me/school") == {"school": None, "request": None}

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


def test_a_new_student_says_what_they_search(client, school, candidate):  # noqa: F811
    new = {"full_name": "Léa Petit", "email": "lea@example.com", "password": "Secret123!"}
    assert client.post("/auth/register", json=new).status_code == 200
    student = Session(client, new["email"])
    assert student("GET", "/users/me")["contract_types"] == ["CDI"]
    join(student, school)
    assert student("GET", "/users/me")["contract_types"] == ["CDI"]
    join(student, school, contracts=["Stage", "CDD"])
    assert student("GET", "/users/me")["contract_types"] == ["CDD", "Stage"]
    join(student, school, contracts=["Alternance"])
    assert student("GET", "/users/me")["contract_types"] == ["Alternance"]
    code = school("GET", "/school")["code"]
    student("POST", "/me/school", {"code": code, "agreed": True, "contracts": ["Bénévolat"]}, code=400)

    before = candidate("GET", "/users/me")["contract_types"]
    join(candidate, school, contracts=["Stage"])  # a search already chosen is left alone
    assert candidate("GET", "/users/me")["contract_types"] == before


def test_a_new_link_replaces_the_previous_one(client, school, candidate):  # noqa: F811
    join(candidate, school)
    old = school("GET", "/school")["code"]
    assert school("POST", "/school/link")["code"] == school("GET", "/school")["code"] != old
    assert client.post("/auth/school-invitation", json={"code": old}).status_code == 404
    assert figures(school)[0] == 1


@pytest.mark.parametrize("contract", ["Alternance", "CDI", "Stage"])
def test_a_hire_is_counted_by_itself(school, candidate, approved, contract):  # noqa: F811
    join(candidate, school)
    offer = approved("POST", "/company/offers", {**OFFER, "contract_type": contract})["id"]
    candidate("POST", f"/company-offers/{offer}/apply")
    [received] = approved("GET", f"/company/offers/{offer}/applications")["applications"]
    path = f"/company/applications/{received['id']}"
    approved("PATCH", path, {"status": "hired"})
    assert figures(school)[1] == 1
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
    assert candidate("GET", "/me/school") == {"school": None, "request": None}
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM school_students").fetchone()["n"] == 0


def test_the_administrator_sees_the_school_in_the_support(school, admin):  # noqa: F811
    school("POST", "/api/support/messages", {"body": "Bonjour"})
    [row] = [r for r in admin("GET", "/api/admin/support/conversations")["conversations"] if r["user_id"] == school.user["id"]]
    assert row["full_name"].startswith("CFA des Ateliers")


def test_a_school_reads_the_offers_of_every_contract_and_its_week(school, approved, candidate, company, admin, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    offer = approved("POST", "/company/offers", {**OFFER, "contract_type": "Alternance", "region": "Auvergne-Rhône-Alpes"})
    approved("POST", "/company/offers", OFFER)
    replace_offers("lever:acme", BOARD, "Acme", BOARD_OFFERS)
    [seen] = school("GET", "/school/offers?place=auvergne-rhone-alpes&days=7")["offers"]
    assert (seen["id"], seen["company"]["name"], "score" in seen, "min_score" in seen) == (offer["id"], "Acme", False, False)
    week = school("GET", "/school/week")
    assert {key: week[key] for key in ("region", "joined", "found", "offers")} == {
        "region": "Auvergne-Rhône-Alpes", "joined": 0, "found": 0, "offers": 1,
    }
    join(candidate, school)
    candidate("PATCH", "/me/school", {"found": True})
    week = school("GET", "/school/week")
    assert (week["joined"], week["found"]) == (1, 1)
    with connect() as conn:
        conn.execute("UPDATE school_students SET joined_at = '2020-01-01T00:00:00+00:00', found_at = '2020-02-01T00:00:00+00:00'")
        conn.execute("UPDATE company_offers SET published_at = '2020-01-01T00:00:00+00:00'")
    assert school("GET", "/school/week")["joined"] == school("GET", "/school/week")["found"] == 0
    for path in ("/school/week", "/school/offers"):
        candidate("GET", path, code=403)


def test_a_company_reads_how_many_schools_shared_its_offer(school, approved, candidate, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    replace_offers("lever:acme", BOARD, "Acme", BOARD_OFFERS)
    offer = approved("POST", "/company/offers", OFFER)["id"]
    assert approved("GET", f"/company/offers/{offer}")["schools"] == 0
    for _ in range(2):  # the same school counts once
        assert school("POST", "/school/shares", {"offer_id": offer})["shared_at"]
    [stage] = school("GET", "/school/offers?contract=Stage")["offers"]
    assert stage["shared_at"] == ""
    school("POST", "/school/shares", {"url": stage["url"]})
    assert all(seen["shared_at"] for seen in school("GET", "/school/offers?contract=Stage&contract=CDI")["offers"])
    assert approved("GET", f"/company/offers/{offer}")["schools"] == 1
    assert [seen["schools"] for seen in approved("GET", "/company")["offers"]] == [1]
    assert len(school("GET", "/users/me/export")["school"]["shared_offers"]) == 2
    assert "schools" not in candidate("GET", f"/company-offers/{offer}")

    school("POST", "/school/shares", {"offer_id": 999}, code=404)
    school("POST", "/school/shares", {"url": "javascript:alert(1)"}, code=404)
    candidate("POST", "/school/shares", {"offer_id": offer}, code=403)
    school("DELETE", "/users/me")
    assert approved("GET", f"/company/offers/{offer}")["schools"] == 0
    approved("DELETE", f"/company/offers/{offer}")


@pytest.mark.parametrize(
    "query,found",
    [
        ("", ["2", "1"]),  # without a job: work-study offers and internships
        ("contract=Stage", ["2"]),
        ("contract=CDI", []),
        ("title=comptable", ["2", "3", "1"]),  # every contract, in France
        ("title=comptable&contract=CDI", ["3"]),
        ("title=comptable&contract=CDI&contract=Alternance", ["3", "1"]),
        ("title=comptable&place=lyon", ["2", "3"]),
        ("title=comptable&domain=food", []),
    ],
)
def test_the_career_sites_searched_by_a_school(school, monkeypatch, query, found):
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    replace_offers("lever:acme", BOARD, "Acme", BOARD_OFFERS)
    answer = school("GET", f"/school/offers?{query}")
    assert [offer["url"].rpartition("/")[2] for offer in answer["offers"]] == found


@pytest.mark.parametrize(
    "postal_code,region",
    [("69002", "Auvergne-Rhône-Alpes"), ("75 011", "Île-de-France"), ("20090", "Corse"), ("1", ""), ("", "")],
)
def test_the_region_comes_from_the_postal_code(postal_code, region):
    from services.schools import region_of

    assert region_of(postal_code) == region


def test_a_school_shows_its_page_when_it_wants(client, admin):  # noqa: F811
    client.post("/auth/register-school", json=SCHOOL)
    school = Session(client, SCHOOL["email"])
    number, body = school.user["id"], {"description": "Un CFA.", "trainings": "CAP Cuisine", "website": "cfa.fr"}

    def seen() -> int:
        return client.get(f"/schools/{number}").status_code

    school("PUT", "/school/page", {"online": True}, code=400)  # empty
    school("PUT", "/school/page", {**body, "website": "javascript:alert(1)"}, code=400)
    saved = school("PUT", "/school/page", {**body, "online": True})
    assert (saved["online"], saved["wanted"], seen()) == (False, True, 404)  # not approved yet
    admin("POST", f"/api/admin/schools/{number}/status", {"status": "approved"})
    shown = client.get(f"/schools/{number}").json()["school"]
    assert set(shown) == {"id", "name", "city", "country", "region", "website", "description", "trainings", "posts"}
    assert shown["website"] == "https://cfa.fr"
    assert "/ecoles/" not in client.get("/sitemap.xml").text
    school("PUT", "/school/page", {**body, "online": False})
    assert seen() == 404 and school("GET", "/school/page")["school"]["trainings"] == "CAP Cuisine"


def test_a_reported_school_page_is_emptied_then_restored(client, admin, monkeypatch):  # noqa: F811
    from services import reports
    from tests.test_reports import REASONING, send

    monkeypatch.setattr(reports, "_mail", lambda *_: None)
    client.post("/auth/register-school", json=SCHOOL)
    school = Session(client, SCHOOL["email"])
    number = school.user["id"]
    send(client, number, 404, kind="school")  # nothing to see yet
    admin("POST", f"/api/admin/schools/{number}/status", {"status": "approved"})
    school("PUT", "/school/page", {"description": "Un CFA.", "online": True})
    send(client, number, kind="school")
    path = f"/api/admin/reports/{admin('GET', '/api/admin/reports')['reports'][0]['id']}"
    decided = admin("POST", f"{path}/decision", {"outcome": "removed", "measure": "school_page", **REASONING})
    assert decided["schools"][0]["page_shown"] == 0
    assert client.get(f"/schools/{number}").status_code == 404
    admin("POST", f"{path}/restore")
    assert client.get(f"/schools/{number}").json()["school"]["description"] == "Un CFA."


def test_candidates_find_companies_and_schools(client, admin, candidate, approved):  # noqa: F811
    client.post("/auth/register-school", json=SCHOOL)
    school = Session(client, SCHOOL["email"])
    number = school.user["id"]
    admin("POST", f"/api/admin/schools/{number}/status", {"status": "approved"})

    def found(query: str = "") -> list[str]:
        return [one["kind"] for one in candidate("GET", f"/me/directory{query}")["results"]]

    assert found() == ["company"]  # the school has not shown its page
    page = {"description": "Un CFA.", "trainings": "CAP Pâtisserie", "online": True}
    school("PUT", "/school/page", page)
    assert sorted(found()) == ["company", "school"]
    assert (found("?kind=school"), found("?q=patisserie LYON"), found("?q=acme"), found("?page=2")) == (
        ["school"], ["school"], ["company"], [],
    )
    school("GET", "/me/directory", code=403)

    news = {"title": "Porte ouverte", "body": "Samedi, de 9 h à 17 h."}
    school("POST", "/school/posts", news)
    shown = candidate("GET", "/me/company-news")["news"][0]
    assert (shown["title"], shown["company"]["kind"], shown["company"]["id"]) == ("Porte ouverte", "school", number)
    assert client.post(f"/company-posts/{shown['id']}/view").status_code == 200
    own = school("GET", "/school/page")["school"]["posts"][0]
    assert (own["kind"], own["views"]) == ("news", 1)
    assert "views" not in client.get(f"/schools/{number}").json()["school"]["posts"][0]
    approved("DELETE", f"/company/posts/{own['id']}", code=404)  # of somebody else

    school("PUT", f"/school/posts/{own['id']}", {**news, "title": "Portes ouvertes"})
    school("PUT", "/school/page", {**page, "online": False})  # its news go away with its page
    assert candidate("GET", "/me/company-news")["news"] == [] and found() == ["company"]
    school("DELETE", f"/school/posts/{own['id']}")
    assert school("GET", "/school/page")["school"]["posts"] == []


def test_a_news_of_a_school_can_be_reported(client, admin, monkeypatch):  # noqa: F811
    from services import reports
    from tests.test_reports import REASONING, send

    monkeypatch.setattr(reports, "_mail", lambda *_: None)
    client.post("/auth/register-school", json=SCHOOL)
    school = Session(client, SCHOOL["email"])
    number = school.user["id"]
    admin("POST", f"/api/admin/schools/{number}/status", {"status": "approved"})
    school("PUT", "/school/page", {"description": "Un CFA.", "online": True})
    school("POST", "/school/posts", {"title": "Porte ouverte", "body": "Samedi."})
    page = f"/schools/{number}"
    send(client, client.get(page).json()["school"]["posts"][0]["id"], kind="post")
    row = admin("GET", "/api/admin/reports")["reports"][0]
    listed = admin("GET", "/api/admin/overview")["schools"][0]
    assert (listed["page_shown"], listed["posts"]) == (1, 1)
    assert admin("GET", f"/api/admin/companies/{number}/posts")["posts"][0]["title"] == "Porte ouverte"
    admin("POST", f"/api/admin/reports/{row['id']}/decision", {"outcome": "removed", "measure": "post", **REASONING})
    assert client.get(page).json()["school"]["posts"] == []
    assert school("GET", "/school/page")["school"]["posts"][0]["removed"] is True


def test_a_candidate_follows_a_school(client, admin, candidate, approved):  # noqa: F811
    client.post("/auth/register-school", json=SCHOOL)
    school = Session(client, SCHOOL["email"])
    number = school.user["id"]
    admin("POST", f"/api/admin/schools/{number}/status", {"status": "approved"})
    candidate("PUT", f"/me/followed-companies/{number}", code=404)  # no page yet
    page = {"description": "Un CFA.", "online": True}
    school("PUT", "/school/page", page)
    school("POST", "/school/posts", {"title": "Porte ouverte", "body": "Samedi."})
    approved("POST", "/company/posts", {"kind": "news", "title": "Nouvel atelier", "body": "Texte."})
    news = lambda: [item["title"] for item in candidate("GET", "/me/company-news")["news"]]  # noqa: E731
    assert news() == ["Nouvel atelier", "Porte ouverte"]

    candidate("PUT", f"/me/followed-companies/{number}")
    candidate("PUT", f"/me/followed-companies/{approved.user['id']}")
    candidate("DELETE", f"/me/followed-companies/{approved.user['id']}")
    assert news() == ["Porte ouverte", "Nouvel atelier"]  # followed first
    followed = candidate("GET", "/me/followed-companies")["companies"]
    assert [(one["id"], one["kind"], one["online"]) for one in followed] == [(number, "school", True)]
    assert school("GET", "/school/page")["followers"] == 1 and school("GET", "/school/week")["followers"] == 1
    assert "followers" not in client.get(f"/schools/{number}").json()

    school("PUT", "/school/page", {**page, "online": False})
    assert candidate("GET", "/me/followed-companies")["companies"][0]["online"] is False
    candidate("DELETE", f"/me/followed-companies/{number}")
    assert candidate("GET", "/me/followed-companies")["companies"] == []


def test_the_administrator_can_choose_every_measure():
    """The page of the administrator names its own measures: none may be missing there."""
    import re
    from pathlib import Path

    from services.reports import TARGETS

    page = Path("admin/static/index.html").read_text(encoding="utf-8")
    kinds = page.split("const REPORT_KINDS = {")[1].split("};")[0]
    measures = page.split("const REPORT_MEASURES = {")[1].split("\n    };")[0]
    for kind, target in TARGETS.items():
        assert f" {kind}: " in kinds
        listed = re.search(rf"^      {kind}: (.*?)(?=^      \w+: |\Z)", measures, re.S | re.M)
        assert listed and set(target.measures) == set(re.findall(r'\["(\w+)"', listed[1])), kind


def test_a_refusal_tells_its_reason(client, admin, company, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr(
        "email_service.send_alert_email", lambda to, *_a, **values: sent.append((to, values["text_body"])) or (True, "")
    )
    path = f"/api/admin/companies/{company.user['id']}/status"
    admin("POST", path, {"status": "refused", "reason": " Le SIRET est celui d'un autre établissement. "})
    reason = "Le SIRET est celui d'un autre établissement."
    assert company("GET", "/company")["company"]["refusal_reason"] == reason
    assert sent[-1][0] == company.user["email"] and reason in sent[-1][1]

    # Kept with the correction, for the administrator to check it. Forgotten once approved.
    company("PUT", "/company", COMPANY)
    [row] = admin("GET", "/api/admin/companies")["companies"]
    assert (row["status"], row["refusal_reason"]) == ("pending", reason)
    admin("POST", path, {"status": "approved", "reason": "ignored"})
    assert company("GET", "/company")["company"]["refusal_reason"] == ""


def test_a_school_is_suspended_with_reasons_even_without_a_page(client, school, admin):  # noqa: F811
    decision = {"ground": "rules", "basis": "Informations exactes", "explanation": "Cette école a fermé ses portes."}
    target = {"kind": "school_account", "target_id": str(school.user["id"]), "measure": "suspend_school"}
    answer = admin("POST", "/api/admin/restrictions", {**target, **decision})
    [row] = answer["schools"]
    assert (row["status"], row["refusal_reason"]) == ("refused", decision["explanation"])
    home = school("GET", "/school")
    assert (home["code"], home["school"]["refusal_reason"]) == ("", decision["explanation"])
    assert "compte école suspendu" in school("GET", "/api/support/messages")["messages"][-1]["body"]

    [row] = admin("POST", f"/api/admin/reports/{answer['reports'][0]['id']}/restore")["schools"]
    assert (row["status"], row["refusal_reason"]) == ("approved", "")
    # Nobody reports an account, only its page.
    assert client.post("/reports", json={
        "kind": "school_account", "target_id": target["target_id"], "reason": "scam", "details": "Une fausse école.",
        "good_faith": True, "name": "Zoé Petit", "email": "zoe@example.com",
    }).status_code == 404


def test_the_figures_of_companies_and_schools(client, school, approved, admin, candidate):  # noqa: F811
    path = "/api/admin/organisations/statistics"
    assert client.get(path).status_code in (401, 403)
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply")
    join(candidate, school)
    stats = admin("GET", path)
    assert school("GET", "/school")["shared"] is False
    school("POST", "/school/shares", {"offer_id": offer["id"]})
    assert school("GET", "/school")["shared"] is True
    assert stats["totals"] == {
        "companies": 1, "companies_seen": 1, "schools": 1, "schools_seen": 1, "offers": 1, "applications": 1,
        "unanswered": 1, "hired": 0, "students": 1, "students_found": 0,
    }
    assert [stats["series"][name][-1]["value"] for name in ("signups", "offers", "applications")] == [2, 1, 1]
    assert (stats["quiet"], stats["quiet_total"]) == ([], 0)

    with connect() as conn:
        conn.execute("UPDATE users SET created_at = '2020-01-01T00:00:00+00:00', last_login_at = ''")
        conn.execute(adapt_sql("UPDATE users SET last_login_at = ? WHERE id = ?"), (now_iso(), school.user["id"]))
    stats = admin("GET", path)
    [quiet] = stats["quiet"]
    assert (quiet["kind"], quiet["id"], quiet["in_use"]) == ("companies", approved.user["id"], 1)
    assert quiet["days_away"] > 2000 and quiet["written_at"] == ""
    assert COMPANY["name"] in quiet["message"]
    # Its message leaves by e-mail, then the date is told.
    admin("POST", f"/api/admin/support/conversations/{quiet['id']}", {"body": quiet["message"]})
    assert admin("GET", path)["quiet"][0]["written_at"]
    assert (stats["totals"]["companies_seen"], stats["totals"]["schools_seen"]) == (0, 1)


def test_a_school_sends_offers_to_the_students_who_still_search(school, approved, candidate, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    replace_offers("lever:acme", BOARD, "Acme", BOARD_OFFERS)
    offer = approved("POST", "/company/offers", OFFER)["id"]
    stage = next(seen for seen in school("GET", "/school/offers?contract=Stage")["offers"] if "url" in seen)
    received = lambda: candidate("GET", "/me/today")["school"]  # noqa: E731
    join(candidate, school)
    school("POST", "/school/shares", {"url": stage["url"]})
    assert received() is None  # shared outside only

    told = []
    monkeypatch.setattr("services.push.send", lambda user_id, choice, title, text, path: told.append((title, text)) or True)
    with connect() as conn:
        conn.execute(
            adapt_sql(
                "INSERT INTO push_devices (endpoint, user_id, p256dh, auth, password_mark, created_at)"
                " VALUES ('https://web.push.apple.com/1', ?, 'k', 'a', 'm', ?)"
            ),
            (candidate.user["id"], now_iso()),
        )
        conn.execute(
            adapt_sql("UPDATE users SET target_job_title = 'Comptable', contract_type = 'Stage', other_contracts = '[]' WHERE id = ?"),
            (candidate.user["id"],),
        )
    assert school("POST", "/school/sent-offers", {"offer_id": offer})["students"] == 1
    assert told == []  # not what this student looks for
    for _ in range(2):  # told once a day at most
        assert school("POST", "/school/sent-offers", {"url": stage["url"]})["sent_at"]
    assert told == [("CFA des Ateliers vous envoie une offre", "Stage comptabilité – Acme")]
    seen = received()
    assert seen["name"] == "CFA des Ateliers"
    assert [item.get("url") or item["id"] for item in seen["offers"]] == [stage["url"], offer]  # what fits comes first
    assert all(item["sent_at"] for item in school("GET", "/school/offers?contract=Stage")["offers"] if "url" in item)

    school("POST", "/school/sent-offers/take-back", {"offer_id": offer})
    assert [item.get("url") for item in received()["offers"]] == [stage["url"]]
    replace_offers("lever:acme", BOARD, "Acme", BOARD_OFFERS[:1])  # closed on the career site
    assert received() is None
    school("POST", "/school/sent-offers", {"url": stage["url"]}, code=404)
    school("POST", "/school/sent-offers", {"offer_id": 999}, code=404)
    candidate("POST", "/school/sent-offers", {"offer_id": offer}, code=403)

    school("POST", "/school/sent-offers", {"offer_id": offer})
    assert received()
    candidate("PATCH", "/me/school", {"found": True})
    assert received() is None
    assert school("POST", "/school/sent-offers", {"offer_id": offer})["students"] == 0
    candidate("PATCH", "/me/school", {"found": False})
    with connect() as conn:
        conn.execute("UPDATE school_shares SET sent_at = '2020-01-01T00:00:00+00:00'")
    assert received() is None
    with connect() as conn:
        conn.execute("UPDATE schools SET status = 'refused'")
    school("POST", "/school/sent-offers", {"offer_id": offer}, code=403)


@pytest.fixture()
def mails(monkeypatch):
    """Codes by address, and the short e-mails sent to each address."""
    codes: dict[str, str] = {}
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr("email_service.send_school_code", lambda to, code, **_: codes.__setitem__(to, code) or (True, ""))
    monkeypatch.setattr("services.companies.send_mail", lambda to, name, locale, kind, *_: sent.append((to, kind)) or True)
    return codes, sent


def test_a_student_confirms_an_address_of_the_school(client, school, candidate, mails):  # noqa: F811
    codes, _ = mails
    for wrong in (["gmail.com"], ["orange.fr"], ["yahoo.co.uk"], ["cfa"], ["cfa .fr"], [f"e{n}.cfa.fr" for n in range(6)]):
        school("PUT", "/school/email-domains", {"domains": wrong}, code=400)
    saved = school("PUT", "/school/email-domains", {"domains": [" @Cfa.fr", "nora@etu.cfa.fr", "cfa.fr"]})
    assert saved == {"domains": ["cfa.fr", "etu.cfa.fr"]} == {"domains": school("GET", "/school")["domains"]}
    candidate("PUT", "/school/email-domains", {"domains": ["cfa.fr"]}, code=403)

    link = {"code": school("GET", "/school")["code"]}
    body = {**link, "agreed": True, "email": "Jeanne@etu.cfa.fr"}
    candidate("POST", "/me/school", {**link, "agreed": True}, code=400)  # the link alone is not enough
    for email in ("jeanne@other.fr", "jeanne@fakecfa.fr", "jeanne@x.etu.cfa.fr"):
        candidate("POST", "/me/school/email-code", {**link, "email": email}, code=400)
    candidate("POST", "/me/school", {**body, "email_code": "AAAAAAAA"}, code=400)  # nothing was sent
    candidate("POST", "/me/school/email-code", {**link, "email": body["email"]})
    candidate("POST", "/me/school/email-code", {**link, "email": body["email"]}, code=400)  # too soon
    code = codes["jeanne@etu.cfa.fr"]
    candidate("POST", "/me/school", {**body, "email": "paul@etu.cfa.fr", "email_code": code}, code=400)
    candidate("POST", "/me/school", {**body, "email_code": "AAAAAAAA"}, code=400)
    assert figures(school) == (0, 0, [])
    assert candidate("POST", "/me/school", {**body, "email_code": code.lower()})["school"]["name"] == "CFA des Ateliers"
    assert figures(school) == (1, 0, [])
    assert "etu.cfa.fr" not in str(school("GET", "/school")["named"])
    candidate("DELETE", "/me/school")
    candidate("POST", "/me/school", {**body, "email_code": code}, code=400)  # a code works once


def test_an_address_serves_one_account_and_five_guesses(client, school, candidate, mails):  # noqa: F811
    codes, _ = mails
    new = {"full_name": "Léa Petit", "email": "lea@other.org", "password": "Secret123!"}
    assert client.post("/auth/register", json=new).status_code == 200
    with connect() as conn:
        conn.execute("UPDATE users SET email_verified = 1")
    other = Session(client, new["email"])
    join(candidate, school)  # jeanne@example.com is the address of the account
    link = {"code": school("GET", "/school")["code"]}
    other("POST", "/me/school/email-code", {**link, "email": CANDIDATE["email"]}, code=400)
    other("POST", "/me/school/email-code", {**link, "email": "lea@example.com"})
    for _ in range(5):
        other("POST", "/me/school", {**link, "agreed": True, "email": "lea@example.com", "email_code": "A"}, code=400)
    right = {**link, "agreed": True, "email": "lea@example.com", "email_code": codes["lea@example.com"]}
    other("POST", "/me/school", right, code=400)


def test_without_an_address_the_school_decides(client, school, candidate, mails):  # noqa: F811
    _, sent = mails
    school("PUT", "/school/email-domains", {"domains": []})
    link = {"code": school("GET", "/school")["code"], "agreed": True, "ask": True}
    answer = candidate("POST", "/me/school", link)
    assert (answer["school"], answer["request"]["name"], answer["request"]["refused"]) == (None, "CFA des Ateliers", False)
    candidate("POST", "/me/school", link)
    assert sent == [(SCHOOL["email"], "student_asks")]  # told once
    assert figures(school) == (0, 0, [])
    [waiting] = school("GET", "/school")["requests"]
    assert (waiting["id"], waiting["name"]) == (candidate.user["id"], "Jeanne Martin")
    assert candidate("GET", "/users/me/export")["school_request"]["name"] == "CFA des Ateliers"

    assert candidate("DELETE", "/me/school/request")["request"] is None
    assert school("POST", "/school/requests", {"students": [waiting["id"]], "accept": True}) == {"answered": 0}
    assert figures(school) == (0, 0, [])

    candidate("POST", "/me/school", link)
    assert school("POST", "/school/requests", {"students": [waiting["id"], 999], "accept": True}) == {"answered": 1}
    assert sent[-1] == (CANDIDATE["email"], "student_accepted")
    assert candidate("GET", "/me/school")["request"] is None
    assert figures(school) == (1, 0, [])  # the name is hidden again
    candidate("POST", "/me/school", link, code=400)  # already there

    candidate("DELETE", "/me/school")
    candidate("POST", "/me/school", link)
    candidate("POST", "/school/requests", {"students": [1], "accept": True}, code=403)
    school("POST", "/school/requests", {"students": [waiting["id"]], "accept": False})
    assert sent[-1] == (CANDIDATE["email"], "student_refused")
    assert school("GET", "/school")["requests"] == []
    assert candidate("DELETE", "/me/school/request")["request"]["refused"]
    candidate("POST", "/me/school", link, code=400)
    purge_old_data(datetime.now(timezone.utc) + timedelta(days=100))
    assert candidate("GET", "/me/school")["request"] is None


def test_the_report_of_a_school_and_the_students_without_news(client, school, candidate, mails):  # noqa: F811
    _, sent = mails
    join(candidate, school)
    report = school("GET", "/school/report")
    this_month = now_iso()[:7]
    assert (report["students"], report["searching"], report["silent"], report["to_ask"]) == (1, 1, 0, 0)
    assert report["months"][0] == {"month": this_month, "joined": 1, "found": 0} and len(report["months"]) == 12
    question = lambda: candidate("GET", "/me/today")["school_question"]  # noqa: E731
    assert question() == ""

    def back_in_time():
        with connect() as conn:
            conn.execute("UPDATE school_students SET joined_at = '2026-01-10T00:00:00+00:00', checked_at = ''")

    back_in_time()
    assert question() == "CFA des Ateliers"
    assert school("GET", "/school/report")["to_ask"] == 1
    assert school("POST", "/school/ask-news") == {"asked": 1}
    assert school("POST", "/school/ask-news") == {"asked": 0}  # once a month
    assert sent == [(CANDIDATE["email"], "student_news")]
    report = school("GET", "/school/report")
    assert (report["silent"], report["to_ask"]) == (1, 0)

    candidate("PATCH", "/me/school", {"found": False})  # still searching: these are news
    assert question() == "" and school("GET", "/school/report")["silent"] == 0
    back_in_time()
    candidate("PATCH", "/me/school", {"found": True})
    assert question() == ""
    report = school("GET", "/school/report")
    assert (report["found"], report["hired_here"], report["median_days"]) == (1, 0, None)  # one student: no delay
    assert candidate.user["full_name"] not in str(report)
    for path in ("/school/report", "/school/offers"):
        candidate("GET", path, code=403)
    with connect() as conn:
        conn.execute("UPDATE schools SET status = 'pending'")
    school("GET", "/school/report", code=403)
    school("POST", "/school/ask-news", code=403)


def test_the_delay_needs_three_students(school):  # noqa: F811
    from services.school_report import read_report

    with connect() as conn:
        for number, day in enumerate(("03", "11", "21"), 1):
            conn.execute(
                adapt_sql("INSERT INTO users (full_name, email, password_hash, created_at) VALUES ('E', ?, 'x', ?)"),
                (f"e{number}@example.com", now_iso()),
            )
            conn.execute(
                adapt_sql(
                    "INSERT INTO school_students (user_id, school_id, joined_at, found_at, found_by)"
                    " SELECT id, ?, '2026-01-01T00:00:00+00:00', ?, 'hire' FROM users WHERE email = ?"
                ),
                (school.user["id"], f"2026-01-{day}T00:00:00+00:00", f"e{number}@example.com"),
            )
    report = read_report(school.user["id"])
    assert (report["median_days"], report["hired_here"], report["found"]) == (10, 3, 3)


def test_a_company_proposes_its_offer_to_every_school(client, school, approved, candidate):  # noqa: F811
    near = approved("POST", "/company/offers", {**OFFER, "region": "Auvergne-Rhône-Alpes", "city": "Lyon"})["id"]
    far = approved("POST", "/company/offers", OFFER)["id"]  # Paris
    home = approved("POST", "/company/offers", {**OFFER, "work_mode": "remote"})["id"]
    reach = lambda offer: approved("GET", f"/company/offers/{offer}/schools")  # noqa: E731
    assert reach(near) == reach(far) == reach(home) == {"schools": 1, "proposed": 0}
    proposed = lambda: [offer["id"] for offer in school("GET", "/school/proposals")["offers"]]  # noqa: E731
    assert proposed() == []

    for _ in range(2):
        assert approved("POST", f"/company/offers/{near}/schools") == {"schools": 0, "proposed": 1}
    approved("POST", f"/company/offers/{far}/schools")
    approved("POST", f"/company/offers/{home}/schools")
    assert proposed()[0] == near and sorted(proposed()) == [near, far, home]  # its region first
    school("DELETE", f"/school/proposals/{far}")
    [shown] = [offer for offer in school("GET", "/school/proposals")["offers"] if offer["id"] == near]
    assert shown["company"]["name"] == "Acme" and "min_score" not in shown
    assert school("GET", "/school/week")["proposals"] == 2

    school("DELETE", f"/school/proposals/{home}")
    assert proposed() == [near]
    approved("POST", f"/company/offers/{home}/schools")  # put aside for good
    assert proposed() == [near]
    school("POST", "/school/sent-offers", {"offer_id": near})
    assert proposed() == [] and school("GET", "/school/week")["proposals"] == 0
    assert approved("GET", f"/company/offers/{near}")["schools"] == 1

    candidate("GET", "/school/proposals", code=403)
    school("POST", f"/company/offers/{near}/schools", code=403)
    approved("POST", "/company/offers/999/schools", code=404)
    approved("DELETE", f"/company/offers/{home}")


def test_a_company_proposes_five_offers_a_week(school, approved):  # noqa: F811
    offers = [approved("POST", "/company/offers", {**OFFER, "work_mode": "remote"})["id"] for _ in range(6)]
    for offer in offers[:5]:
        approved("POST", f"/company/offers/{offer}/schools")
    approved("POST", f"/company/offers/{offers[5]}/schools", code=400)
    with connect() as conn:
        conn.execute("UPDATE offer_proposals SET proposed_at = '2020-01-01T00:00:00+00:00'")
    approved("POST", f"/company/offers/{offers[5]}/schools")


def test_a_school_no_longer_approved_cannot_act_on_students(school, candidate, admin, approved):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    school("PUT", "/school/email-domains", {"domains": []})
    candidate("POST", "/me/school", {"code": school("GET", "/school")["code"], "agreed": True, "ask": True})
    admin("POST", f"/api/admin/schools/{school.user['id']}/status", {"status": "refused"})
    school("POST", "/school/requests", {"students": [candidate.user["id"]], "accept": True}, code=403)
    school("POST", "/school/shares", {"offer_id": offer["id"]}, code=403)
    school("POST", "/school/sent-offers", {"offer_id": offer["id"]}, code=403)
    assert candidate("GET", "/me/school")["school"] is None


def test_the_company_counts_the_applications_from_schools(client, school, candidate, approved, admin):  # noqa: F811
    """Of the students of a school that shared the offer. Nothing says which application it is."""
    shared, other = approved("POST", "/company/offers", OFFER), approved("POST", "/company/offers", OFFER)
    join(candidate, school)
    school("POST", "/school/sent-offers", {"offer_id": shared["id"]})
    visitor = {**CANDIDATE, "email": "autre@example.com"}
    assert client.post("/auth/register", json=visitor).status_code == 200
    someone = Session(client, visitor["email"])
    upsert_active_cv_document(someone.user["id"], "cv", "Python, Docker.", {"competences_techniques": ["Python"]})
    candidate("POST", f"/company-offers/{shared['id']}/apply")
    candidate("POST", f"/company-offers/{other['id']}/apply")
    someone("POST", f"/company-offers/{shared['id']}/apply")

    offers = {offer["id"]: offer for offer in approved("GET", "/company")["offers"]}
    assert [(offers[o["id"]]["from_schools"], offers[o["id"]]["applications"]) for o in (shared, other)] == [(1, 2), (0, 1)]
    assert approved("GET", f"/company/offers/{shared['id']}")["from_schools"] == 1
    assert approved("GET", "/company/week")["results"]["from_schools"] == 1
    received = approved("GET", f"/company/offers/{shared['id']}/applications")["applications"]
    assert len(received) == 2 and "school" not in str([sorted(item) for item in received])
    assert "from_school" not in approved("GET", f"/company/applications/{received[0]['id']}")
    # Students who leave keep their application where it was counted; one taken back is no longer counted.
    candidate("DELETE", "/me/school")
    assert approved("GET", f"/company/offers/{shared['id']}")["from_schools"] == 1
