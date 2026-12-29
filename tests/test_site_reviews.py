"""What people say about DowsonBost: private at first, then online, with the rules of the French consumer code."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from database import adapt_sql, connect
from services import admin_team, minors, site_reviews
from services.data_retention import purge_old_data
from services.gdpr_export import export_user_data
from tests.test_company_api import OFFER, admin, approved, client, company  # noqa: F401 - fixtures
from tests.test_compare_and_reviews import apply, person

REASONING = {
    "kind": "site_review", "measure": "site_review", "ground": "rules", "basis": "Données personnelles",
    "explanation": "Votre commentaire donne le nom d'une autre personne.",
}
REPORT = {
    "kind": "site_review", "reason": "privacy", "details": "Ce commentaire donne mon nom.", "good_faith": True,
    "name": "Paul Roy", "email": "paul@example.com",
}


def born(session, day):
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE users SET birth_date = ? WHERE id = ?"), (day, session.user["id"]))


@pytest.fixture()
def people(client, approved):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "min_score": 0})["id"]
    found = [person(client, name, ["Python"]) for name in ("Awa", "Leo", "Zoe")]
    for one in found:
        born(one, "1995-04-12")
        apply(one, offer)
    return found


def public(client, page=0):  # noqa: F811
    return client.get(f"/site-reviews?page={page}").json()


def by_name(admin):  # noqa: F811
    return {one["name"]: one for one in admin("GET", "/api/admin/site-reviews")["reviews"]}


def test_only_those_who_used_the_site(client, company, people):  # noqa: F811
    new = person(client, "Max", ["Python"])
    assert not new("GET", "/me/site-review")["can_review"]
    new("PUT", "/me/site-review", {"note": 5}, code=403)
    awa = people[0]
    assert awa("GET", "/me/site-review") == {"review": None, "can_review": True, "comment_private": False}
    for note in (0, 6):
        awa("PUT", "/me/site-review", {"note": note}, code=422)
    assert client.put("/me/site-review", json={"note": 5}).status_code == 401
    assert company("GET", "/me/site-review")["can_review"]  # it published an offer


def test_private_then_online(client, admin, people):  # noqa: F811
    awa, leo, zoe = people
    awa("PUT", "/me/site-review", {"note": 5, "comment": " Très clair. "})
    leo("PUT", "/me/site-review", {"note": 1, "comment": "Trop lent."})
    assert zoe("PUT", "/me/site-review", {"note": 3})["review"]["status"] == "accepted"  # nothing to read
    assert (public(client)["online"], public(client)["count"], public(client)["reviews"]) == (False, 0, [])

    seen = by_name(admin)
    assert (seen["Awa"]["comment"], seen["Awa"]["status"]) == ("Très clair.", "waiting")
    admin("POST", f"/api/admin/site-reviews/{seen['Awa']['id']}/accept")
    admin("POST", f"/api/admin/site-reviews/{seen['Awa']['id']}/accept", code=409)
    assert public(client)["reviews"] == []

    assert admin("PUT", "/api/admin/site-reviews/online", {"online": True})["online_since"]
    shown = public(client)
    assert (shown["count"], shown["average"], [one["comment"] for one in shown["reviews"]]) == (2, 4.0, ["Très clair."])
    admin("POST", f"/api/admin/site-reviews/{seen['Leo']['id']}/accept")  # a bad note shows like the others
    shown = public(client)
    assert (shown["count"], shown["average"], shown["more"]) == (3, 3.0, False)
    assert [one["note"] for one in shown["reviews"]] == [1, 5]  # the latest first
    assert set(shown["reviews"][0]) == {
        "id", "note", "comment", "locale", "kind", "used", "published_at", "changed_at"}  # nobody is named

    # A changed comment is read again, a changed note is not.
    assert awa("PUT", "/me/site-review", {"note": 4, "comment": "Très clair."})["review"]["status"] == "accepted"
    assert awa("PUT", "/me/site-review", {"note": 4, "comment": "Autre texte."})["review"]["status"] == "waiting"
    assert [one["comment"] for one in public(client)["reviews"]] == ["Trop lent."]
    leo("DELETE", "/me/site-review")
    assert public(client)["count"] == 1
    admin("PUT", "/api/admin/site-reviews/online", {"online": False})
    assert public(client)["count"] == 0


def test_the_date_shown_is_the_one_of_the_publication(client, admin, people):  # noqa: F811
    people[0]("PUT", "/me/site-review", {"note": 4, "comment": "Bien."})
    admin("POST", f"/api/admin/site-reviews/{by_name(admin)['Awa']['id']}/accept")
    with connect() as conn:
        conn.execute("UPDATE site_reviews SET created_at = '2026-01-05T10:00:00+00:00', accepted_at = '2026-01-06T10:00:00+00:00'")
    since = admin("PUT", "/api/admin/site-reviews/online", {"online": True})["online_since"]
    assert public(client)["reviews"][0]["published_at"] == since
    assert admin("PUT", "/api/admin/site-reviews/online", {"online": True})["online_since"] == since


def test_the_comment_of_a_minor_stays_private(client, admin, people):  # noqa: F811
    awa, leo, _ = people
    today = minors._today()
    born(awa, today.replace(year=today.year - 17, day=1).isoformat())
    born(leo, "")  # age never said
    for one in (awa, leo):
        assert one("GET", "/me/site-review")["comment_private"]
        one("PUT", "/me/site-review", {"note": 4, "comment": "Je suis au lycée Ampère."})
    admin("PUT", "/api/admin/site-reviews/online", {"online": True})
    shown = public(client)
    assert (shown["count"], shown["average"], shown["reviews"]) == (2, 4.0, [])
    assert by_name(admin)["Awa"]["private"]
    # Even once grown up, until the person writes it again.
    born(awa, "1995-04-12")
    assert public(client)["reviews"] == []


def test_refused_with_a_reason_then_put_back(client, admin, people):  # noqa: F811
    awa, leo, _ = people
    awa("PUT", "/me/site-review", {"note": 2, "comment": "Merci à Paul Roy."})
    review = str(by_name(admin)["Awa"]["id"])
    leo("POST", "/reports", {**REPORT, "target_id": review}, code=404)  # not online: he cannot know of it
    admin("POST", "/api/admin/restrictions", {**REASONING, "target_id": review, "explanation": ""}, code=400)
    answer = admin("POST", "/api/admin/restrictions", {**REASONING, "target_id": review})
    assert awa("GET", "/me/site-review")["review"]["status"] == "refused"
    [told] = awa("GET", "/api/support/messages")["messages"]
    assert REASONING["explanation"] in told["body"]
    # The same text stays refused.
    assert awa("PUT", "/me/site-review", {"note": 3, "comment": "Merci à Paul Roy."})["review"]["status"] == "refused"

    admin("POST", f"/api/admin/reports/{answer['reports'][0]['id']}/restore")
    admin("PUT", "/api/admin/site-reviews/online", {"online": True})
    assert public(client)["reviews"][0]["comment"] == "Merci à Paul Roy."
    assert client.post("/reports", json={**REPORT, "target_id": review}).status_code == 200


def test_pages_blocked_accounts_and_roles(client, admin, people, monkeypatch):  # noqa: F811
    monkeypatch.setattr(site_reviews, "PER_PAGE", 2)
    for one in people:
        one("PUT", "/me/site-review", {"note": 5, "comment": f"Avis de {one.user['id']}"})
    for one in by_name(admin).values():
        admin("POST", f"/api/admin/site-reviews/{one['id']}/accept")
    admin("PUT", "/api/admin/site-reviews/online", {"online": True})
    first, second = public(client), public(client, 1)
    assert (len(first["reviews"]), first["more"], len(second["reviews"]), second["more"]) == (2, True, 1, False)
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE users SET blocked_at = '2026-01-01' WHERE id = ?"), (people[0].user["id"],))
    assert public(client)["count"] == 2

    allowed = admin_team.allowed
    assert allowed("moderation", "POST", "/site-reviews/3/accept") and allowed("manager", "PUT", "/site-reviews/online")
    assert not allowed("moderation", "PUT", "/site-reviews/online") and not allowed("support", "GET", "/site-reviews")


def test_kept_two_years_and_in_the_copy_of_the_data(people):
    awa, leo, _ = people
    for one in (awa, leo):
        one("PUT", "/me/site-review", {"note": 4, "comment": "Utile."})
    assert export_user_data(awa.user)["site_review"]["comment"] == "Utile."
    old = (datetime.now(timezone.utc) - timedelta(days=800)).isoformat()
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE site_reviews SET updated_at = ? WHERE user_id = ?"), (old, awa.user["id"]))
    purge_old_data()
    assert site_reviews.review_of(awa.user["id"]) is None and site_reviews.review_of(leo.user["id"])
