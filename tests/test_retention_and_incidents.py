"""Deletion of old analyses, incident e-mail to the administrators, privacy facts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from auth import authenticate_user, init_db, register_user
from database import connect
from email_service import send_email_confirmation_code
from persistence import log_scheduled_run
from services.admin_events import list_admin_events, record_admin_event, record_llm_quota
from services.data_retention import purge_old_data
from services.incident_alerts import run_due_incident_alerts

NOW = datetime(2026, 5, 31, 12, tzinfo=timezone.utc)


@pytest.fixture()
def user_id(sqlite_db) -> int:
    init_db()
    ok, message = register_user(
        "Jane Doe",
        "jane@example.com",
        "Secret123!",
        target_job_title="Developer",
        contract_type="CDI",
        experience_level="confirme",
        selected_countries=["France"],
        admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, message
    return int(authenticate_user("jane@example.com", "Secret123!")[2]["id"])


def _analysis(user_id: int, created_at: str, status: str = "new", notes: str = "") -> int:
    with connect() as conn:
        analysis_id = conn.execute(
            """
            INSERT INTO analyses (
                user_id, created_at, cv_fingerprint, cv_text, extraction_method, criteria_json,
                user_profile_snapshot, target_job_title, search_plan_json, filter_stats_json,
                jobs_found, jobs_raw, job_provider
            ) VALUES (?, ?, 'f', 'CV', 'native', '{}', '{}', 'Dev', '{}', '{}', 1, 1, 'adzuna')
            """,
            (user_id, created_at),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO analysis_results (
                analysis_id, user_id, job_key, job_json, match_json, score, application_status, notes
            ) VALUES (?, ?, 'k', '{}', '{}', 80, ?, ?)
            """,
            (analysis_id, user_id, status, notes),
        )
    return int(analysis_id)


def _ids(table: str, column: str = "id") -> set[int]:
    with connect() as conn:
        return {int(row[column]) for row in conn.execute(f"SELECT {column} FROM {table}").fetchall()}


def test_only_unfollowed_analyses_older_than_three_months_are_deleted(user_id):
    old = "2026-02-27T12:00:00+00:00"
    deleted = {_analysis(user_id, old), _analysis(user_id, old, "archived")}
    kept = {
        _analysis(user_id, "2026-03-01T12:00:00+00:00"),
        _analysis(user_id, old, "saved"),
        _analysis(user_id, old, "applied"),
        _analysis(user_id, old, "rejected"),
        _analysis(user_id, old, notes="Rappeler lundi"),
    }

    assert purge_old_data(NOW)["analyses"] == len(deleted)
    assert _ids("analyses") == kept
    assert _ids("analysis_results", "analysis_id") == kept
    assert purge_old_data(NOW)["analyses"] == 0


def test_old_queue_entries_and_expired_ai_answers_are_deleted(user_id):
    old, recent = "2026-01-01T00:00:00+00:00", "2026-05-30T00:00:00+00:00"
    with connect() as conn:
        for status, finished in (("completed", old), ("failed", recent), ("queued", None)):
            conn.execute(
                """
                INSERT INTO analysis_jobs (user_id, status, created_at, finished_at, job_provider,
                    matching_pool, matching_top, user_profile_json)
                VALUES (?, ?, ?, ?, 'adzuna', 1, 1, '{}')
                """,
                (user_id, status, old, finished),
            )
        for key, created in (("a", old), ("b", recent)):
            conn.execute(
                "INSERT INTO ai_cache (user_id, cache_key, payload_json, created_at) VALUES (?, ?, '{}', ?)",
                (user_id, key, created),
            )

    counts = purge_old_data(NOW)

    assert (counts["queue_entries"], counts["ai_answers"]) == (1, 1)


@pytest.fixture()
def outbox(user_id, monkeypatch) -> list[tuple[str, str, str]]:
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr("services.incident_alerts.email_configured", lambda: True)
    monkeypatch.setattr(
        "services.incident_alerts.get_admin_accounts", lambda: [("admin@example.com", "x")]
    )

    def _send(to, subject, body, **_kwargs):
        sent.append((to, subject, body))
        return True, "ok"

    monkeypatch.setattr("services.incident_alerts.send_alert_email", _send)
    return sent


def test_incidents_are_grouped_in_one_email_sent_once(user_id, outbox):
    record_llm_quota(provider="groq", reason="quota")
    log_scheduled_run(user_id, "failed", error_message="Panne <b>réseau</b>", trigger_source="watch")

    assert run_due_incident_alerts() == "sent"
    assert run_due_incident_alerts() == "nothing"
    [(to, subject, body)] = outbox
    assert to == "admin@example.com"
    assert "1 analyse(s) en échec" in subject
    assert "Limite IA · groq" in body
    assert "&lt;b&gt;" in body and "jane@example.com" not in body


