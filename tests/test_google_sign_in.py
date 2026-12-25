"""« Continuer avec Google » : sign-in, sign-up and link to an existing account."""

from __future__ import annotations

import time
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest

from auth import get_user_by_email
from tests.test_company_api import CANDIDATE, COMPANY, client  # noqa: F401

PROFILE = {key: value for key, value in CANDIDATE.items() if key not in ("email", "password")}


@pytest.fixture()
def google(client, monkeypatch):  # noqa: F811
    """Plays Google and the browser. ``claims`` is what Google says about the person."""
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-1")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "hush")
    monkeypatch.setenv("APP_BASE_URL", "https://dowsonbost.example")

    class Google:
        claims = {"sub": "42", "email": "Jeanne@gmail.com", "email_verified": True, "name": "Jeanne Martin"}
        changes: dict = {}
        sent: dict = {}

        def leave(self):
            answer = client.post("/auth/google/start").json()
            return {k: v[0] for k, v in parse_qs(urlsplit(answer["url"]).query).items()}, answer["trip"]

        def sign_in(self, code=200, state=None, **claims):
            query, trip = self.leave()
            self.changes = {"nonce": query["nonce"], **claims}
            response = client.post(
                "/auth/google/return", json={"code": "abc", "state": state or query["state"], "trip": trip}
            )
            assert response.status_code == code, response.text
            return response.json()

        def sign_up(self, code=200, **claims):
            ticket = self.sign_in(**claims)["ticket"]
            response = client.post("/auth/google/register", json={**PROFILE, "ticket": ticket})
            assert response.status_code == code, response.text
            return response.json()

    fake = Google()

    def post(url, data, timeout):
        fake.sent = {"url": url, **data}
        claims = {
            "iss": "https://accounts.google.com", "aud": "client-1", "exp": int(time.time()) + 3600,
            **fake.claims, **fake.changes,
        }

        class Response:
            ok, status_code = True, 200

            @staticmethod
            def json():
                return {"id_token": jwt.encode(claims, "k" * 32, algorithm="HS256")}

        return Response()

    monkeypatch.setattr("services.google_sign_in.requests.post", post)
    return fake


def _me(client, answer):  # noqa: F811
    return client.get("/users/me", headers={"Authorization": f"Bearer {answer['access_token']}"}).json()


def test_hidden_until_configured(client):  # noqa: F811
    assert client.get("/meta/sign-in").json() == {"google": False}
    assert client.post("/auth/google/start").status_code == 404


def test_goes_to_google_and_comes_back_to_the_site(client, google):  # noqa: F811
    assert client.get("/meta/sign-in").json() == {"google": True}
    query, _trip = google.leave()
    assert query["redirect_uri"] == "https://dowsonbost.example/connexion/google"
    assert query["scope"] == "openid email profile"
    google.sign_in()
    assert google.sent["client_secret"] == "hush" and google.sent["redirect_uri"] == query["redirect_uri"]


def test_new_candidate_signs_up_then_signs_in(client, google, monkeypatch):  # noqa: F811
    monkeypatch.setattr("email_service.email_configured", lambda: True)  # Google proved the address: no code
    first = google.sign_in()
    assert (first["status"], first["email"], first["full_name"]) == ("sign_up", "jeanne@gmail.com", "Jeanne Martin")
    assert get_user_by_email("jeanne@gmail.com") is None

    me = _me(client, google.sign_up())
    assert (me["email"], me["has_password"], me["google_linked"]) == ("jeanne@gmail.com", False, True)
    # Recognised by the Google number, even after a change of address.
    again = google.sign_in(email="other@gmail.com")
    assert again["status"] == "signed_in" and again["user"]["id"] == me["id"]


def test_account_without_password_refuses_every_password(client, google):  # noqa: F811
    google.sign_up()
    for password in ("x", "Secret123!"):
        answer = client.post("/auth/login", json={"email": "jeanne@gmail.com", "password": password})
        assert answer.status_code == 401 and "Google" in answer.json()["detail"]


def test_existing_gmail_account_is_linked_and_keeps_its_password(client, google):  # noqa: F811
    client.post("/auth/register", json={**CANDIDATE, "email": "jeanne@gmail.com"})
    assert google.sign_in()["status"] == "signed_in"
    login = client.post("/auth/login", json={"email": "jeanne@gmail.com", "password": CANDIDATE["password"]})
    assert login.status_code == 200 and login.json()["user"]["google_linked"] is True


def test_address_hosted_elsewhere_is_linked_with_the_password(client, google):  # noqa: F811
    client.post("/auth/register", json=CANDIDATE)
    answer = google.sign_in(email=CANDIDATE["email"])
    assert answer["status"] == "password" and "access_token" not in answer
    body = {"ticket": answer["ticket"], "password": "nope"}
    assert client.post("/auth/google/link", json=body).status_code == 401
    linked = client.post("/auth/google/link", json={**body, "password": CANDIDATE["password"]})
    assert linked.json()["user"]["google_linked"] is True
    assert google.sign_in(email=CANDIDATE["email"])["status"] == "signed_in"


def test_another_google_account_with_the_same_address_needs_the_password(client, google):  # noqa: F811
    client.post("/auth/register", json={**CANDIDATE, "email": "jeanne@gmail.com"})
    google.sign_in()
    assert google.sign_in(sub="43")["status"] == "password"


def test_squatted_address_goes_to_its_owner(client, google, monkeypatch):  # noqa: F811
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr("email_service.send_email_confirmation_code", lambda *a, **k: (True, ""))
    client.post("/auth/register", json={**CANDIDATE, "email": "jeanne@gmail.com", "password": "Squatter1!"})
    google.sign_up()
    refused = client.post("/auth/login", json={"email": "jeanne@gmail.com", "password": "Squatter1!"})
    assert refused.status_code == 401


def test_company_keeps_its_password(client, google):  # noqa: F811
    client.post("/auth/register-company", json={**COMPANY, "email": "jeanne@gmail.com"})
    google.sign_in(code=409)


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "someone-else"},
        {"iss": "https://evil.example"},
        {"exp": 1},
        {"nonce": "other"},
        {"email_verified": False},
        {"sub": ""},
    ],
)
def test_doubtful_identity_is_refused(google, claims):
    google.sign_in(code=502, **claims)


def test_trip_started_elsewhere_is_refused(google):
    google.sign_in(code=400, state="someone-else")


def test_tickets_never_open_a_session(client, google):  # noqa: F811
    _query, trip = google.leave()
    ticket = google.sign_in()["ticket"]
    for token in (trip, ticket):
        assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    # Nor does the ticket of one step replace the other.
    assert client.post("/auth/google/register", json={**PROFILE, "ticket": trip}).status_code == 400


def test_google_unreachable(google, monkeypatch):
    import requests

    def down(*_args, **_kwargs):
        raise requests.ConnectionError

    monkeypatch.setattr("services.google_sign_in.requests.post", down)
    google.sign_in(code=502)
