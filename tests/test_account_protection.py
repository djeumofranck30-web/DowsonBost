"""New accounts prove their address, refused logins are limited, resets need the token."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.main import app

ACCOUNT = {
    "full_name": "Jane Doe",
    "email": "jane@example.com",
    "password": "Secret123!",
    "target_job_title": "Developer",
    "admin_regions": ["Île-de-France"],
    "selected_departments": [{"code": "75", "name": "Paris", "region": "Île-de-France"}],
    "selected_cities": ["Paris"],
}


@pytest.fixture()
def client(sqlite_db):
    return TestClient(app, client=("172.18.0.5", 50000))  # Caddy, on the Docker network


@pytest.fixture()
def codes(monkeypatch):
    """E-mail service on; the codes it would send, per kind."""
    sent: list[tuple[str, str]] = []

    def record(email, code, *, locale=None):
        sent.append((email, code))
        return True, "ok"

    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr("email_service.send_email_confirmation_code", record)
    monkeypatch.setattr("email_service.send_password_reset_code_email", record)
    return sent


def _login(client, password="Secret123!", ip="203.0.113.1", email="jane@example.com", **body):
    return client.post(
        "/auth/login",
        json={"email": email, "password": password, **body},
        headers={"X-Forwarded-For": ip},
    )


def _register(client, **changes):
    response = client.post("/auth/register", json={**ACCOUNT, **changes})
    assert response.status_code == 200, response.text


def test_new_account_opens_only_with_the_emailed_code(client, codes):
    _register(client)
    refused = _login(client)
    assert refused.status_code == 403
    assert "jane@example.com" in refused.json()["detail"]
    assert "access_token" not in refused.json()
    assert _login(client, code="ZZZZZZZZ").status_code == 403

    assert _login(client, code=codes[0][1]).status_code == 200
    assert _login(client).status_code == 200  # asked once only
    assert len(codes) == 1


def test_wrong_password_never_sends_a_code(client, codes):
    _register(client)
    assert _login(client, password="nope").status_code == 401
    assert codes == []


def test_expired_code_is_refused_and_a_new_one_works(client, codes):
    from database import connect

    _register(client)
    _login(client)
    with connect() as conn:
        conn.execute("UPDATE users SET confirm_expires_at = '2020-01-01T00:00:00+00:00'")
    assert _login(client, code=codes[0][1]).status_code == 403
    _login(client)
    assert len(codes) == 2
    assert _login(client, code=codes[1][1]).status_code == 200


def test_an_unconfirmed_address_can_be_registered_by_its_owner(client, codes):
    _register(client, password="Squatter1!")
    _login(client, password="Squatter1!")
    _register(client)
    assert _login(client, password="Squatter1!", code=codes[0][1]).status_code == 401
    _login(client)
    assert _login(client, code=codes[-1][1]).status_code == 200
    # A confirmed account cannot be replaced, and its password stays.
    _register(client, password="Squatter1!")
    assert _login(client).status_code == 200


def test_account_opens_directly_without_email_service(client, monkeypatch):
    monkeypatch.setattr("email_service.email_configured", lambda: False)
    _register(client)
    assert _login(client).status_code == 200


def test_existing_accounts_stay_open_after_the_update(client, codes):
    import auth
    from database import connect

    _register(client)
    with connect() as conn:
        for column in ("email_verified", "confirm_code_hash", "confirm_expires_at", "confirm_sent_at", "confirm_attempts"):
            conn.execute(f"ALTER TABLE users DROP COLUMN {column}")
    auth._db_initialized_for = None
    auth.init_db()
    assert _login(client).status_code == 200


def test_reset_needs_the_token_and_not_the_account_number(client, codes):
    _register(client)
    client.post("/auth/password-reset/code", json={"email": "jane@example.com", "full_name": "Jane Doe"})
    body = {"email": "jane@example.com", "code": codes[-1][1]}
    verified = client.post("/auth/password-reset/verify", json=body).json()
    assert "user_id" not in verified
    # A code is exchanged once.
    assert client.post("/auth/password-reset/verify", json=body).status_code == 400

    stolen = {"user_id": 1, "new_password": "Pirate12345"}
    assert client.post("/auth/password-reset/complete", json=stolen).status_code == 404
    guess = {"token": "00000001", "new_password": "Pirate12345"}
    assert client.post("/auth/password-reset/confirm", json=guess).status_code == 400

    mine = {"token": verified["reset_token"], "new_password": "NewSecret456!"}
    assert client.post("/auth/password-reset/confirm", json=mine).status_code == 200
    assert client.post("/auth/password-reset/confirm", json=mine).status_code == 400
    # Receiving the reset code proves the address too.
    assert _login(client, password="NewSecret456!").status_code == 200


def test_refused_logins_are_limited(client):
    _register(client)
    assert [_login(client, password="x").status_code for _ in range(6)] == [401] * 5 + [429]
    assert _login(client).status_code == 429  # even with the right password
    assert "15 min" in _login(client).json()["detail"]
    # The owner, elsewhere, is not locked out by the attacker.
    assert _login(client, ip="203.0.113.2").status_code == 200


def test_a_good_login_clears_the_failures(client):
    _register(client)
    for _ in range(3):
        for _ in range(4):
            _login(client, password="x")
        assert _login(client).status_code == 200


def test_one_place_cannot_try_many_accounts(client):
    codes = [_login(client, email=f"user{i}@example.com").status_code for i in range(51)]
    assert codes == [401] * 50 + [429]


def test_guesses_from_many_places_are_counted_together(client):
    _register(client)
    assert _login(client, ip="198.51.100.7").status_code == 200
    codes = [_login(client, password="x", ip=f"203.0.113.{i}").status_code for i in range(31)]
    assert codes == [401] * 30 + [429]
    # The owner still signs in where they usually do, another account everywhere.
    assert _login(client, ip="198.51.100.7").status_code == 200
    assert _login(client, ip="203.0.113.99").status_code == 429
    assert _login(client, ip="203.0.113.99", email="other@example.com").status_code == 401


def test_nobody_learns_who_is_registered(client, codes):
    _register(client)
    refused = [_login(client, password="x", email=email).json() for email in ("jane@example.com", "nobody@example.com")]
    assert refused[0] == refused[1]
    for path, bodies in (
        ("code", [{"full_name": "Jane Doe"}, {"full_name": "Wrong Name"}, {"full_name": "Jane Doe", "email": "no@example.com"}]),
        ("request", [{}, {"email": "no@example.com"}]),
    ):
        answers = [client.post(f"/auth/password-reset/{path}", json={"email": "jane@example.com", **body}) for body in bodies]
        assert {(answer.status_code, answer.text) for answer in answers} == {(200, answers[0].text)}
    assert [email for email, _ in codes] == ["jane@example.com"]


def test_limit_ends_after_the_window(client, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("api.throttle.time.monotonic", lambda: now[0])
    for _ in range(6):
        response = _login(client, password="x")
    assert response.status_code == 429
    now[0] += 901
    assert _login(client, password="x").status_code == 401


def test_admin_login_is_limited(client, monkeypatch):
    monkeypatch.setattr("config.get_admin_accounts", lambda: [("boss@example.com", "Right-Password-1")])
    body = {"email": "boss@example.com", "password": "x"}
    assert [client.post("/api/admin/login", json=body).status_code for _ in range(6)] == [401] * 5 + [429]


def test_forged_forwarded_header_is_ignored():
    from types import SimpleNamespace

    from api.throttle import client_ip

    def ip(peer, forwarded):
        return client_ip(SimpleNamespace(client=SimpleNamespace(host=peer), headers={"x-forwarded-for": forwarded}))

    assert ip("172.18.0.5", "1.2.3.4, 203.0.113.9") == "203.0.113.9"
    assert ip("8.8.8.8", "1.2.3.4") == "8.8.8.8"


def _profile(client, token):
    return client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code


def test_a_new_password_closes_the_other_sessions(client):
    _register(client)
    here, elsewhere = (_login(client).json()["access_token"] for _ in range(2))
    headers = {"Authorization": f"Bearer {here}"}
    change = {"current_password": "Secret123!", "new_password": "Another456!"}

    refused = client.post("/users/me/password", headers=headers, json={**change, "current_password": "nope"})
    assert refused.status_code == 400
    assert _profile(client, elsewhere) == 200

    renewed = client.post("/users/me/password", headers=headers, json=change).json()["access_token"]
    assert [_profile(client, token) for token in (elsewhere, here, renewed)] == [401, 401, 200]
    answer = _login(client, password="Another456!").json()
    assert _profile(client, answer["access_token"]) == 200
    assert "password_mark" not in answer["user"]


def test_a_forgotten_password_closes_every_session(client, codes):
    _register(client)
    _login(client)  # sends the confirmation code
    token = _login(client, code=codes[0][1]).json()["access_token"]
    person = {"email": "jane@example.com", "full_name": "Jane Doe"}
    assert client.post("/auth/password-reset/code", json=person).status_code == 200
    proof = client.post("/auth/password-reset/verify", json={**person, "code": codes[-1][1]}).json()
    assert _profile(client, token) == 200
    body = {"token": proof["reset_token"], "new_password": "Another456!"}
    assert client.post("/auth/password-reset/confirm", json=body).status_code == 200
    assert _profile(client, token) == 401


def test_a_password_longer_than_bcrypt_reads(client):
    """bcrypt reads 72 bytes and raises an error above."""
    long = "Une très longue phrase secrète, facile à retenir mais bien au-delà de soixante-douze octets"
    _register(client, password=long)
    token = _login(client, password=long).json()["access_token"]
    assert _login(client, password="x" * 200).status_code == 401
    change = {"current_password": long, "new_password": f"{long} !"}
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/users/me/password", headers=headers, json=change).status_code == 200


def test_an_open_session_cannot_guess_the_password(client):
    _register(client)
    headers = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    wrong = {"current_password": "nope", "new_password": "Another456!"}
    answers = [client.post("/users/me/password", headers=headers, json=wrong).status_code for _ in range(6)]
    assert answers == [400] * 5 + [429]


def test_admin_session_ends_with_the_password_or_the_address(client, monkeypatch):
    def admins(*accounts):
        monkeypatch.setattr("config.get_admin_accounts", lambda: list(accounts))

    def overview(token):
        return client.get("/api/admin/overview", headers={"Authorization": f"Bearer {token}"}).status_code

    admins(("boss@example.com", "Right-Password-1"))
    body = {"email": "boss@example.com", "password": "Right-Password-1"}
    token = client.post("/api/admin/login", json=body).json()["access_token"]
    assert overview(token) == 200
    admins(("boss@example.com", "New-Password-2"))
    assert overview(token) == 401
    admins(("other@example.com", "Right-Password-1"))
    assert overview(token) == 401


def test_a_value_the_database_refuses_is_not_a_crash(client, monkeypatch):
    from psycopg import DataError

    def refuse(*_args, **_kwargs):
        raise DataError("PostgreSQL text fields cannot contain NUL (0x00) bytes")

    monkeypatch.setattr("api.main.register_user", refuse)
    response = client.post("/auth/register", json={**ACCOUNT, "full_name": "Jane\x00Doe"})
    assert response.status_code == 400
    assert "Vérifiez-la" in response.json()["detail"]
