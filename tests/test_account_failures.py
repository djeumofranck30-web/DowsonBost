"""A page that breaks for an account becomes an alert that the administrators can act on."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.main import app
from services import account_failures
from services.admin_events import list_admin_alerts
from services.incident_alerts import run_due_incident_alerts
from tests.test_admin_journal import _candidate, _enter, client  # noqa: F401

FROM = {"Referer": "https://dowsonbost.example/candidatures?token=secret#x"}


@pytest.fixture()
def jane(client):  # noqa: F811
    _candidate()
    token = client.post("/auth/login", json={"email": "jane@example.com", "password": "Secret123!"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}", **FROM}


def _failures():
    return [one for one in list_admin_alerts() if one["kind"] == "account.failed"]


def _break(monkeypatch, error=RuntimeError("jane@example.com est en double")):
    def _raise(*_a, **_k):
        raise error

    monkeypatch.setattr("api.support.user_support_conversations", _raise)


def test_a_crash_names_the_account_and_the_page_but_no_secret(client, jane, monkeypatch):  # noqa: F811
    _break(monkeypatch)
    quiet = TestClient(app, raise_server_exceptions=False)
    for _ in range(3):
        answer = quiet.get("/api/support/conversations", headers=jane)
        assert answer.status_code == 500
        assert "problème technique" in answer.json()["detail"]
    [alert] = _failures()  # one card, not three
    assert (alert["title"], alert["user_email"], alert["unread"]) == ("Panne · Candidatures", "jane@example.com", True)
    found = alert["payload"]
    assert (found["times"], found["account"], found["page"]) == (3, "Candidat", "/candidatures")
    assert (found["action"], found["error"]) == ("GET /api/support/conversations", "RuntimeError")
    assert found["place"].endswith("(_raise)") and not found["place"].startswith("/")
    assert "secret" not in str(alert) and "en double" not in str(alert)


def test_the_crash_still_reaches_the_logs(client, jane, monkeypatch):  # noqa: F811
    _break(monkeypatch)
    with pytest.raises(RuntimeError):
        client.get("/api/support/conversations", headers=jane)


def test_a_refusal_with_a_5xx_counts_but_not_a_closed_part(client, jane, monkeypatch):  # noqa: F811
    from services.companies import CompanyError

    _break(monkeypatch, CompanyError("Service coupé", status=503))
    client.get("/api/support/conversations", headers=jane)
    client.get("/adresse-inconnue", headers=jane)
    assert _failures() == []
    _break(monkeypatch, CompanyError("Le document n'est pas prêt", status=502))
    client.get("/api/support/conversations", headers=jane)
    [alert] = _failures()
    assert (alert["payload"]["error"], alert["payload"]["shown"]) == ("Erreur 502", "Le document n'est pas prêt")


def test_a_visitor_or_an_expired_session_is_told_without_a_name(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr("api.main.site_problems", lambda: 1 / 0)
    TestClient(app, raise_server_exceptions=False).get("/health/full", headers={"Authorization": "Bearer nothing"})
    [alert] = _failures()
    assert alert["user_id"] is None and alert["payload"]["page_name"] == "Autre page"


def test_a_failure_while_recording_changes_nothing_for_the_person(client, jane, monkeypatch):  # noqa: F811
    _break(monkeypatch)
    monkeypatch.setattr(account_failures, "_record", lambda *_a, **_k: 1 / 0)
    answer = TestClient(app, raise_server_exceptions=False).get("/api/support/conversations", headers=jane)
    assert answer.status_code == 500 and answer.json()["detail"]


def test_a_page_stopped_in_the_browser(client, jane):  # noqa: F811
    body = {"page": "/contrats?token=secret", "error": "TypeError: x is undefined", "place": "at /assets/a.js:1:2"}
    assert client.post("/api/support/failures", json=body).status_code == 401
    assert client.post("/api/support/failures", json=body, headers=jane).status_code == 204
    [alert] = _failures()
    assert alert["title"] == "Panne · Contrats et conventions"
    assert (alert["payload"]["feature"], alert["payload"]["page"]) == ("contracts", "/contrats")
    codes = {client.post("/api/support/failures", json=body, headers=jane).status_code for _ in range(45)}
    assert codes == {204, 429}


def test_once_read_the_same_failure_warns_again(client, jane):  # noqa: F811
    body = {"page": "/profil", "error": "TypeError: x"}
    client.post("/api/support/failures", json=body, headers=jane)
    owner = _enter(client)
    client.post("/api/admin/alerts/read", json={"all_unread": True}, headers=owner)
    client.post("/api/support/failures", json=body, headers=jane)
    assert [one["unread"] for one in _failures()] == [True, False]


def test_the_email_counts_the_failures_and_names_nobody(client, jane, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr("services.incident_alerts.email_configured", lambda: True)
    monkeypatch.setattr(
        "services.incident_alerts.send_alert_email", lambda *found, **_k: sent.append(found) or (True, "ok")
    )
    client.post("/api/support/failures", json={"page": "/profil", "error": "TypeError: x"}, headers=jane)
    assert run_due_incident_alerts() == "sent"
    [(_to, subject, body)] = sent
    assert subject == "[DowsonBost] 1 panne(s) rencontrée(s) sur le site"
    assert "Panne · Profil" in body and "jane" not in body.lower()
