"""Changing the address of a candidate account: password, code sent to the new address, Google accounts."""

from __future__ import annotations

import pytest

from auth import create_password_reset_token, reset_password_with_token
from database import connect
from tests.test_company_api import CANDIDATE, Session, candidate, client, company  # noqa: F401 - fixtures
from tests.test_google_sign_in import google  # noqa: F401 - fixture

NEW = "jeanne.martin@example.org"
ASK, CONFIRM = "/users/me/email", "/users/me/email/confirm"


@pytest.fixture()
def outbox(monkeypatch):
    codes: dict[str, str] = {}
    mails: list[tuple[str, str]] = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr(
        "email_service.send_email_change_code", lambda to, code, **_: codes.__setitem__(to, code) or (True, "")
    )
    monkeypatch.setattr(
        "email_service.send_alert_email", lambda to, subject, html, **_: mails.append((to, subject)) or (True, "")
    )
    codes_and_mails = type("Outbox", (), {"codes": codes, "mails": mails})
    return codes_and_mails


def ask(candidate, email=NEW, code=200, password=CANDIDATE["password"]):  # noqa: F811
    return candidate("POST", ASK, {"email": email, "password": password}, code=code)


def test_nothing_changes_before_the_code(candidate, client, outbox):  # noqa: F811
    ask(candidate, " Jeanne.Martin@example.org ")
    assert list(outbox.codes) == [NEW]
    assert candidate("GET", "/users/me")["email"] == CANDIDATE["email"]
    candidate("POST", CONFIRM, {"code": "AAAAAAAA"}, code=400)
    answer = candidate("POST", CONFIRM, {"code": outbox.codes[NEW].lower()})
    assert answer["user"]["email"] == NEW and "new_email" not in answer["user"]
    assert [to for to, _ in outbox.mails] == [CANDIDATE["email"]]  # the former address is told
    assert candidate("GET", "/users/me")["email"] == NEW  # this session stays open
    assert Session(client, NEW).user["id"] == candidate.user["id"]
    old = client.post("/auth/login", json={"email": CANDIDATE["email"], "password": CANDIDATE["password"]})
    assert old.status_code == 401
    candidate("POST", CONFIRM, {"code": outbox.codes[NEW]}, code=400)  # a code works once


def test_refused_requests(candidate, company, outbox):  # noqa: F811
    ask(candidate, password="wrong-one", code=400)
    ask(candidate, CANDIDATE["email"], code=400)
    ask(candidate, company.user["email"].upper())  # taken: the same answer, and no code leaves
    ask(candidate, "not an address", code=422)
    company("POST", ASK, {"email": NEW, "password": "Secret123!"}, code=403)
    candidate("POST", CONFIRM, {"code": "ABCD2345"}, code=400)
    assert outbox.codes == {}


def test_five_wrong_codes_lock_the_right_one(candidate, outbox):  # noqa: F811
    ask(candidate)
    ask(candidate, code=400)  # wait before another e-mail to the same address
    for _ in range(5):
        candidate("POST", CONFIRM, {"code": "AAAAAAAA"}, code=400)
    candidate("POST", CONFIRM, {"code": outbox.codes[NEW]}, code=400)
    ask(candidate, "other@example.org")  # a corrected address does not wait
    candidate("POST", CONFIRM, {"code": outbox.codes[NEW]}, code=400)
    candidate("POST", CONFIRM, {"code": outbox.codes["other@example.org"]})


def test_expired_code(candidate, outbox):  # noqa: F811
    ask(candidate)
    with connect() as conn:
        conn.execute("UPDATE users SET confirm_expires_at = '2020-01-01T00:00:00+00:00' WHERE new_email <> ''")
    candidate("POST", CONFIRM, {"code": outbox.codes[NEW]}, code=400)


def test_address_taken_in_the_meantime(candidate, client, outbox, monkeypatch):  # noqa: F811
    ask(candidate)
    assert client.post("/auth/register", json={**CANDIDATE, "email": NEW}).status_code == 200
    assert "existe" in candidate("POST", CONFIRM, {"code": outbox.codes[NEW]}, code=400)["detail"]
    assert candidate("GET", "/users/me")["email"] == CANDIDATE["email"]


def test_former_mailbox_cannot_reset_the_password(candidate, outbox):  # noqa: F811
    _, _, token = create_password_reset_token(CANDIDATE["email"])
    ask(candidate)
    candidate("POST", CONFIRM, {"code": outbox.codes[NEW]})
    assert reset_password_with_token(token, "Another456!")[0] is False


def test_google_account_needs_both_codes_and_stays_linked(client, google, outbox):  # noqa: F811
    opened = google.sign_up()
    me = Session.__new__(Session)
    me.client, me.user = client, opened["user"]
    me.headers = {"Authorization": f"Bearer {opened['access_token']}"}
    me("POST", ASK, {"email": NEW})
    assert set(outbox.codes) == {NEW, "jeanne@gmail.com"}
    me("POST", CONFIRM, {"code": outbox.codes[NEW]}, code=400)
    me("POST", CONFIRM, {"code": outbox.codes[NEW], "current_code": outbox.codes["jeanne@gmail.com"]})
    again = google.sign_in()
    assert again["status"] == "signed_in" and again["user"]["email"] == NEW
