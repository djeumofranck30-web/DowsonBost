"""The e-mail of Monday for the administrators, and their messages to the accounts that stopped coming."""

from __future__ import annotations

from datetime import timedelta

import services.admin_week as week
from tests.test_company_api import admin, candidate, client, company  # noqa: F401 - fixtures
from tests.test_company_week import MONDAY, _sql


def test_the_week_of_the_administrators(admin, company, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(week, "email_configured", lambda: True)
    monkeypatch.setattr(week, "send_alert_email", lambda to, *_a, **k: (sent.append((to, k["text_body"])) or True, ""))
    assert week.run_due_admin_week(MONDAY + timedelta(days=1)) == "waiting"  # a Tuesday
    _sql("UPDATE companies SET created_at = ?", (MONDAY - timedelta(days=2)).isoformat())
    assert week.run_due_admin_week(MONDAY) == "sent"
    [(_, text)] = sent
    assert "1 entreprise à valider" in text and "Nouvelles entreprises et écoles : 1" in text
    assert "signalement" not in text
    _sql("UPDATE admin_events SET created_at = ? WHERE kind = 'admin.week'", MONDAY.isoformat())
    assert week.run_due_admin_week(MONDAY + timedelta(hours=3)) == "waiting"
    assert week.run_due_admin_week(MONDAY + timedelta(days=7)) == "sent"


def test_a_message_of_the_administrator_leaves_by_email(admin, candidate, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr("email_service.send_alert_email", lambda to, *_a, **k: (sent.append((to, k["text_body"])) or True, ""))
    path = f"/api/admin/support/conversations/{candidate.user['id']}"
    admin("POST", path, {"body": "Bonjour, avez-vous {besoin} d'aide ?"})
    admin("POST", path, {"body": "Je complète."})
    [(to, text)] = sent  # not one for each line
    assert to == candidate.user["email"] and "Bonjour, avez-vous {besoin} d'aide ?" in text
    _sql("UPDATE support_messages SET created_at = '2020-01-01T00:00:00+00:00'")
    admin("POST", path, {"body": "Une nouvelle relance."})
    assert len(sent) == 2 and "Une nouvelle relance." in sent[1][1]