def test_next_incident_waits_six_hours(outbox):
    record_admin_event("analysis.failed", title="Première", severity="error")
    assert run_due_incident_alerts() == "sent"
    record_admin_event("analysis.failed", title="Seconde", severity="error")
    assert run_due_incident_alerts() == "waiting"

    earlier = (datetime.now(timezone.utc) - timedelta(hours=7)).replace(microsecond=0).isoformat()
    with connect() as conn:
        conn.execute("UPDATE admin_events SET notified_at = ? WHERE notified_at IS NOT NULL", (earlier,))
    assert run_due_incident_alerts() == "sent"
    assert "Seconde" in outbox[1][2] and "Première" not in outbox[1][2]


def test_refused_email_is_tried_again(outbox, monkeypatch):
    record_admin_event("analysis.failed", title="Panne", severity="error")
    with monkeypatch.context() as patch:
        patch.setattr("services.incident_alerts.send_alert_email", lambda *a, **k: (False, "refus"))
        assert run_due_incident_alerts() == "failed"
    assert run_due_incident_alerts() == "sent"


@pytest.fixture()
def mail_service(user_id, monkeypatch) -> dict:
    """Real sending code, with the mail server and the notification service replaced."""
    state: dict = {"down": True, "sent": [], "pushed": []}

    def _send(**mail):
        if state["down"]:
            return False, "535 refused for jane@example.com"
        state["sent"].append((mail["to_email"], mail["subject"]))
        return True, "ok"

    def _push(url, data, **_options):
        state["pushed"].append((url, data.decode()))
        return SimpleNamespace(raise_for_status=lambda: None)

    for name in ("RESEND_API_KEY", "BREVO_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in (("SMTP_HOST", "mail"), ("SMTP_USER", "u"), ("SMTP_PASSWORD", "p")):
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("ALERT_PUSH_URL", "https://ntfy.example/secret")
    monkeypatch.setattr("email_service._send_via_smtp", _send)
    monkeypatch.setattr("services.incident_alerts.requests.post", _push)
    monkeypatch.setattr("services.incident_alerts.get_admin_accounts", lambda: [("admin@example.com", "x")])
    return state


def _failures() -> list[dict]:
    return list_admin_events(kinds=["email.failed"])


def test_email_outage_reaches_the_phone_then_ends(mail_service):
    for _ in range(3):
        assert send_email_confirmation_code("jane@example.com", "ABCD2345", locale="fr")[0] is False
    [event] = _failures()
    assert event["unread"] and "535 refused" in event["message"]

    assert run_due_incident_alerts() == "failed"
    assert run_due_incident_alerts() == "failed"
    [(url, text)] = mail_service["pushed"]
    assert url == "https://ntfy.example/secret"
    assert "ne partent plus" in text and "jane@example.com" not in text

    mail_service["down"] = False
    assert run_due_incident_alerts() == "sent"
    assert mail_service["sent"] == [("admin@example.com", "[DowsonBost] Un e-mail n'est pas parti")]
    assert run_due_incident_alerts() == "nothing"


def test_one_lost_email_does_not_ring_the_phone(mail_service):
    send_email_confirmation_code("jane@example.com", "ABCD2345", locale="fr")
    mail_service["down"] = False
    assert run_due_incident_alerts() == "sent"
    assert mail_service["pushed"] == []


def test_outage_without_push_address_stays_in_the_dashboard(mail_service, monkeypatch):
    monkeypatch.delenv("ALERT_PUSH_URL")
    send_email_confirmation_code("jane@example.com", "ABCD2345", locale="fr")
    assert run_due_incident_alerts() == "failed"
    assert mail_service["pushed"] == [] and len(_failures()) == 1


def test_ordinary_events_do_not_send_an_email(outbox):
    record_admin_event("user.login_failed", title="Connexion refusée", severity="warning")
    record_llm_quota(provider="groq", reason="quota", switched_to="gemini")
    assert run_due_incident_alerts() == "nothing"


def test_privacy_facts_name_the_services_in_use(sqlite_db, monkeypatch):
    from api.main import app

    for name in ("GEMINI_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "secret-key")
    monkeypatch.setenv("PRIVACY_CONTACT_EMAIL", "donnees@example.com")
    response = TestClient(app).get("/meta/privacy")
    assert response.json()["ai_services"] == ["Groq"]
    assert response.json()["analysis_retention_months"] == 3
    assert response.json()["contact_email"] == "donnees@example.com"
    assert response.json()["inactive_account_months"] == 24
    assert "secret-key" not in response.text


def test_gemini_is_ignored_unless_the_site_is_for_adults(sqlite_db, monkeypatch):
    from services.llm import configured_llm_backends

    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "a" * 40)
    assert configured_llm_backends()["gemini"]
    monkeypatch.delenv("GEMINI_ALLOWED")
    assert not configured_llm_backends()["gemini"]
