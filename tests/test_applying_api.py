"""Document generation and automatic e-mail application routes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from auth import authenticate_user, register_user
from persistence import get_analysis_result, list_dashboard_results, save_analysis


def _setup(email: str) -> tuple[TestClient, dict, int]:
    ok, msg = register_user(
        "Jane Doe",
        email,
        "Secret123!",
        target_job_title="Developer",
        selected_countries=["France"],
        admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, msg
    user = authenticate_user(email, "Secret123!")[2]
    analysis_id = save_analysis(
        int(user["id"]),
        {
            "cv_text": "CV de Jane : Python, Django",
            "criteria": {},
            "user_profile": {"full_name": "Jane Doe"},
            "target_job_title": "Developer",
            "search_plan": {},
            "filter_stats": {},
            "jobs_found": 1,
            "jobs_raw": 1,
            "search_strategy": "demo",
            "search_query_used": "Developer",
            "job_provider": "wttj",
            "results": [
                {
                    "job": {"title": "Dev", "company": "Acme", "url": "https://example.com/1"},
                    "match": {"score_correspondance": 80},
                }
            ],
        },
        cv_fingerprint=f"fp-{email}",
    )
    result_id = list_dashboard_results(int(user["id"]), analysis_id=analysis_id)[0]["result_id"]
    from api.main import app

    client = TestClient(app)
    token = client.post("/auth/login", json={"email": email, "password": "Secret123!"}).json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client, user, int(result_id)


def test_generate_documents_uses_analysis_cv_and_saves_them(monkeypatch, sqlite_db):
    import api.applying as applying

    seen = {}

    def fake_documents(cv_text, job, match, profile, **kwargs):
        seen["cv_text"] = cv_text
        seen["name"] = profile.get("full_name")
        return "Lettre pour Acme", "CV adapté"

    monkeypatch.setattr(applying, "ensure_application_documents", fake_documents)
    client, user, result_id = _setup("docs@example.com")

    res = client.post(f"/results/{result_id}/documents/generate", json={})
    assert res.status_code == 200, res.text
    assert res.json() == {"cover_letter_text": "Lettre pour Acme", "adapted_cv_text": "CV adapté"}
    assert seen == {"cv_text": "CV de Jane : Python, Django", "name": "Jane Doe"}
    stored = get_analysis_result(int(user["id"]), result_id)
    assert stored["cover_letter_text"] == "Lettre pour Acme"


def test_apply_records_the_application_when_the_mail_is_sent(monkeypatch, sqlite_db):
    import api.applying as applying

    monkeypatch.setattr(
        applying,
        "submit_application_automatically",
        lambda *a, **k: {
            "success": True,
            "method": "email",
            "message": "Candidature envoyée à jobs@acme.fr",
            "apply_email": "jobs@acme.fr",
            "cover_letter": "Lettre",
            "adapted_cv": "CV",
        },
    )
    client, user, result_id = _setup("apply@example.com")

    res = client.post(f"/results/{result_id}/apply", json={})
    assert res.status_code == 200, res.text
    assert res.json()["success"] is True
    assert res.json()["apply_email"] == "jobs@acme.fr"
    stored = get_analysis_result(int(user["id"]), result_id)
    assert stored["application_status"] == "applied"
    assert stored["job"].get("recruiter_email") == "jobs@acme.fr"


def test_failed_send_does_not_record_an_application(monkeypatch, sqlite_db):
    import api.applying as applying

    monkeypatch.setattr(
        applying,
        "submit_application_automatically",
        lambda *a, **k: {"success": False, "method": "email_not_configured", "message": "E-mail non configuré"},
    )
    client, user, result_id = _setup("fail@example.com")

    res = client.post(f"/results/{result_id}/apply", json={})
    assert res.status_code == 200
    assert res.json()["success"] is False
    assert get_analysis_result(int(user["id"]), result_id)["application_status"] == "new"


def test_other_users_offer_is_not_found(monkeypatch, sqlite_db):
    client, _, result_id = _setup("owner@example.com")
    other, _, _ = _setup("intruder@example.com")
    assert other.post(f"/results/{result_id}/apply", json={}).status_code == 404


def test_readiness_lists_missing_keys(sqlite_db):
    client, _, _ = _setup("ready@example.com")
    body = client.get("/apply/readiness").json()
    assert set(body) >= {"hunter", "email", "llm", "ready", "missing"}


def _applied_long_ago(user_id: int, result_id: int, notes: str = "") -> None:
    from persistence import adapt_sql, connect, record_application

    record_application(user_id, result_id, "manual", notes=notes)
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE analysis_results SET status_updated_at = ? WHERE id = ?"),
            ("2026-01-01T10:00:00+00:00", result_id),
        )


def _capture_followups(monkeypatch, ok: bool = True) -> list[dict]:
    import api.applying as applying

    sent: list[dict] = []
    monkeypatch.setattr(applying, "email_configured", lambda: True)
    monkeypatch.setattr(
        applying, "send_application_email", lambda **k: (sent.append(k) or ok, "boîte pleine")
    )
    return sent


def test_followup_is_reread_then_sent_once_to_the_known_recruiter(monkeypatch, sqlite_db):
    from persistence import save_result_recruiter_email

    sent = _capture_followups(monkeypatch)
    client, user, result_id = _setup("followup@example.com")
    user_id = int(user["id"])
    save_result_recruiter_email(user_id, result_id, "rh@acme.fr", "listing")
    _applied_long_ago(user_id, result_id, notes="Vu au salon")

    draft = client.get(f"/results/{result_id}/followup").json()
    assert draft["to_email"] == "rh@acme.fr"
    assert "Dev au sein de Acme" in draft["message"] and "Jane Doe" in draft["message"]
    assert sent == []

    body = {"message": "Mon texte relu", "to_email": "autre@example.com"}
    assert client.post(f"/results/{result_id}/followup", json=body).status_code == 200
    assert [(m["to_email"], m["body_text"], m["reply_to"]) for m in sent] == [
        ("rh@acme.fr", "Mon texte relu", "followup@example.com")
    ]
    stored = get_analysis_result(user_id, result_id)
    assert stored["application_status"] == "applied"
    assert stored["notes"].startswith("Vu au salon\nRelance envoyée le ")
    assert client.get("/applications/followups").json()["applications"] == []
    assert client.post(f"/results/{result_id}/followup", json=body).status_code == 409
    assert len(sent) == 1


def test_followup_without_recruiter_address_is_only_recorded(monkeypatch, sqlite_db):
    sent = _capture_followups(monkeypatch)
    client, user, result_id = _setup("copy@example.com")
    _applied_long_ago(int(user["id"]), result_id)

    assert client.get(f"/results/{result_id}/followup").json()["to_email"] == ""
    assert client.post(f"/results/{result_id}/followup", json={"message": "Bonjour"}).status_code == 400
    assert client.post(f"/results/{result_id}/followup", json={"send": False}).status_code == 200
    assert sent == []
    assert client.get("/applications/followups").json()["applications"] == []


def test_failed_followup_stays_to_do_and_others_cannot_send_it(monkeypatch, sqlite_db):
    from persistence import save_result_recruiter_email

    _capture_followups(monkeypatch, ok=False)
    client, user, result_id = _setup("down@example.com")
    save_result_recruiter_email(int(user["id"]), result_id, "rh@acme.fr", "listing")
    _applied_long_ago(int(user["id"]), result_id)

    assert client.post(f"/results/{result_id}/followup", json={"message": "Bonjour"}).status_code == 502
    assert len(client.get("/applications/followups").json()["applications"]) == 1
    other, _, _ = _setup("curious@example.com")
    assert other.get(f"/results/{result_id}/followup").status_code == 404
    assert other.post(f"/results/{result_id}/followup", json={"message": "x"}).status_code == 404


def test_a_note_does_not_restart_the_week_before_a_followup(sqlite_db):
    client, user, result_id = _setup("note@example.com")
    _applied_long_ago(int(user["id"]), result_id)
    client.patch(f"/applications/{result_id}", json={"status": "applied", "notes": "Rappeler lundi"})
    due = client.get("/applications/followups").json()["applications"]
    assert [entry["notes"] for entry in due] == ["Rappeler lundi"]
    client.patch(f"/applications/{result_id}", json={"status": "interview", "notes": "Rappeler lundi"})
    assert get_analysis_result(int(user["id"]), result_id)["status_updated_at"] > "2026-02"
