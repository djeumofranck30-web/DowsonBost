"""One offer that hires several people, and answers given to several candidates at once."""

from datetime import datetime, timedelta, timezone

import pytest

from services.offer_import import read_file, template
from services.offer_pages import _facts, job_posting
from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE, OFFER, Session, admin, approved, candidate, client, company, mails,
)


@pytest.fixture
def people(client, candidate):  # noqa: F811
    from persistence import upsert_active_cv_document

    found = [candidate]
    for name in ("paul", "lina", "omar"):
        body = {**CANDIDATE, "email": f"{name}@example.com", "full_name": f"{name.title()} Roy"}
        assert client.post("/auth/register", json=body).status_code == 200
        found.append(Session(client, f"{name}@example.com"))
        upsert_active_cv_document(found[-1].user["id"], "cv", "Python, Docker.", {"competences_techniques": ["Python"]})
    return found


def _received(approved, offer, people):  # noqa: F811
    for person in people:
        person("POST", f"/company-offers/{offer}/apply")
    rows = approved("GET", f"/company/offers/{offer}/applications")["applications"]
    ids = {row["candidate_id"]: row["id"] for row in rows}
    return [ids[person.user["id"]] for person in people]


def _statuses(approved, offer):  # noqa: F811
    return {row["id"]: row["status"] for row in approved("GET", f"/company/offers/{offer}/applications")["applications"]}


def test_number_of_jobs(approved, client):  # noqa: F811
    from services.company_offers import open_offers

    one = approved("POST", "/company/offers", OFFER)
    ten = approved("POST", "/company/offers", {**OFFER, "openings": 10})
    assert (one["openings"], ten["openings"]) == (1, 10)
    # A software that does not know the field leaves it as it is.
    assert approved("PUT", f"/company/offers/{ten['id']}", OFFER)["openings"] == 10
    for wrong in (0, 1000):
        approved("POST", "/company/offers", {**OFFER, "openings": wrong}, 422)
    assert client.get(f"/public-offers/{ten['id']}").json()["offer"]["openings"] == 10
    [plain], [several] = open_offers(one["id"]), open_offers(ten["id"])
    assert dict(_facts(several))["Postes à pourvoir"] == "10" and job_posting(several)["totalJobOpenings"] == 10
    assert "Postes à pourvoir" not in dict(_facts(plain)) and "totalJobOpenings" not in job_posting(plain)


def test_number_of_jobs_in_a_spreadsheet():
    [line] = read_file(template())
    assert line["offer"]["openings"] == 1
    head, row = template().decode("utf-8-sig").splitlines()
    [line] = read_file(f"{head}\n{row.rsplit(';', 1)[0]};12\n".encode())
    assert line["ready"] and line["offer"]["openings"] == 12


def test_several_are_shortlisted_then_hired(approved, people, request):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "openings": 3})["id"]
    ids = _received(approved, offer, people)
    approved("PATCH", f"/company/applications/{ids[3]}", {"status": "rejected"})
    sent = request.getfixturevalue("mails")
    path = f"/company/offers/{offer}/move"
    assert approved("POST", path, {"application_ids": ids[:2], "status": "shortlisted"}) == {"moved": 2}
    assert len(sent) == 2
    # Those already further stay there, and nobody is told twice.
    assert approved("POST", path, {"application_ids": ids, "status": "shortlisted"}) == {"moved": 1}
    assert approved("POST", path, {"application_ids": ids, "status": "hired"}) == {"moved": 3}
    assert approved("POST", path, {"application_ids": ids, "status": "hired"}) == {"moved": 0}
    assert len(sent) == 6 and "omar@example.com" not in [to for to, _ in sent]
    assert list(_statuses(approved, offer).values()).count("hired") == 3
    assert _statuses(approved, offer)[ids[3]] == "rejected"
    assert approved("GET", f"/company/offers/{offer}")["days_to_hire"] == 0
    assert approved("GET", "/company")["offers"][0]["hired"] == 3
    approved("POST", path, {"application_ids": ids, "status": "received"}, 422)
    approved("POST", path, {"application_ids": [], "status": "hired"}, 422)
    people[0]("POST", path, {"application_ids": ids, "status": "hired"}, 403)


