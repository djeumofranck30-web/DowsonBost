"""Document generation and automatic e-mail application routes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from auth import authenticate_user, register_user
from persistence import connect, get_analysis_result, list_dashboard_results, save_analysis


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


MATCH = {
    "score_correspondance": 80,
    "analyse_competences": {"presentes": ["Python"], "offre_technos": ["Python", "Kubernetes", "Go"]},
}
SCREEN = {"cover_letter_text": "Lettre relue", "adapted_cv_text": "CV relu", "to_email": "rh@acme.fr"}


def _capture_applications(monkeypatch, **outcome) -> list[dict]:
    """Service in place of the real sending; returns what it is asked to send."""
    import api.applying as applying

    sent: list[dict] = []

    def fake_submit(_cv, _job, match, _profile, **kwargs):
        sent.append({**kwargs, "match": match})
        return {"success": True, "method": "email", "apply_email": kwargs["recipient"], **outcome}

    monkeypatch.setattr(applying, "submit_application_automatically", fake_submit)
    return sent


def _ready_to_send(email: str, address: str = "rh@acme.fr"):
    from persistence import save_confirmed_skills, save_result_recruiter_email

    client, user, result_id = _setup(email)
    save_confirmed_skills(int(user["id"]), result_id, [])
    if address:
        save_result_recruiter_email(int(user["id"]), result_id, address, "listing")
    return client, int(user["id"]), result_id


def test_documents_wait_for_the_answer_about_missing_skills(monkeypatch, sqlite_db):
    import api.applying as applying
    from persistence import save_result_match

    seen = []

    def fake_documents(cv_text, job, match, profile, **kwargs):
        seen.append((cv_text, profile.get("full_name"), kwargs["confirmed_skills"], kwargs["adapted_cv_text"]))
        return "Lettre pour Acme", "CV adapté"

    monkeypatch.setattr(applying, "ensure_application_documents", fake_documents)
    client, user, result_id = _setup("docs@example.com")
    save_result_match(int(user["id"]), result_id, MATCH)
    url = f"/results/{result_id}"

    assert client.post(f"{url}/skills").json() == {"to_confirm": ["Kubernetes", "Go"], "confirmed": []}
    assert client.post(f"{url}/documents/generate", json={}).status_code == 409
    assert seen == []

    # A skill the offer does not ask for cannot be slipped in.
    res = client.post(f"{url}/documents/generate", json={"confirmed_skills": ["Go", "Cobol"]})
    assert res.status_code == 200, res.text
    assert res.json() == {"cover_letter_text": "Lettre pour Acme", "adapted_cv_text": "CV adapté"}
    assert seen == [("CV de Jane : Python, Django", "Jane Doe", ["Go"], None)]
    stored = get_analysis_result(int(user["id"]), result_id)
    assert (stored["cover_letter_text"], stored["confirmed_skills"]) == ("Lettre pour Acme", ["Go"])
    assert client.post(f"{url}/skills").json()["confirmed"] == ["Go"]

    # Another answer never reuses the documents written for the first one.
    client.post(f"{url}/documents/generate", json={"confirmed_skills": []})
    assert seen[-1][2:] == ([], None)


def test_the_recipient_is_shown_with_its_origin_before_sending(monkeypatch, sqlite_db):
    import api.applying as applying

    sent = _capture_applications(monkeypatch)
    client, user_id, result_id = _ready_to_send("recipient@example.com", address="")
    monkeypatch.setattr(applying, "find_apply_email", lambda *a, **k: ("contact@acme.fr", "page"))
    assert client.post(f"/results/{result_id}/recipient").json() == {
        "email": "contact@acme.fr", "source": "page", "same_company": "",
    }
    assert sent == []
    assert client.post(f"/results/{result_id}/apply", json=SCREEN).status_code == 409  # not the address shown
    assert sent == []
    body = {**SCREEN, "to_email": "contact@acme.fr"}
    assert client.post(f"/results/{result_id}/apply", json=body).status_code == 200
    assert sent[0]["recipient"] == "contact@acme.fr"


def test_what_was_reread_is_sent_once_and_the_notes_stay(monkeypatch, sqlite_db):
    sent = _capture_applications(monkeypatch)
    client, user_id, result_id = _ready_to_send("apply@example.com")
    client.patch(f"/applications/{result_id}", json={"status": "saved", "notes": "Vu au salon"})

    res = client.post(f"/results/{result_id}/apply", json=SCREEN)
    assert res.status_code == 200, res.text
    assert (sent[0]["cover_letter_text"], sent[0]["adapted_cv_text"]) == ("Lettre relue", "CV relu")
    stored = get_analysis_result(user_id, result_id)
    assert (stored["application_status"], stored["application_method"]) == ("applied", "auto_email")
    assert stored["cover_letter_text"] == "Lettre relue"
    assert stored["notes"].startswith("Vu au salon\nCandidature envoyée à rh@acme.fr le ")

    # Neither another click nor a status put back to "new" sends it again.
    assert client.post(f"/results/{result_id}/apply", json=SCREEN).status_code == 409
    client.patch(f"/applications/{result_id}", json={"status": "new", "notes": ""})
    client.post("/applications", json={"result_id": result_id, "status": "applied"})
    client.patch(f"/applications/{result_id}", json={"status": "new", "notes": ""})
    assert client.post(f"/results/{result_id}/apply", json=SCREEN).status_code == 409
    assert client.post(f"/results/{result_id}/recipient").status_code == 409
    assert len(sent) == 1


def test_two_requests_at_once_send_one_application(sqlite_db):
    from persistence import claim_application_sending, release_application_sending

    _, user_id, result_id = _ready_to_send("twice@example.com")
    assert claim_application_sending(user_id, result_id)
    assert not claim_application_sending(user_id, result_id)
    release_application_sending(user_id, result_id)
    assert claim_application_sending(user_id, result_id)


def test_applications_by_email_are_limited_per_candidate_and_per_day(monkeypatch, sqlite_db):
    import api.applying as applying
    from persistence import count_daily_sendings, reserve_daily_sending

    sent = _capture_applications(monkeypatch)
    monkeypatch.setenv("DAILY_APPLICATIONS_LIMIT", "2")
    client, user_id, result_id = _ready_to_send("limit@example.com")
    url = f"/results/{result_id}"

    # A sending that fails does not count.
    _capture_applications(monkeypatch, success=False)
    assert client.post(f"{url}/apply", json=SCREEN).json()["success"] is False
    assert count_daily_sendings(user_id) == 0

    assert reserve_daily_sending(user_id, 2) and reserve_daily_sending(user_id, 2)
    assert reserve_daily_sending(user_id, 2) is None
    sent = _capture_applications(monkeypatch)
    monkeypatch.setattr(applying, "find_apply_email", lambda *a, **k: ("rh@acme.fr", "page"))
    for path in ("recipient", "apply"):
        refused = client.post(f"{url}/{path}", json=SCREEN)
        assert refused.status_code == 429 and "2 candidatures" in refused.json()["detail"]
    assert sent == []

    # Someone else is not blocked, and the refused offer can be sent the next day.
    other, other_id, other_result = _ready_to_send("limit2@example.com")
    assert other.post(f"/results/{other_result}/apply", json=SCREEN).status_code == 200
    with connect() as conn:
        conn.execute("UPDATE application_sendings SET sent_at = '2020-01-01' WHERE user_id = ?", (user_id,))
    assert client.post(f"{url}/apply", json=SCREEN).status_code == 200
    assert count_daily_sendings(user_id) == count_daily_sendings(other_id) == 1


def test_nothing_is_sent_without_documents_reread_and_skills_confirmed(monkeypatch, sqlite_db):
    from persistence import save_result_recruiter_email

    sent = _capture_applications(monkeypatch)
    client, user, result_id = _setup("old@example.com")
    save_result_recruiter_email(int(user["id"]), result_id, "rh@acme.fr", "listing")
    assert client.post(f"/results/{result_id}/apply", json={"to_email": "rh@acme.fr"}).status_code == 400
    # Documents written before the candidate was asked about the missing skills.
    assert client.post(f"/results/{result_id}/apply", json=SCREEN).status_code == 409
    assert sent == []


def test_a_prepared_file_becomes_a_manual_application_once_sent(monkeypatch, sqlite_db):
    _capture_applications(monkeypatch, method="prepared")
    client, user_id, result_id = _ready_to_send("prepared@example.com", address="")
    assert client.post(f"/results/{result_id}/apply", json={**SCREEN, "to_email": ""}).status_code == 200
    stored = get_analysis_result(user_id, result_id)
    assert (stored["application_status"], stored["application_method"]) == ("saved", "auto_prepared")
    client.patch(f"/applications/{result_id}", json={"status": "applied", "notes": ""})
    assert get_analysis_result(user_id, result_id)["application_method"] == "manual"


def test_the_pdf_does_not_print_an_unconfirmed_skill_in_its_title(monkeypatch, sqlite_db):
    import api.applying as applying
    from persistence import save_result_match

    printed = []
    monkeypatch.setattr(
        applying, "application_document", lambda *a, **k: printed.append(k["match"]) or ("cv.pdf", b"%PDF", "application/pdf")
    )
    client, user, result_id = _setup("pdf@example.com")
    save_result_match(int(user["id"]), result_id, {**MATCH, "titre_cv_recommande": "Dev Kubernetes"})
    assert client.post(f"/results/{result_id}/documents/pdf", json={"kind": "cv", "text": "CV"}).status_code == 200
    assert printed[0]["titre_cv_recommande"] == "Dev"


def test_marking_an_offer_as_applied_keeps_its_notes(sqlite_db):
    client, user, result_id = _setup("keep@example.com")
    client.patch(f"/applications/{result_id}", json={"status": "new", "notes": "Contact : Léa"})
    client.post("/applications", json={"result_id": result_id, "channel": "manual", "status": "applied"})
    assert get_analysis_result(int(user["id"]), result_id)["notes"] == "Contact : Léa"


def test_failed_send_can_be_tried_again(monkeypatch, sqlite_db):
    sent = _capture_applications(monkeypatch, success=False, method="email_failed", message="boîte pleine")
    client, user_id, result_id = _ready_to_send("fail@example.com")
    for _ in range(2):
        res = client.post(f"/results/{result_id}/apply", json=SCREEN)
        assert (res.status_code, res.json()["success"]) == (200, False)
    assert len(sent) == 2
    assert get_analysis_result(user_id, result_id)["application_status"] == "new"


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
    assert "« Dev » au sein de Acme" in draft["message"] and "Jane Doe" in draft["message"]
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
