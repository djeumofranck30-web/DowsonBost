"""Two-factor authentication of companies, schools and administrators."""

from __future__ import annotations

import base64
import time

import pytest

from database import connect
from services import two_factor
from tests.test_company_api import COMPANY, Session, admin, candidate, client  # noqa: F401
from tests.test_schools import SCHOOL, school  # noqa: F401

LOGIN = {"email": COMPANY["email"], "password": COMPANY["password"]}
BOSS = {"email": "boss@example.com", "password": "AdminPass123!"}


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "x" * 40)


@pytest.fixture()
def clock(monkeypatch):
    """Time moves only when a test says so."""
    now = [time.time()]
    monkeypatch.setattr("services.two_factor.time.time", lambda: now[0])

    def forward(seconds: int) -> None:
        now[0] += seconds

    forward.now = now
    return forward


@pytest.fixture()
def company(client):  # noqa: F811
    assert client.post("/auth/register-company", json=COMPANY).status_code == 200
    return Session(client, COMPANY["email"])


def _phone(secret: str, clock) -> str:
    return two_factor.totp(base64.b32decode(secret), int(clock.now[0]) // 30)


def _turn_on(session, clock, prefix="/me/two-factor", password="Secret123!"):
    setup = session("POST", f"{prefix}/setup", {"password": password})
    done = session("POST", f"{prefix}/enable", {"code": _phone(setup["secret"], clock)})
    session.headers = {"Authorization": f"Bearer {done['access_token']}"}
    clock(30)
    return setup["secret"], done["recovery_codes"]


@pytest.mark.parametrize("moment, code", [(59, "287082"), (1111111109, "081804"), (20000000000, "353130")])
def test_codes_match_the_standard(moment, code):
    """Test vectors of RFC 6238, last six digits."""
    assert two_factor.totp(b"12345678901234567890", moment // 30) == code


def test_company_signs_in_with_password_and_code(client, company, clock):  # noqa: F811
    old_session = dict(company.headers)
    phone, _codes = _turn_on(company, clock)
    assert company("GET", "/users/me")["two_factor"] is True
    # A session opened with the password alone, by a thief for example, is closed.
    assert client.get("/users/me", headers=old_session).status_code == 401

    asked = client.post("/auth/login", json=LOGIN)
    assert asked.status_code == 428 and "access_token" not in asked.json()
    assert client.post("/auth/login", json={**LOGIN, "otp": "000000"}).status_code == 401
    # Nothing about the second step is said without the right password.
    assert client.post("/auth/login", json={**LOGIN, "password": "nope"}).status_code == 401

    code = _phone(phone, clock)
    opened = client.post("/auth/login", json={**LOGIN, "otp": f"{code[:3]} {code[3:]}"})
    assert opened.status_code == 200
    headers = {"Authorization": f"Bearer {opened.json()['access_token']}"}
    assert client.get("/company", headers=headers).status_code == 200
    # The same code never works twice.
    assert client.post("/auth/login", json={**LOGIN, "otp": code}).status_code == 401


def test_a_new_password_keeps_the_second_step(company, clock):
    _turn_on(company, clock)
    change = {"current_password": COMPANY["password"], "new_password": "Another456!"}
    renewed = company("POST", "/users/me/password", change)["access_token"]
    company.headers = {"Authorization": f"Bearer {renewed}"}
    assert company("GET", "/users/me")["two_factor"] is True


def test_recovery_code_works_once(client, company, clock):  # noqa: F811
    _phone_key, codes = _turn_on(company, clock)
    assert len(set(codes)) == 10
    assert client.post("/auth/login", json={**LOGIN, "otp": codes[0].lower()}).status_code == 200
    assert client.post("/auth/login", json={**LOGIN, "otp": codes[0]}).status_code == 401
    assert company("GET", "/me/two-factor") == {"enabled": True, "recovery_left": 9}


def test_guessing_is_stopped_from_any_address(client, company, clock):  # noqa: F811
    phone, codes = _turn_on(company, clock)

    def attempt(otp, number):
        from api.throttle import reset_login_attempts

        reset_login_attempts()  # as if each guess came from another address
        return client.post("/auth/login", json={**LOGIN, "otp": otp}).status_code

    assert [attempt("000000", n) for n in range(5)] == [401] * 5
    assert attempt(_phone(phone, clock), 6) == 429
    assert attempt(codes[0], 7) == 429
    clock(1801)
    assert attempt(_phone(phone, clock), 8) == 200


def test_changing_the_protection_needs_password_and_code(client, company, clock):  # noqa: F811
    company("POST", "/me/two-factor/setup", {"password": "nope"}, 400)
    phone, _codes = _turn_on(company, clock)
    company("POST", "/me/two-factor/setup", {"password": "Secret123!"}, 409)
    company("POST", "/me/two-factor/enable", {"code": _phone(phone, clock)}, 409)
    company("POST", "/me/two-factor/disable", {"password": "nope", "code": _phone(phone, clock)}, 400)
    company("POST", "/me/two-factor/disable", {"password": "Secret123!", "code": "000000"}, 400)
    company("POST", "/me/two-factor/disable", {"password": "Secret123!", "code": _phone(phone, clock)})
    assert client.post("/auth/login", json=LOGIN).status_code == 200


def test_unfinished_setup_changes_nothing(client, company, clock):  # noqa: F811
    company("POST", "/me/two-factor/setup", {"password": "Secret123!"})
    company("POST", "/me/two-factor/enable", {"code": "000000"}, 400)
    assert client.post("/auth/login", json=LOGIN).status_code == 200


def test_stored_values_do_not_give_the_key(company, clock):
    phone, codes = _turn_on(company, clock)
    with connect() as conn:
        stored = str(list(dict(conn.execute("SELECT * FROM two_factor").fetchone()).values()))
    assert phone not in stored and base64.b32decode(phone).hex() not in stored
    assert codes[0].replace("-", "") not in stored


def test_needs_a_permanent_server_key(company, monkeypatch):
    monkeypatch.setattr("services.two_factor.jwt_secret_is_permanent", lambda: False)
    company("POST", "/me/two-factor/setup", {"password": "Secret123!"}, 503)


def test_password_reset_keeps_the_second_step(client, company, clock):  # noqa: F811
    from auth import create_password_reset_token, reset_password_with_token

    _turn_on(company, clock)
    assert reset_password_with_token(create_password_reset_token(COMPANY["email"])[2], "NewSecret1!")[0]
    assert client.post("/auth/login", json={**LOGIN, "password": "NewSecret1!"}).status_code == 428


def test_admin_signs_in_with_password_and_code(client, admin, clock):  # noqa: F811
    old_session = dict(admin.headers)
    phone, _codes = _turn_on(admin, clock, "/api/admin/two-factor", BOSS["password"])
    assert admin("GET", "/api/admin/overview")
    assert client.get("/api/admin/overview", headers=old_session).status_code == 401
    assert client.post("/api/admin/login", json=BOSS).status_code == 428
    assert client.post("/api/admin/login", json={**BOSS, "otp": "000000"}).status_code == 401
    token = client.post("/api/admin/login", json={**BOSS, "otp": _phone(phone, clock)}).json()["access_token"]
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_admin_helps_a_company_that_lost_its_phone(client, company, admin, clock):  # noqa: F811
    _turn_on(company, clock)
    company_id = company.user["id"]
    assert admin("GET", "/api/admin/companies")["companies"][0]["two_factor"] == 1
    path = f"/api/admin/companies/{company_id}/two-factor/reset"
    assert admin("POST", path)["companies"][0]["two_factor"] == 0
    admin("POST", path, code=404)
    assert client.post("/auth/login", json=LOGIN).status_code == 200
    kinds = [event["title"] for event in admin("GET", "/api/admin/events")["events"]]
    assert {"Double authentification activée", "Double authentification désactivée"} <= set(kinds)


def test_script_unlocks_an_administrator(client, admin, clock, monkeypatch):  # noqa: F811
    import scripts.reset_two_factor as script

    _turn_on(admin, clock, "/api/admin/two-factor", BOSS["password"])
    monkeypatch.setattr("sys.argv", ["reset_two_factor.py", "Boss@example.com"])
    assert script.main() == 0
    assert client.post("/api/admin/login", json=BOSS).status_code == 200
    assert script.main() == 1


def test_deleting_the_account_forgets_the_key(company, clock):
    _turn_on(company, clock)
    company("DELETE", "/users/me")
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM two_factor").fetchone()["n"] == 0


def test_a_school_protects_its_account_too(client, school, admin, clock):  # noqa: F811
    _turn_on(school, clock)
    login = {"email": SCHOOL["email"], "password": SCHOOL["password"]}
    assert client.post("/auth/login", json=login).status_code == 428
    [listed] = admin("GET", "/api/admin/overview")["schools"]
    assert listed["two_factor"] == 1
    # Phone lost: only the administrator removes it.
    path = f"/api/admin/schools/{school.user['id']}/two-factor/reset"
    [listed] = admin("POST", path)["schools"]
    assert listed["two_factor"] == 0
    admin("POST", path, code=404)
    assert client.post("/auth/login", json=login).status_code == 200


def test_a_candidate_protects_the_account_too(candidate, client, clock, admin):  # noqa: F811
    from tests.test_company_api import CANDIDATE

    login = {"email": CANDIDATE["email"], "password": CANDIDATE["password"]}
    key, _ = _turn_on(candidate, clock)
    assert client.post("/auth/login", json=login).status_code == 428
    assert client.post("/auth/login", json={**login, "otp": _phone(key, clock)}).status_code == 200
    assert admin("GET", "/api/admin/users")["users"][0]["two_factor"]
    admin("POST", f"/api/admin/users/{candidate.user['id']}/two-factor/reset")
    assert client.post("/auth/login", json=login).status_code == 200
