"""An application refused by the mail server of the recruiter goes back to the offers to apply to."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import email_service
from persistence import get_analysis_result, list_user_applications, record_application
from services import refused_applications as refused
from tests.test_applying_api import _ready_to_send

ADDRESS = "rh@acme.fr"


def _answer(payload):
    return SimpleNamespace(json=lambda: payload, raise_for_status=lambda: None, status_code=201, text="")


@pytest.fixture()
def application(sqlite_db, monkeypatch):
    """(client, user id, result id) of an application that just left."""
    client, user_id, result_id = _ready_to_send("jane@example.com")
    record_application(user_id, result_id, "auto_email", status="applied", notes="Vu au salon")
    mails = []
    monkeypatch.setattr(
        refused, "send_alert_email", lambda email, subject, body, **_: (mails.append((email, subject)) or True, "")
    )
    return SimpleNamespace(client=client, user_id=user_id, result_id=result_id, mails=mails)


def _stored(application):
    return get_analysis_result(application.user_id, application.result_id)


def test_refusal_known_by_brevo(application, monkeypatch):
    monkeypatch.setenv("BREVO_API_KEY", "k")
    refused.watch_application(application.user_id, application.result_id, ADDRESS, "brevo:<1@relay>")
    events: list[dict] = []
    monkeypatch.setattr(refused.requests, "get", lambda *_a, **_k: _answer({"events": events}))
    assert refused.run_due_refused_applications() == {"watched": 1, "refused": 0, "failed": 0}
    assert _stored(application)["application_status"] == "applied"

    events.append({"messageId": "<1@relay>", "email": ADDRESS, "event": "hardBounces"})
    assert refused.run_due_refused_applications()["refused"] == 1
    assert refused.run_due_refused_applications()["watched"] == 0  # told once
    stored = _stored(application)
    assert (stored["application_status"], stored["application_method"]) == ("saved", "auto_refused")
    assert stored["notes"].startswith("Vu au salon\nE-mail refusé le ") and ADDRESS in stored["notes"]
    assert [mail[0] for mail in application.mails] == ["jane@example.com"]
    assert [entry["result_id"] for entry in list_user_applications(application.user_id)] == [application.result_id]

    # The candidate can apply again, but never to the address that refused.
    monkeypatch.setattr("api.applying.find_apply_email", lambda *_a, **_k: (ADDRESS, "page"))
    answer = application.client.post(f"/results/{application.result_id}/recipient")
    assert answer.status_code == 200 and answer.json()["email"] == ""


def test_refusal_known_by_resend(application, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "k")
    refused.watch_application(application.user_id, application.result_id, ADDRESS, "resend:42")
    asked = []
    monkeypatch.setattr(
        refused.requests, "get", lambda url, **_k: asked.append(url) or _answer({"last_event": "bounced"})
    )
    assert refused.run_due_refused_applications()["refused"] == 1
    assert asked == ["https://api.resend.com/emails/42"]
    assert _stored(application)["application_status"] == "saved"


def test_an_application_that_moved_on_is_left_alone(application, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "k")
    refused.watch_application(application.user_id, application.result_id, ADDRESS, "resend:42")
    application.client.patch(f"/applications/{application.result_id}", json={"status": "interview"})
    monkeypatch.setattr(refused.requests, "get", lambda *_a, **_k: _answer({"last_event": "bounced"}))
    refused.run_due_refused_applications()
    assert _stored(application)["application_status"] == "interview"
    assert application.mails == []


def test_the_service_gives_the_number_of_the_message(sqlite_db, monkeypatch):
    monkeypatch.setenv("BREVO_API_KEY", "k")
    monkeypatch.setenv("EMAIL_FROM", "DowsonBost <a@b.fr>")
    monkeypatch.setattr(email_service.requests, "post", lambda *_a, **_k: _answer({"messageId": "<7@relay>"}))
    with email_service.sent_message_ids() as ids:
        assert email_service.send_application_email(ADDRESS, "Sujet", "Bonjour")[0]
    assert ids == ["brevo:<7@relay>"]
    assert email_service.send_application_email(ADDRESS, "Sujet", "Bonjour")[0]
    assert len(ids) == 1
