"""Companies and schools that recommend the site: the link, those that came, and what each one sees."""

from __future__ import annotations

import pytest

from database import connect
from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE,
    COMPANY,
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
    import services.recommendations as recommendations

    sent: list[tuple[int, str, str]] = []
    monkeypatch.setattr(recommendations, "notify", lambda user_id, kind, path, **values: sent.append((user_id, kind, values["company"])))
    return sent


def test_a_company_brings_a_school(client, admin, approved, mails):  # noqa: F811
    home = approved("GET", "/recommendations")
    assert (home["name"], home["kind"], home["recommended"]) == ("Acme", "company", [])
    assert approved("GET", "/recommendations")["code"] == home["code"]  # the link does not change
    assert client.post("/auth/recommendation", json={"code": home["code"]}).json() == {"name": "Acme", "kind": "company"}

    assert client.post("/auth/register-school", json={**SCHOOL, "recommended_by": home["code"]}).status_code == 200
    school = Session(client, SCHOOL["email"])
    (came,) = approved("GET", "/recommendations")["recommended"]
    assert (came["name"], came["kind"], came["approved"]) == (SCHOOL["name"], "school", False)
    assert set(came) == {"name", "kind", "approved", "created_at"}
    assert admin("GET", "/api/admin/overview")["recommenders"] == {str(school.user["id"]): "Acme"}
    assert school("GET", "/recommendations")["code"] == ""  # not approved yet

    # Thanked once, even when the account is suspended then opened again.
    for status in ("approved", "refused", "approved"):
        admin("POST", f"/api/admin/schools/{school.user['id']}/status", {"status": status})
    assert mails == [(approved.user["id"], "recommended", SCHOOL["name"])]
    assert approved("GET", "/recommendations")["recommended"][0]["approved"]
    assert school("GET", "/recommendations")["code"] not in ("", home["code"])


def test_a_dead_link_never_prevents_a_sign_up(client, admin, approved, mails):  # noqa: F811
    code = approved("GET", "/recommendations")["code"]
    admin("POST", f"/api/admin/companies/{approved.user['id']}/status", {"status": "refused"})
    assert client.post("/auth/recommendation", json={"code": code}).status_code == 404
    for email, link in (("a@b.fr", code), ("c@d.fr", "unknown")):
        assert client.post("/auth/register-company", json={**COMPANY, "email": email, "recommended_by": link}).status_code == 200
    assert approved("GET", "/recommendations") == {"name": "Acme", "kind": "company", "code": "", "recommended": []}


def test_only_for_companies_and_schools(candidate):  # noqa: F811
    candidate("GET", "/recommendations", code=403)


@pytest.mark.parametrize("leaving", ["recommender", "newcomer"])
def test_nothing_stays_after_an_account_is_deleted(client, approved, leaving):  # noqa: F811
    from persistence import delete_all_user_data

    code = approved("GET", "/recommendations")["code"]
    client.post("/auth/register-company", json={**COMPANY, "email": "new@b.fr", "name": "Beta", "recommended_by": code})
    newcomer = Session(client, "new@b.fr")
    gone = approved if leaving == "recommender" else newcomer
    with connect() as conn:
        delete_all_user_data(conn, int(gone.user["id"]), gone.user["email"])
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM recommendations").fetchone()["n"] == 0


def test_the_copy_of_the_data_says_it(client, approved):  # noqa: F811
    from services.recommendations import recommendation_data

    code = approved("GET", "/recommendations")["code"]
    client.post("/auth/register-company", json={**COMPANY, "email": "new@b.fr", "name": "Beta", "recommended_by": code})
    assert recommendation_data(Session(client, "new@b.fr").user["id"])["recommended_by"] == "Acme"
    assert recommendation_data(approved.user["id"])["recommended"][0]["name"] == "Beta"
