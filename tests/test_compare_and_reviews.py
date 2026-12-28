"""Applications side by side, and what candidates say about a recruitment."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from database import adapt_sql, connect
from persistence import upsert_active_cv_document
from services import recruitment_reviews
from services.data_retention import purge_old_data
from services.gdpr_export import export_user_data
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

NOTES = {"clarity": 5, "speed": 2, "respect": 4}
REPORT = {
    "kind": "review", "reason": "rules", "details": "Le commentaire insulte une personne de l'équipe.", "good_faith": True,
    "name": "Paul Roy", "email": "paul@example.com",
}


def person(client, name, skills):  # noqa: F811
    email = f"{name.lower()}@example.com"
    assert client.post("/auth/register", json={**CANDIDATE, "full_name": name, "email": email}).status_code == 200
    session = Session(client, email)
    upsert_active_cv_document(session.user["id"], "cv", f"{name}. {', '.join(skills)}.", {"competences_techniques": skills})
    return session


def apply(session, offer, **more):
    return session("POST", f"/company-offers/{offer}/apply", more)


@pytest.fixture()
def offer(approved):  # noqa: F811
    wanted = {**OFFER, "required_skills": ["Python"], "preferred_skills": ["Docker", "Kubernetes"], "min_score": 0}
    return approved("POST", "/company/offers", wanted)["id"]


@pytest.fixture()
def people(client):  # noqa: F811
    return [person(client, "Awa", ["Python", "Docker"]), person(client, "Leo", ["Python", "Kubernetes"]),
            person(client, "Zoe", ["Python"])]


def ids(company, offer):  # noqa: F811
    return {one["name"]: one["id"] for one in company("GET", f"/company/offers/{offer}/applications")["applications"]}


def test_applications_side_by_side(approved, offer, people, client):  # noqa: F811
    for one in people:
        apply(one, offer)
    numbers = ids(approved, offer)
    path = f"/company/offers/{offer}/compare"
    found = approved("GET", f"{path}?ids={numbers['Leo']}&ids={numbers['Awa']}")
    assert [one["name"] for one in found["candidates"]] == ["Leo", "Awa"]  # as they were chosen, never ranked
    lines = {line["name"]: line["states"] for line in found["criteria"]}
    assert lines["Python"] == ["yes", "yes"]
    assert (lines["Docker"], lines["Kubernetes"]) == (["no", "yes"], ["yes", "no"])
    assert not {"phone", "email", "photo", "cv"} & set(found["candidates"][0])

    approved("GET", f"{path}?ids={numbers['Leo']}", code=400)
    approved("GET", f"{path}?ids={numbers['Leo']}&ids={numbers['Leo']}", code=400)
    approved("GET", f"{path}?ids={numbers['Leo']}&ids=9999", code=404)
    people[0]("GET", f"{path}?ids=1&ids=2", code=403)


def age(user, days):
    moment = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE company_applications SET created_at = ? WHERE user_id = ?"), (moment, user))


def test_reviews_are_written_after_the_recruitment(approved, offer, people):  # noqa: F811
    boss = approved.user["id"]
    path = f"/me/reviews/{boss}"
    awa, leo, zoe = people
    awa("PUT", path, NOTES, code=403)  # never applied
    apply(awa, offer)
    [mine] = awa("GET", "/company-applications")["applications"]
    assert (mine["can_review"], mine["review"]) == (False, None)
    awa("PUT", path, NOTES, code=403)  # sent today: nothing to say yet

    age(awa.user["id"], 22)  # three weeks of silence
    assert awa("GET", "/company-applications")["applications"][0]["can_review"]
    awa("PUT", path, {**NOTES, "speed": 6}, code=422)
    [mine] = awa("PUT", path, {**NOTES, "comment": " Offre claire. "})["applications"]
    assert (mine["review"]["comment"], mine["review"]["speed"]) == ("Offre claire.", 2)

    apply(leo, offer)
    approved("PATCH", f"/company/applications/{ids(approved, offer)['Leo']}", {"status": "rejected"})
    leo("PUT", path, {**NOTES, "comment": "Réponse rapide."})
    # Two reviews: the company cannot even know that there are any.
    for read in (approved("GET", "/company/reviews"), awa("GET", f"/companies/{boss}/reviews")):
        assert (read["count"], read["average"], read["reviews"]) == (0, None, [])

    apply(zoe, offer)
    age(zoe.user["id"], 30)
    zoe("PUT", path, {"clarity": 5, "speed": 5, "respect": 5})
    shown = approved("GET", "/company/reviews")
    assert (shown["count"], shown["notes"]["speed"]) == (3, 3.0)
    assert [one["comment"] for one in shown["reviews"]] == ["Réponse rapide.", "Offre claire."]
    assert set(shown["reviews"][0]) == {"id", "average", "comment", "reply", "month"}

    review = shown["reviews"][1]["id"]
    approved("PUT", f"/company/reviews/{review}/reply", {"reply": "Merci, nous répondrons plus vite."})
    assert awa("GET", "/company-applications")["applications"][0]["review"]["reply"].startswith("Merci")
    awa("PUT", path, {**NOTES, "comment": "Autre avis."})  # the answer was to another text
    assert awa("GET", "/company-applications")["applications"][0]["review"]["reply"] == ""
    approved("PUT", "/company/reviews/9999/reply", {"reply": "x"}, code=404)
    awa("PUT", f"/company/reviews/{review}/reply", {"reply": "x"}, code=403)

    assert export_user_data(awa.user)["recruitment_reviews"][0]["comment"] == "Autre avis."
    awa("DELETE", path)
    assert approved("GET", "/company/reviews")["count"] == 0


def test_a_withdrawn_application_leaves_the_review_to_its_author(approved, offer, people):  # noqa: F811
    awa = people[0]
    apply(awa, offer)
    age(awa.user["id"], 30)
    awa("PUT", f"/me/reviews/{approved.user['id']}", NOTES)
    with connect() as conn:
        conn.execute("DELETE FROM company_applications")
    answer = awa("GET", "/company-applications")
    assert answer["applications"] == [] and answer["other_reviews"][0]["company_id"] == approved.user["id"]
    assert awa("DELETE", f"/me/reviews/{approved.user['id']}")["other_reviews"] == []


def test_a_reported_review_is_taken_down(client, admin, approved, offer, people, monkeypatch):  # noqa: F811
    from services import reports

    monkeypatch.setattr(reports, "_mail", lambda *_: None)
    boss = approved.user["id"]
    for one in people:
        apply(one, offer)
        age(one.user["id"], 30)
        one("PUT", f"/me/reviews/{boss}", {**NOTES, "comment": f"Avis de {one.user['full_name']}"})
    review = approved("GET", "/company/reviews")["reviews"][0]["id"]
    answer = client.post("/reports", json={**REPORT, "target_id": str(review)})
    assert answer.status_code == 200, answer.text
    assert client.post("/reports", json={**REPORT, "target_id": "9999"}).status_code == 404
    [report] = [one for one in admin("GET", "/api/admin/reports")["reports"] if one["kind"] == "review"]
    assert recruitment_reviews.set_removed(review, True)
    assert report["target_id"] == str(review)
    assert client.get(f"/companies/{boss}/reviews").json()["count"] == 0  # two are left
    zoe = people[2]
    zoe("PUT", f"/me/reviews/{boss}", NOTES, code=403)  # never written again
    zoe("DELETE", f"/me/reviews/{boss}")
    assert zoe("GET", "/company-applications")["applications"][0]["review"]["removed"]


def test_old_reviews_are_deleted(approved, offer, people):  # noqa: F811
    apply(people[0], offer)
    age(people[0].user["id"], 30)
    people[0]("PUT", f"/me/reviews/{approved.user['id']}", NOTES)
    purge_old_data(now=datetime.now(timezone.utc) + timedelta(days=300))
    assert recruitment_reviews.reviews_of(people[0].user["id"])
    purge_old_data(now=datetime.now(timezone.utc) + timedelta(days=1200))
    assert not recruitment_reviews.reviews_of(people[0].user["id"])
