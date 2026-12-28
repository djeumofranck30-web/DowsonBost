"""Candidates who invite their friends: the link, those that came, and what each one sees."""

from __future__ import annotations

from database import adapt_sql, connect
from tests.test_company_api import CANDIDATE, Session, candidate, client  # noqa: F401 - fixtures


def _friend(client, email: str, code: str, status: int = 200) -> None:  # noqa: F811
    person = {**CANDIDATE, "email": email, "full_name": "Paul Durand", "invited_by": code}
    assert client.post("/auth/register", json=person).status_code == status


def test_a_friend_comes(client, candidate):  # noqa: F811
    home = candidate("GET", "/me/referrals")
    assert (home["count"], home["news"], home["friends"]) == (0, 0, [])
    assert candidate("GET", "/me/referrals")["code"] == home["code"]  # the link does not change
    assert client.post("/auth/referral", json={"code": home["code"]}).json() == {"name": "Jeanne"}

    _friend(client, "paul@example.com", home["code"])
    home = candidate("GET", "/me/referrals")
    assert (home["count"], home["news"]) == (1, 1)
    (friend,) = home["friends"]
    assert set(friend) == {"name", "confirmed", "created_at"}
    assert (friend["name"], friend["confirmed"]) == ("Paul", True)
    candidate("PUT", "/me/referrals/seen", {"count": 1})
    assert candidate("GET", "/me/referrals")["news"] == 0

    # Someone who already has an account is not a new friend.
    friend = Session(client, "paul@example.com")
    _friend(client, CANDIDATE["email"], friend("GET", "/me/referrals")["code"], status=400)
    assert friend("GET", "/me/referrals")["count"] == 0
    assert candidate("GET", "/me/referrals")["count"] == 1


def test_an_unconfirmed_address_does_not_count(client, candidate):  # noqa: F811
    code = candidate("GET", "/me/referrals")["code"]
    _friend(client, "paul@example.com", code)
    with connect() as conn:
        conn.execute("UPDATE users SET email_verified = 0 WHERE email = 'paul@example.com'")
    home = candidate("GET", "/me/referrals")
    assert (home["count"], home["friends"][0]["name"], home["friends"][0]["confirmed"]) == (0, "", False)


def test_a_wrong_link_never_prevents_a_sign_up(client, candidate):  # noqa: F811
    assert client.post("/auth/referral", json={"code": "nothing"}).status_code == 404
    _friend(client, "paul@example.com", "nothing")
    assert Session(client, "paul@example.com").user["full_name"] == "Paul Durand"


def test_copy_and_deletion(client, candidate):  # noqa: F811
    from persistence import delete_all_user_data
    from services.referrals import referral_data

    _friend(client, "paul@example.com", candidate("GET", "/me/referrals")["code"])
    friend = Session(client, "paul@example.com")
    assert referral_data(friend.user["id"])["invited_by"] == "Jeanne"
    assert referral_data(candidate.user["id"])["invited_friends"][0]["name"] == "Paul"
    delete_all_user_data(user_id=int(candidate.user["id"]), email=CANDIDATE["email"])
    with connect() as conn:
        assert conn.execute(adapt_sql("SELECT COUNT(*) AS n FROM referrals")).fetchone()["n"] == 0


def test_companies_do_not_invite(client):  # noqa: F811
    from tests.test_company_api import COMPANY

    client.post("/auth/register-company", json=COMPANY)
    Session(client, COMPANY["email"])("GET", "/me/referrals", code=403)
