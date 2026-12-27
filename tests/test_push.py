"""Notifications on the phones of the candidates: who gets them, for what, and what leaves the server."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import http_ece
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from tests.test_company_api import (  # noqa: F401
    CANDIDATE, OFFER, Session, admin, approved, candidate, client, company,
)

ALL = {"messages": True, "interviews": True, "offers": True, "week": True}


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Phone:
    """What a browser keeps, and the service that carries the notifications to it."""

    def __init__(self, name: str = "phone") -> None:
        self.key, self.secret = ec.generate_private_key(ec.SECP256R1()), b"0123456789abcdef"
        self.endpoint = f"https://fcm.googleapis.com/fcm/send/{name}"
        self.received: list[dict] = []
        self.headers: dict = {}
        self.answer = 201

    def device(self, **choices) -> dict:
        point = self.key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        return {"endpoint": self.endpoint, "p256dh": b64(point), "auth": b64(self.secret), "choices": {**ALL, **choices}}

    def take(self, data, headers) -> SimpleNamespace:
        text = http_ece.decrypt(data, private_key=self.key, auth_secret=self.secret, version="aes128gcm")
        self.received.append(json.loads(text))
        self.headers = headers
        return SimpleNamespace(ok=self.answer < 300, status_code=self.answer)


@pytest.fixture()
def phones(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "a-lasting-secret-of-the-tests-0123456789")
    known = {phone.endpoint: phone for phone in (Phone(), Phone("tablet"))}
    monkeypatch.setattr("services.push.requests.post", lambda url, data, headers, **_: known[url].take(data, headers))
    return list(known.values())


@pytest.fixture()
def phone(phones, candidate):  # noqa: F811
    candidate("PUT", "/me/push", phones[0].device())
    return phones[0]


def write(approved, candidate_id, offer=None):  # noqa: F811
    """The company sends a message; the conversation is opened once."""
    talk = approved("POST", "/company/conversations", {"candidate_id": candidate_id})["id"]
    approved("POST", f"/company/conversations/{talk}", {"body": "Mon numéro secret est le 1234."})
    return talk


@pytest.fixture()
def applied(approved, candidate):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply", {"message": ""})
    [application] = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"]
    return application["id"]


def test_message_reaches_the_phone_signed_and_without_its_text(phone, approved, candidate, applied):  # noqa: F811
    talk = write(approved, candidate.user["id"])
    [shown] = phone.received
    assert shown == {"title": "Acme vous a écrit", "path": "/messages",
                     "body": "Vous avez un nouveau message de Acme sur DowsonBost."}
    # The first unread message only, as for the e-mails.
    approved("POST", f"/company/conversations/{talk}", {"body": "Toujours là ?"})
    assert len(phone.received) == 1

    token, key = (part.split("=", 1)[1] for part in phone.headers["Authorization"].removeprefix("vapid ").split(", "))
    assert key == candidate("GET", "/me/push")["key"]
    point = base64.urlsafe_b64decode(key + "=")
    claims = jwt.decode(
        token, ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point),
        algorithms=["ES256"], audience="https://fcm.googleapis.com",
    )
    assert claims["sub"].startswith("https://")
    # Apple refuses a token valid for more than a day.
    assert timedelta(hours=10) < datetime.fromtimestamp(claims["exp"], timezone.utc) - datetime.now(timezone.utc) <= timedelta(hours=12)


def test_interview_is_announced_and_reminded_with_its_date(phone, approved, candidate, applied, monkeypatch):  # noqa: F811
    from services import interviews

    moment = (datetime.now(timezone.utc) + timedelta(hours=20)).replace(second=0, microsecond=0)
    body = {"slots": [moment.isoformat()], "duration": 30, "mode": "phone", "place": "", "note": "",
            "timezone": "Europe/Paris"}
    path = f"/company/applications/{applied}/interview"
    approved("PUT", path, body)
    assert phone.received[-1]["title"] == "Choisissez la date de votre entretien : Développeur Python"
    assert phone.received[-1]["path"] == "/candidatures"

    interviews.answer(candidate.user["id"], applied, moment.isoformat())
    monkeypatch.setattr(interviews, "_QUIET_HOURS", 0)
    monkeypatch.setattr(interviews, "email_configured", lambda: True)  # the e-mail itself does not leave
    interviews.run_due_interview_reminders()
    reminder = phone.received[-1]
    assert reminder["title"].startswith("Rappel") and "(Europe/Paris)" in reminder["body"].splitlines()[0]
    count = len(phone.received)
    interviews.run_due_interview_reminders()
    assert len(phone.received) == count  # not again every quarter of an hour

    approved("DELETE", path)
    assert phone.received[-1]["title"].startswith("Entretien annulé")


def test_each_device_only_announces_what_was_chosen(phones, approved, candidate, applied):  # noqa: F811
    candidate("PUT", "/me/push", phones[0].device(messages=False))
    candidate("PUT", "/me/push", phones[1].device(interviews=False))
    assert candidate("POST", "/me/push/check", {"endpoint": phones[0].endpoint})["choices"] == {**ALL, "messages": False}
    write(approved, candidate.user["id"])
    assert [len(phone.received) for phone in phones] == [0, 1]
    assert candidate("POST", "/me/push/test", {"endpoint": phones[0].endpoint}) == {"sent": True}
    assert [len(phone.received) for phone in phones] == [1, 1]
    candidate("POST", "/me/push/remove", {"endpoint": phones[0].endpoint})
    assert candidate("POST", "/me/push/check", {"endpoint": phones[0].endpoint})["choices"] is None
    assert candidate("POST", "/me/push/test", {"endpoint": phones[0].endpoint}) == {"sent": False}


def offers_run(monkeypatch, sent=True):
    from services import company_offer_alerts as alerts

    mails = []
    monkeypatch.setattr(alerts, "email_configured", lambda: True)
    monkeypatch.setattr(alerts, "send_alert_email", lambda email, *_a, **_k: (mails.append(email) or sent, ""))
    return alerts.run_due_company_offer_alerts(), mails


def test_new_offer_is_announced_once_without_asking_for_e_mails(phone, approved, candidate, monkeypatch):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    _counts, mails = offers_run(monkeypatch)
    assert mails == []
    [shown] = phone.received
    assert shown == {"title": "1 nouvelle(s) offre(s) pour votre profil", "body": "Développeur Python – Acme",
                     "path": f"/offres/{offer['id']}"}
    offers_run(monkeypatch)
    assert len(phone.received) == 1


def test_offers_wait_for_the_e_mail_service(phone, approved, candidate, monkeypatch):  # noqa: F811
    """Everything is tried again later: a notification now would come back at each attempt."""
    from services.company_offer_alerts import set_enabled

    approved("POST", "/company/offers", OFFER)
    set_enabled(candidate.user["id"], True)
    offers_run(monkeypatch, sent=False)
    assert phone.received == []
    assert offers_run(monkeypatch)[1] == [CANDIDATE["email"]]
    assert len(phone.received) == 1


def test_offers_not_chosen_are_not_announced(phones, approved, candidate, monkeypatch):  # noqa: F811
    candidate("PUT", "/me/push", phones[0].device(offers=False))
    approved("POST", "/company/offers", OFFER)
    offers_run(monkeypatch)
    assert phones[0].received == []


def test_support_answer_is_announced(phone, admin, candidate):  # noqa: F811
    user_id = candidate.user["id"]
    for _ in range(2):
        admin("POST", f"/api/admin/support/conversations/{user_id}", {"body": "Bonjour"})
    [shown] = phone.received
    assert (shown["title"], shown["path"]) == ("Support vous a écrit", "/support")


def test_blocked_account_gets_nothing_until_it_is_unblocked(phone, admin, approved, candidate):  # noqa: F811
    from services.push import send
    from tests.test_account_blocking import block

    user_id = candidate.user["id"]
    block(admin, user_id)
    assert not send(user_id, "messages", "Titre", "Texte", "/messages")
    assert phone.received == []
    admin("POST", f"/api/admin/users/{user_id}/unblock")
    assert send(user_id, "messages", "Titre", "Texte", "/messages")


def test_deleted_account_leaves_no_device(phone, candidate):  # noqa: F811
    from database import connect
    from services.push import send

    assert candidate("GET", "/users/me/export")["notification_devices"][0]["service"] == "fcm.googleapis.com"
    candidate("DELETE", "/users/me")
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM push_devices").fetchone()["n"] == 0
    assert not send(candidate.user["id"], "messages", "Titre", "Texte", "/messages")


def test_new_password_silences_the_devices_until_they_sign_in_again(phone, client, candidate):  # noqa: F811
    from auth import _hash_password
    from database import connect
    from services.push import send

    with connect() as conn:
        conn.execute("UPDATE users SET password_hash = ?", (_hash_password("Secret123!"),))
    user_id = candidate.user["id"]
    assert not send(user_id, "messages", "Titre", "Texte", "/messages")
    Session(client, CANDIDATE["email"])("POST", "/me/push/check", {"endpoint": phone.endpoint})
    assert send(user_id, "messages", "Titre", "Texte", "/messages")


def test_shared_browser_forgets_the_previous_person(phone, approved, candidate):  # noqa: F811
    assert approved("POST", "/me/push/check", {"endpoint": phone.endpoint})["choices"] is None
    assert candidate("POST", "/me/push/check", {"endpoint": phone.endpoint})["choices"] is None
    approved("PUT", "/me/push", phone.device(), code=403)


@pytest.mark.parametrize(("answer", "kept"), [(410, False), (404, False), (403, False), (429, True), (500, True)])
def test_browser_gone_is_forgotten(phone, candidate, answer, kept):  # noqa: F811
    phone.answer = answer
    assert candidate("POST", "/me/push/test", {"endpoint": phone.endpoint}) == {"sent": False}
    choices = candidate("POST", "/me/push/check", {"endpoint": phone.endpoint})["choices"]
    assert choices == (ALL if kept else None)


@pytest.mark.parametrize("endpoint", [
    "http://fcm.googleapis.com/x", "https://localhost/x", "https://169.254.169.254/latest", "https://db:5432/",
    "https://fcm.googleapis.com.evil.example/x", "https://evil.example/fcm.googleapis.com",
    "https://fcm.googleapis.com@evil.example/x", "https://fcm.googleapis.com:8000/x", "https://[bad/x",
    "https://evilpush.apple.com/x",
])
def test_server_only_calls_the_services_of_the_browsers(phones, candidate, endpoint):  # noqa: F811
    candidate("PUT", "/me/push", {**phones[0].device(), "endpoint": endpoint}, code=422)


@pytest.mark.parametrize("host", [
    "web.push.apple.com", "updates.push.services.mozilla.com", "wns2-par02p.notify.windows.com", "fcm.googleapis.com",
])
def test_services_of_the_browsers_are_accepted(host):
    from services.push import valid_endpoint

    assert valid_endpoint(f"https://{host}/send/abc")


def test_wrong_key_and_too_many_devices(phones, candidate):  # noqa: F811
    from services.push import MAX_DEVICES, devices_of

    broken = {**phones[0].device(), "p256dh": "A" * 87}
    candidate("PUT", "/me/push", broken)
    assert candidate("POST", "/me/push/test", {"endpoint": broken["endpoint"]}) == {"sent": False}
    assert devices_of(candidate.user["id"]) == []
    for number in range(MAX_DEVICES + 3):
        candidate("PUT", "/me/push", {**phones[0].device(), "endpoint": f"https://fcm.googleapis.com/{number}"})
    assert len(devices_of(candidate.user["id"])) == MAX_DEVICES


def test_without_a_lasting_secret_nothing_is_offered(candidate, monkeypatch):  # noqa: F811
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)
    assert candidate("GET", "/me/push") == {"key": None}
