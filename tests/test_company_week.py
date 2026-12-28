"""What a company has to do and its e-mail of Monday."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import services.company_week as week
from database import adapt_sql, connect
from tests.test_company_api import OFFER, Session, admin, approved, candidate, client, company  # noqa: F401

NOW = datetime.now(timezone.utc)
# The first Monday of a month, 9 a.m. in Paris, always ahead of the accounts just created.
MONDAY = next(
    day for n in range(1, 60)
    if (day := (NOW + timedelta(days=n)).replace(hour=8, minute=0, second=0, microsecond=0)).weekday() == 0 and day.day <= 7
)


def _sql(sql: str, *params) -> None:
    with connect() as conn:
        conn.execute(adapt_sql(sql), params)


def _kinds(session) -> dict[str, int]:
    return {task["kind"]: task["count"] for task in session("GET", "/company/week")["tasks"]}


@pytest.fixture()
def mails(monkeypatch):
    sent: list[tuple[str, str]] = []
    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com")
    monkeypatch.setattr(week, "email_configured", lambda: True)
    monkeypatch.setattr(week, "send_alert_email", lambda to, subject, html, **k: (sent.append((to, k["text_body"])) or True, ""))
    return sent


@pytest.fixture()
def offer(approved, candidate):  # noqa: F811
    candidate("PUT", "/me/visibility", {"visible": True})
    return approved("POST", "/company/offers", {**OFFER, "status": "published"})


def test_nothing_before_the_approval(company):  # noqa: F811
    assert company("GET", "/company/week")["tasks"] == []


def test_from_the_candidate_to_invite_to_the_answer(approved, candidate, offer):  # noqa: F811
    assert _kinds(approved) == {"invite": 1}
    candidate("POST", f"/company-offers/{offer['id']}/apply", {"message": ""})
    (task,) = approved("GET", "/company/week")["tasks"]
    assert (task["kind"], task["count"], task["offer_id"], task["title"]) == ("waiting", 1, offer["id"], OFFER["title"])
    (application,) = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"]
    approved("PATCH", f"/company/applications/{application['id']}", {"status": "shortlisted"})
    assert approved("GET", "/company/week")["tasks"] == []


def test_a_closed_offer_can_start_again(approved, offer):  # noqa: F811
    approved("PUT", f"/company/offers/{offer['id']}", {**OFFER, "status": "closed"})
    assert _kinds(approved) == {"restart": 1}


def test_the_mail_of_monday_leaves_once_and_can_be_stopped(approved, offer, mails):  # noqa: F811
    assert week.run_due_company_weeks(MONDAY + timedelta(days=1))["sent"] == 0  # a Tuesday
    assert week.run_due_company_weeks(MONDAY)["sent"] == 1
    assert week.run_due_company_weeks(MONDAY + timedelta(hours=3))["sent"] == 0
    ((to, text),) = mails
    assert to == "rh@acme.fr" and OFFER["title"] in text
    assert f"https://app.example.com/offres/{offer['id']}" in text
    approved("PUT", "/company/week", {"summary": False})
    assert approved("GET", "/company/week")["summary"] is False
    assert week.run_due_company_weeks(MONDAY + timedelta(days=7)) == {"sent": 0, "nothing": 0, "failed": 0}


def test_no_mail_without_anything_to_do_nor_to_a_company_that_left(approved, offer, candidate, mails):  # noqa: F811
    candidate("PUT", "/me/visibility", {"visible": False})
    assert week.run_due_company_weeks(MONDAY) == {"sent": 0, "nothing": 1, "failed": 0}
    candidate("PUT", "/me/visibility", {"visible": True})
    _sql("UPDATE users SET last_login_at = ? WHERE id = ?", (NOW - timedelta(days=100)).isoformat(), approved.user["id"])
    assert week.run_due_company_weeks(MONDAY + timedelta(days=7))["sent"] == 0
    assert mails == []


def test_the_results_of_the_week_are_worth_a_mail(client, admin, approved, candidate, offer, mails, monkeypatch):  # noqa: F811
    from tests.test_schools import SCHOOL

    assert client.post("/auth/register-school", json=SCHOOL).status_code == 200
    school = Session(client, SCHOOL["email"])
    status = f"/api/admin/schools/{school.user['id']}/status"
    admin("POST", status, {"status": "approved"})
    school("POST", "/school/shares", {"offer_id": offer["id"]})
    admin("POST", status, {"status": "refused"})
    nothing = {"applications": 0, "from_schools": 0, "followers": 0, "schools": 0}
    assert approved("GET", "/company/week")["results"] == nothing
    admin("POST", status, {"status": "approved"})
    candidate("POST", f"/company-offers/{offer['id']}/apply", {"message": ""})
    candidate("PUT", f"/me/followed-companies/{approved.user['id']}")
    results = approved("GET", "/company/week")["results"]
    assert results == {"applications": 1, "from_schools": 0, "followers": 1, "schools": 1}
    monkeypatch.setattr(week, "read_tasks", lambda *_: [])
    monkeypatch.setattr(week, "read_results", lambda *_: results)
    assert week.run_due_company_weeks(MONDAY)["sent"] == 1
    ((_, text),) = mails
    assert "Écoles qui ont partagé vos offres : 1" in text and "Rien d'autre n'attend Acme" in text
