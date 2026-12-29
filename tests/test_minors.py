"""Age at the sign-up, agreement of a parent, and the AI service of a minor."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api.main import app
from auth import delete_user_account, get_user_by_email, get_user_by_id, register_user
from database import adapt_sql, connect
from services import minors
from services.analysis_queue import enqueue_analysis_job, get_active_analysis_job
from services.data_retention import purge_old_data
from services.gdpr_export import export_user_data

TEEN, PARENT = "lea.martin@gmail.com", "sophie.martin@example.com"
client = TestClient(app)


def _born(years: int, days: int = 0) -> str:
    """Date of birth of somebody who had their ``years``th birthday ``days`` days ago."""
    today = minors._today() - timedelta(days=days)
    try:
        return today.replace(year=today.year - years).isoformat()
    except ValueError:  # 29 February
        return today.replace(year=today.year - years, day=28).isoformat()


def _sign_up(birth_date: str, email: str = TEEN) -> tuple[int, dict[str, str]]:
    body = {"full_name": "Léa Martin", "email": email, "password": "Secret123!", "birth_date": birth_date}
    answer = client.post("/auth/register", json=body)
    assert answer.status_code == 200, answer.text
    with connect() as conn:
        conn.execute("UPDATE users SET email_verified = 1")
    token = client.post("/auth/login", json={"email": email, "password": "Secret123!"}).json()["access_token"]
    return int(get_user_by_email(email)["id"]), {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def mails(sqlite_db, monkeypatch):
    """(address, kind, path) of each e-mail."""
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr("auth.remember_signup", lambda *_: False)

    def send(email, _name, _language, kind, path, _values, *_args, **_kwargs):
        sent.append((email, kind, path))
        return True

    monkeypatch.setattr(minors, "send_mail", send)
    return sent


def _token(mails) -> str:
    return next(path for _, kind, path in reversed(mails) if kind == "parent_ask").partition("#")[2]


def _agree(mails, headers) -> str:
    assert client.post("/me/parental-consent", json={"parent_email": PARENT}, headers=headers).status_code == 200
    token = _token(mails)
    answer = client.post("/parental-consent/answer", json={"token": token, "agree": True, "parent_name": "Sophie Martin"})
    assert answer.status_code == 200, answer.text
    return token


@pytest.mark.parametrize(("born", "today", "age"), [
    ("2008-02-29", "2026-02-28", 17), ("2008-02-29", "2026-03-01", 18), ("2009-05-31", "2027-05-30", 17), ("2009-05-31", "2027-05-31", 18),
])
def test_age(born, today, age):
    assert minors.age_on(date.fromisoformat(born), date.fromisoformat(today)) == age


def test_the_site_is_closed_before_16(mails):
    for born, ok in ((_born(16, -1), False), ("2009-13-45", False), ("2999-01-01", False), (_born(16), True)):
        body = {"full_name": "Léa Martin", "email": TEEN, "password": "Secret123!", "birth_date": born}
        assert (client.post("/auth/register", json=body).status_code == 200) is ok, born


def test_an_adult_uses_the_service_of_the_administrator(mails):
    user_id, headers = _sign_up(_born(18))
    assert client.get("/me/ai-access", headers=headers).json()["state"] == "open"
    assert minors.service_for(user_id) == ""
    assert minors.service_for(None) == ""
    assert client.post("/me/parental-consent", json={"parent_email": PARENT}, headers=headers).status_code == 409


def test_a_minor_waits_for_a_parent_then_only_uses_mistral(mails):
    user_id, headers = _sign_up(_born(18, -1))  # 18 tomorrow
    assert client.get("/me/ai-access", headers=headers).json()["state"] == "ask_parent"
    with pytest.raises(minors.AiClosed):
        minors.service_for(user_id)
    assert enqueue_analysis_job(user_id, {}, job_provider="all", analysis_depth="standard", cv_fingerprint="", cv_text="CV")[0] is None
    assert client.post("/me/interview-practices", json={"title": "Vendeuse"}, headers=headers).status_code == 403

    token = _agree(mails, headers)
    assert client.get("/me/ai-access", headers=headers).json()["state"] == "open"
    assert minors.service_for(user_id) == "mistral"
    # The copy lets the parent change their mind.
    assert [(to, kind) for to, kind, _ in mails[-2:]] == [(TEEN, "parent_granted"), (PARENT, "parent_granted_copy")]
    assert mails[-1][2] == f"/accord-parental#{token}"

    answer = client.post("/parental-consent/answer", json={"token": token, "agree": False})
    assert answer.json()["state"] == "withdrawn"
    with pytest.raises(minors.AiClosed):
        minors.service_for(user_id)
    count = len(mails)
    client.post("/parental-consent/answer", json={"token": token, "agree": False})
    assert len(mails) == count  # said twice, nobody is written to again


def test_the_18th_birthday_changes_everything_by_itself(mails, monkeypatch):
    user_id, headers = _sign_up(_born(18, -1))
    token = _agree(mails, headers)
    tomorrow = minors._today() + timedelta(days=1)
    monkeypatch.setattr(minors, "_today", lambda: tomorrow)
    assert minors.service_for(user_id) == ""
    assert client.post("/parental-consent/read", json={"token": token}).status_code == 410


def test_a_refusal_keeps_the_ai_closed_and_can_be_asked_again(mails):
    _, headers = _sign_up(_born(17))
    client.post("/me/parental-consent", json={"parent_email": PARENT}, headers=headers)
    first = _token(mails)
    assert client.post("/parental-consent/answer", json={"token": first, "agree": False}).json()["state"] == "refused"
    assert client.get("/me/ai-access", headers=headers).json()["state"] == "refused"
    _agree(mails, headers)
    assert client.get("/me/ai-access", headers=headers).json()["state"] == "open"
    # The older link no longer decides.
    assert client.post("/parental-consent/read", json={"token": first}).status_code == 404


def test_the_parent_is_somebody_else_and_is_not_flooded(mails):
    _, headers = _sign_up(_born(17))
    ask = lambda email: client.post("/me/parental-consent", json={"parent_email": email}, headers=headers).status_code  # noqa: E731
    assert ask("lea.martin+maman@gmail.com") == 400
    assert ask("leamartin@googlemail.com") == 400
    assert not mails
    assert ask(PARENT) == 200
    assert ask(PARENT) == 429


def test_an_agreement_needs_a_name_and_a_live_link(mails):
    _, headers = _sign_up(_born(17))
    client.post("/me/parental-consent", json={"parent_email": PARENT}, headers=headers)
    token = _token(mails)
    assert token not in client.get("/me/ai-access", headers=headers).text
    assert client.post("/parental-consent/answer", json={"token": token, "agree": True}).status_code == 400
    with connect() as conn:
        conn.execute("UPDATE parental_consents SET expires_at = '2020-01-01T00:00:00+00:00'")
    assert client.post("/parental-consent/answer", json={"token": token, "agree": True, "parent_name": "Sophie"}).status_code == 404
    assert client.get("/me/ai-access", headers=headers).json()["state"] == "ask_parent"
    purge_old_data()
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM parental_consents").fetchone()["n"] == 0


def test_an_e_mail_that_does_not_leave_changes_nothing(mails, monkeypatch):
    _, headers = _sign_up(_born(17))
    client.post("/me/parental-consent", json={"parent_email": PARENT}, headers=headers)
    monkeypatch.setattr(minors, "send_mail", lambda *_, **__: False)
    assert client.post("/me/parental-consent", json={"parent_email": "autre@example.com"}, headers=headers).status_code == 502
    assert client.get("/me/ai-access", headers=headers).json()["parent_email"] == PARENT


def test_an_account_from_before_says_its_age_once(mails):
    user_id, headers = _sign_up("")
    assert client.get("/me/ai-access", headers=headers).json()["state"] == "ask_age"
    with pytest.raises(minors.AiClosed):
        minors.service_for(user_id)
    assert client.put("/me/birth-date", json={"birth_date": _born(15)}, headers=headers).json()["state"] == "too_young"
    assert client.put("/me/birth-date", json={"birth_date": _born(30)}, headers=headers).status_code == 409
    minors.correct_birth_date(user_id, _born(30))  # by an administrator
    assert minors.service_for(user_id) == ""


def test_an_analysis_already_waiting_stops_when_the_agreement_ends(mails, monkeypatch):
    from services import analysis_worker

    user_id, headers = _sign_up(_born(17))
    token = _agree(mails, headers)
    job_id, error = enqueue_analysis_job(user_id, {}, job_provider="all", analysis_depth="standard", cv_fingerprint="", cv_text="CV")
    assert job_id, error
    client.post("/parental-consent/answer", json={"token": token, "agree": False})
    monkeypatch.setattr("services.pipeline.run_cv_analysis_pipeline", lambda *_, **__: pytest.fail("sent to the AI"))
    analysis_worker._run_claimed_job(get_active_analysis_job(user_id) | {"user_profile_json": "{}"})
    assert get_active_analysis_job(user_id) is None


def test_the_report_of_an_offer_leaves_the_account_bound(mails, monkeypatch):
    """The documents are written just after: without the account, a minor would go to the usual service."""
    from services import match_details
    from services.llm_usage import bind_usage_user_id, current_usage_user_id

    ok, message = register_user("Paul", "paul@example.com", "Secret123!", birth_date=_born(30))
    assert ok, message
    user_id = int(get_user_by_email("paul@example.com")["id"])
    monkeypatch.setattr(match_details, "get_analysis_apply_context", lambda *_: {"cv_text": "CV"})
    monkeypatch.setattr(match_details, "match_cv_to_job", lambda *_, **__: {"score_correspondance": 50})
    monkeypatch.setattr(match_details, "save_result_match", lambda *_, **__: None)
    bind_usage_user_id(user_id)
    match_details.ensure_match_details(user_id, {"match": {"details_pending": True}, "analysis_id": 1, "result_id": 1})
    assert current_usage_user_id() == user_id


def test_the_date_stays_out_of_the_profile_and_goes_with_the_account(mails):
    user_id, headers = _sign_up(_born(17))
    _agree(mails, headers)
    user = get_user_by_id(user_id)
    assert "birth_date" not in user  # this profile is stored with the analyses and read by the AI
    exported = export_user_data(user)
    assert exported["birth_date"] == _born(17)
    assert exported["parental_consents"][0]["parent_name"] == "Sophie Martin"
    assert delete_user_account(user_id)[0]
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM parental_consents").fetchone()["n"] == 0


def test_the_proof_ends_a_year_after_the_18th_birthday(mails):
    user_id, headers = _sign_up(_born(17))
    _agree(mails, headers)
    for years, left in ((18, 1), (20, 0)):
        with connect() as conn:
            conn.execute(adapt_sql("UPDATE users SET birth_date = ? WHERE id = ?"), (_born(years), user_id))
        purge_old_data(datetime.now(timezone.utc))
        with connect() as conn:
            assert conn.execute("SELECT COUNT(*) AS n FROM parental_consents").fetchone()["n"] == left


def test_only_mistral_receives_the_texts_of_a_minor(mails, monkeypatch):
    """Whatever the administrator chose, with or without a key of Mistral."""
    from services import ai_services, llm
    from services.llm_usage import bind_usage_user_id

    asked = []
    monkeypatch.setattr(llm, "_call_llm_backend", lambda provider, *_, **__: asked.append(provider) or "ok")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "a" * 50)
    ai_services.choose("groq", False)
    user_id, headers = _sign_up(_born(17))
    bind_usage_user_id(user_id)
    with pytest.raises(minors.AiClosed):
        llm.call_llm("s", "u")
    _agree(mails, headers)
    with pytest.raises(RuntimeError):
        llm.call_llm("s", "u")
    assert asked == []
    bind_usage_user_id(None)
    assert client.get("/meta/privacy").json()["ai_services"] == ["Groq"]

    bind_usage_user_id(user_id)
    monkeypatch.setenv("MISTRAL_API_KEY", "m" * 32)
    assert llm.call_llm("s", "u") == "ok"
    assert set(asked) == {"mistral"}
    bind_usage_user_id(None)
    asked.clear()
    assert llm.call_llm("s", "u") == "ok"  # everybody else
    assert set(asked) == {"groq"}
    assert client.get("/meta/privacy").json()["ai_services"] == ["Groq", "Mistral"]


def test_the_parent_reads_whether_mistral_reuses_the_texts(mails):
    from services import ai_services

    _, headers = _sign_up(_born(17))
    client.post("/me/parental-consent", json={"parent_email": PARENT}, headers=headers)
    read = lambda: client.post("/parental-consent/read", json={"token": _token(mails)}).json()["ai_training"]  # noqa: E731
    assert read() is True
    ai_services.say_no_training(True)
    assert read() is False