def test_only_the_applications_of_the_offer(approved, people):  # noqa: F811
    offers = [approved("POST", "/company/offers", OFFER)["id"] for _ in range(2)]
    [there] = _received(approved, offers[1], people[:1])
    assert approved("POST", f"/company/offers/{offers[0]}/move", {"application_ids": [there], "status": "hired"}) == {"moved": 0}
    approved("POST", "/company/offers/999/move", {"application_ids": [there], "status": "hired"}, 404)
    slot = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    body = {"application_ids": [there], "slots": [slot], "mode": "phone"}
    assert approved("POST", f"/company/offers/{offers[0]}/interviews", body) == {"invited": 0}
    assert _statuses(approved, offers[1]) == {there: "received"}


def test_the_same_dates_for_several(approved, people, request):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "openings": 3})["id"]
    ids = _received(approved, offer, people)
    first, second = ((datetime.now(timezone.utc) + timedelta(days=days)).isoformat() for days in (3, 4))
    approved("PUT", f"/company/applications/{ids[0]}/interview", {"slots": [first], "mode": "phone"})
    approved("PATCH", f"/company/applications/{ids[1]}", {"status": "rejected"})
    sent = request.getfixturevalue("mails")
    path = f"/company/offers/{offer}/interviews"
    body = {"application_ids": ids, "slots": [second], "mode": "onsite", "place": "1 rue de Paris"}
    approved("POST", path, {**body, "place": ""}, 400)
    approved("POST", path, {**body, "slots": ["2020-01-01T10:00:00Z"]}, 400)
    assert sent == []
    assert approved("POST", path, body) == {"invited": 2}
    assert sorted(to for to, _ in sent) == ["lina@example.com", "omar@example.com"]
    rows = {row["id"]: row for row in approved("GET", f"/company/offers/{offer}/applications")["applications"]}
    assert rows[ids[0]]["interview"]["mode"] == "phone"  # the dates already proposed stay
    assert rows[ids[1]]["interview"] is None
    assert {rows[one]["status"] for one in ids[2:]} == {"interview"}
    assert approved("POST", path, body) == {"invited": 0}


def test_several_are_invited_to_apply(approved, people, request):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)["id"]
    _received(approved, offer, people[:1])
    for person in people[1:3]:
        person("PUT", "/me/visibility", {"visible": True})
    numbers = [person.user["id"] for person in people]
    sent = request.getfixturevalue("mails")
    path = f"/company/offers/{offer}/invite"
    body = {"candidate_ids": numbers, "message": "Bonjour {prenom}, postulez !"}
    # One applied already, one is not visible.
    assert approved("POST", path, body) == {"invited": numbers[1:3]}
    assert sorted(to for to, _ in sent) == ["lina@example.com", "paul@example.com"]
    [chat] = people[1]("GET", "/me/company-conversations")["conversations"]
    messages = people[1]("GET", f"/me/company-conversations/{chat['id']}")["messages"]
    assert [message["body"] for message in messages] == ["Bonjour Paul, postulez !"]
    approved("POST", path, body, 404)  # nobody is left: the reason is told
    assert len(sent) == 2
    approved("PUT", f"/company/offers/{offer}", {**OFFER, "status": "closed"})
    approved("POST", path, body, 400)


def test_a_day_has_a_limit(approved, people, monkeypatch):  # noqa: F811
    from services import company_chat

    offer = approved("POST", "/company/offers", OFFER)["id"]
    for person in people:
        person("PUT", "/me/visibility", {"visible": True})
    monkeypatch.setattr(company_chat, "MAX_NEW_CONVERSATIONS_PER_DAY", 2)
    numbers = [person.user["id"] for person in people]
    assert approved("POST", f"/company/offers/{offer}/invite", {"candidate_ids": numbers, "message": "Bonjour"}) == {"invited": numbers[:2]}
