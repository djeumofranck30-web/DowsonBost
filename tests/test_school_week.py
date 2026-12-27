"""The e-mail of Monday of a school."""

from __future__ import annotations

from datetime import timedelta

import pytest

import services.school_week as week
from tests.test_company_api import OFFER, admin, approved, candidate, client, company  # noqa: F401
from tests.test_company_week import MONDAY, NOW, _sql
from tests.test_schools import join, school  # noqa: F401


@pytest.fixture()
def mails(monkeypatch):
    sent: list[tuple[str, str]] = []
    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com")
    monkeypatch.setattr(week, "email_configured", lambda: True)
    monkeypatch.setattr(week, "send_alert_email", lambda to, subject, html, **k: (sent.append((to, k["text_body"])) or True, ""))
    # The offers and the agreements of the tests are always of this week.
    monkeypatch.setattr(week, "WEEK_DAYS", 365)
    return sent


def test_the_mail_of_monday_leaves_once_and_can_be_stopped(school, approved, candidate, mails):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "region": "Auvergne-Rhône-Alpes"})
    join(candidate, school, show_name=True)
    assert week.run_due_school_weeks(MONDAY + timedelta(days=1))["sent"] == 0  # a Tuesday
    assert week.run_due_school_weeks(MONDAY)["sent"] == 1
    assert week.run_due_school_weeks(MONDAY + timedelta(hours=3))["sent"] == 0
    ((to, text),) = mails
    assert to == "contact@cfa.fr" and OFFER["title"] in text
    assert f"https://app.example.com/emplois/{offer['id']}" in text
    assert "Nouvelles offres dans votre région : 1." in text and "Nouveaux élèves inscrits : 1." in text
    assert "contrat : " not in text  # nobody found yet
    assert candidate.user["full_name"] not in text
    assert school("GET", "/school/week")["summary"] is True
    school("PUT", "/school/week", {"summary": False})
    assert school("GET", "/school/week")["summary"] is False
    assert week.run_due_school_weeks(MONDAY + timedelta(days=7)) == {"sent": 0, "nothing": 0, "failed": 0}
    candidate("PUT", "/school/week", {"summary": True}, code=403)


def test_no_mail_without_news_nor_to_a_school_that_left(school, candidate, mails):  # noqa: F811
    assert week.run_due_school_weeks(MONDAY) == {"sent": 0, "nothing": 1, "failed": 0}
    join(candidate, school)
    _sql("UPDATE users SET last_login_at = ? WHERE id = ?", (NOW - timedelta(days=100)).isoformat(), school.user["id"])
    assert week.run_due_school_weeks(MONDAY + timedelta(days=7))["sent"] == 0
    assert mails == []
