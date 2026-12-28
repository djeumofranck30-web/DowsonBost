"""A candidate blocked by the administrator, and the list of candidates read page by page."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from tests.test_company_api import (  # noqa: F401
    CANDIDATE, OFFER, Session, admin, approved, candidate, client, company,
)
from tests.test_reports import mails  # noqa: F401

REASONS = {"kind": "candidate", "measure": "block", "ground": "rules", "basis": "Informations exactes",
           "explanation": "Ce compte utilise le nom d'une autre personne."}
LOGIN = {"email": CANDIDATE["email"], "password": CANDIDATE["password"]}


def block(admin, user_id, code=200, **change):  # noqa: F811
    return admin("POST", "/api/admin/restrictions", {**REASONS, "target_id": str(user_id), **change}, code=code)


def test_blocked_candidate_is_signed_out_told_why_and_can_come_back(client, admin, candidate, mails, monkeypatch):  # noqa: F811
    monkeypatch.setenv("PRIVACY_CONTACT_EMAIL", "contact@example.com")
    user_id = candidate.user["id"]
    block(admin, user_id, code=400, explanation="")
    assert candidate("GET", "/users/me")["email"] == LOGIN["email"]

    [decision] = block(admin, user_id)["reports"]
    assert (decision["status"], decision["can_restore"]) == ("removed", True)
    assert "contact@example.com" in candidate("GET", "/users/me", code=401)["detail"]
    refused = client.post("/auth/login", json=LOGIN)
    assert refused.status_code == 401 and "bloqué" in refused.json()["detail"]
    # Someone who does not know the password learns nothing.
    assert "bloqué" not in client.post("/auth/login", json={**LOGIN, "password": "Wrong123!"}).json()["detail"]
    assert client.post("/auth/register", json=CANDIDATE).status_code == 400
    [(email, _subject, text)] = mails
    assert email == LOGIN["email"]
    for part in (REASONS["basis"], REASONS["explanation"], "contact@example.com", "justice"):
        assert part in text
    block(admin, user_id, code=409)

    listed = admin("GET", "/api/admin/users?blocked=true")
    assert [row["id"] for row in listed["users"]] == [user_id] and listed["users"][0]["blocked_at"]
    mails.clear()
    [decision] = admin("POST", f"/api/admin/users/{user_id}/unblock")["reports"]
    assert decision["status"] == "restored"
    assert len(mails) == 1
    assert Session(client, LOGIN["email"])("GET", "/users/me")["full_name"] == CANDIDATE["full_name"]
    assert admin("GET", "/api/admin/users?blocked=true")["users"] == []
    admin("POST", f"/api/admin/users/{user_id}/unblock", code=409)


def test_account_blocked_long_ago_can_be_unblocked(client, admin, candidate):  # noqa: F811
    """The decision itself is deleted after a year."""
    from database import connect

    block(admin, candidate.user["id"])
    with connect() as conn:
        conn.execute("DELETE FROM content_reports")
    admin("POST", f"/api/admin/users/{candidate.user['id']}/unblock")
    candidate("GET", "/users/me")


def test_google_does_not_open_a_blocked_account(admin, candidate):  # noqa: F811
    from auth import AccountBlocked, open_session

    block(admin, candidate.user["id"])
    with pytest.raises(AccountBlocked):
        open_session(candidate.user["id"])


def test_only_candidates_are_blocked_and_nobody_can_report_an_account(client, admin, approved, candidate):  # noqa: F811
    block(admin, approved.user["id"], code=404)
    approved("GET", "/users/me")
    body = {"kind": "candidate", "target_id": str(candidate.user["id"]), "reason": "scam", "good_faith": True,
            "details": "Ce compte est faux.", "name": "Paul Roy", "email": "paul@example.com"}
    assert client.post("/reports", json=body).status_code == 404


def test_blocked_candidate_gets_no_alert_and_is_hidden_from_companies(admin, approved, candidate):  # noqa: F811
    from database import connect
    from persistence import (
        get_users_due_for_analysis_digest, get_users_due_for_auto_search, get_users_due_for_followup_email,
        get_users_due_for_offer_watch,
    )
    from services.analysis_queue import enqueue_analysis_job
    from services.candidate_index import visible_candidates
    from services.companies import CompanyError
    from services.company_offer_alerts import _subscribers
    from services.company_offers import candidate_reachable
    from services.my_week import users_due_for_summary

    user_id, company_id = candidate.user["id"], approved.user["id"]
    with connect() as conn:
        conn.execute("UPDATE users SET visible_to_companies = 1 WHERE id = ?", (user_id,))
        conn.execute("DELETE FROM user_notification_settings")
        conn.execute(
            "INSERT INTO user_notification_settings (user_id, auto_search_enabled, watch_enabled,"
            " followup_emails_enabled, email_alerts_enabled, alert_frequency, company_offers_enabled,"
            " week_summary_enabled) VALUES (?, 1, 1, 1, 1, 'daily', 1, 1)",
            (user_id,),
        )
    assert enqueue_analysis_job(
        user_id, {}, job_provider="all", analysis_depth="standard", cv_fingerprint="cv", cv_text="CV"
    )[0]
    lists = (get_users_due_for_auto_search, get_users_due_for_offer_watch, get_users_due_for_followup_email,
             get_users_due_for_analysis_digest, _subscribers, lambda: users_due_for_summary(datetime.now(timezone.utc)),
             lambda: list(visible_candidates(company_id, OFFER)))
    assert [len(read()) for read in lists] == [1] * 7
    assert candidate_reachable(company_id, user_id)["id"] == user_id

    block(admin, user_id)
    assert [len(read()) for read in lists] == [0] * 7
    with pytest.raises(CompanyError):
        candidate_reachable(company_id, user_id)
    with connect() as conn:
        assert not conn.execute("SELECT 1 FROM analysis_jobs WHERE status = 'queued'").fetchone()


def test_candidates_are_listed_page_by_page_and_searched_everywhere(admin, monkeypatch):  # noqa: F811
    from database import connect

    monkeypatch.setattr("services.admin.CANDIDATES_PER_PAGE", 10)
    with connect() as conn:
        for number in range(25):
            conn.execute(
                "INSERT INTO users (full_name, email, password_hash, created_at, target_job_title) VALUES (?, ?, '', ?, ?)",
                (f"Personne {number:02}", f"p_{number:02}@example.com", f"2026-01-{number + 1:02}T00:00:00+00:00",
                 "Soudeuse 100%" if number == 3 else "Comptable"),
            )

    def names(query=""):
        answer = admin("GET", f"/api/admin/users?{query}")
        return [row["full_name"][-2:] for row in answer["users"]], answer["total"], answer["page"], answer["pages"]

    assert names() == ([f"{n:02}" for n in range(24, 14, -1)], 25, 1, 3)
    assert names("page=3")[0] == ["04", "03", "02", "01", "00"]
    assert names("page=9")[2] == 3  # the last page went away with its accounts
    # Found although it is on the last page, whatever the order of the words and the capitals.
    assert names("q=SOUDEUSE+personne") == (["03"], 1, 1, 1)
    assert names("q=100%25")[0] == ["03"]
    assert names("q=p_03")[0] == ["03"]
    assert names("q=p!03")[1] == 0


def test_support_search_reads_every_account(admin, approved, candidate, monkeypatch):  # noqa: F811
    monkeypatch.setattr("persistence.list_support_conversations.__kwdefaults__", {"limit": 1})
    found = lambda q: [row["email"] for row in admin("GET", f"/api/admin/support/conversations?q={q}")["conversations"]]  # noqa: E731
    assert len(found("")) == 1
    assert found("jeanne") == [CANDIDATE["email"]]
    assert found("acme") == ["rh@acme.fr"]
    assert found("personne") == []


def test_new_address_does_not_open_a_blocked_account(client, admin, candidate, monkeypatch):  # noqa: F811
    codes = {}
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr(
        "email_service.send_email_change_code", lambda to, code, **_: (codes.update({to: code}) or True, "")
    )
    monkeypatch.setattr("services.companies.send_mail", lambda *_, **__: True)
    monkeypatch.setattr("services.reports._mail", lambda *_: None)

    def ask(email):
        candidate("POST", "/users/me/email", {"email": email, "password": LOGIN["password"]})
        return {"code": codes[email]}

    candidate("POST", "/users/me/email/confirm", ask("new@example.com"))
    waiting = ask("third@example.com")
    block(admin, candidate.user["id"])
    # The code received before the block is useless, and both addresses stay closed.
    candidate("POST", "/users/me/email/confirm", waiting, code=401)
    candidate("POST", "/users/me/email", {"email": "other@example.com", "password": LOGIN["password"]}, code=401)
    for email in ("new@example.com", LOGIN["email"], "third@example.com"):
        assert client.post("/auth/login", json={**LOGIN, "email": email}).status_code == 401
    # Same answer as for a free address, so that nobody learns who is registered. It opens nothing.
    client.post("/auth/register", json={**CANDIDATE, "email": "new@example.com"})
    assert client.post("/auth/login", json={**LOGIN, "email": "new@example.com"}).status_code == 401
