"""Follow-up reminders: unanswered applications are announced once, by e-mail."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import services.followup_reminders as reminders
from database import adapt_sql, connect
from persistence import (
    get_analysis,
    save_analysis,
    save_notification_settings,
    update_application_status,
)
from test_token_savings import _user


def _set(sql: str, *params) -> None:
    with connect() as conn:
        conn.execute(adapt_sql(sql), params)


def _ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()


@pytest.fixture()
def world(sqlite_db, monkeypatch):
    """Four offers: applied 10 days ago, 2 days ago, answered, never applied."""
    user_id = _user("jane.followup@example.com")
    jobs = [
        {"title": f"Offre {i}", "company": "A&B", "url": f"https://example.com/{i}"}
        for i in range(4)
    ]
    analysis_id = save_analysis(
        user_id,
        {"results": [{"job": j, "match": {"score_correspondance": 80}} for j in jobs]},
        cv_fingerprint="fp",
    )
    ids = {r["job"]["title"][-1]: r["result_id"] for r in get_analysis(user_id, analysis_id)["results"]}
    for index, status, days in (("0", "applied", 10), ("1", "applied", 2), ("2", "rejected", 10)):
        update_application_status(user_id, ids[index], status)
        _set("UPDATE analysis_results SET status_updated_at = ? WHERE id = ?", _ago(days), ids[index])
    save_notification_settings(user_id, {"followup_emails_enabled": True})

    state = {"user_id": user_id, "ids": ids, "mails": [], "ok": True}

    def fake_send(to, subject, body, **_kwargs):
        state["mails"].append((to, subject, body))
        return state["ok"], ""

    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com")
    monkeypatch.setattr(reminders, "send_alert_email", fake_send)
    monkeypatch.setattr(reminders, "email_configured", lambda: True)
    return state


def test_only_unanswered_applications_are_announced_once(world):
    assert reminders.run_due_followup_reminders()["sent"] == 1
    ((to, subject, body),) = world["mails"]
    assert to == "jane.followup@example.com"
    assert "1 candidature" in subject
    assert "Offre 0" in body and "A&amp;B" in body and "10 jours" in body
    assert not any(f"Offre {i}" in body for i in (1, 2, 3))
    assert "https://app.example.com/candidatures" in body

    # A day later: the same application is not announced again, a newly due one is.
    _set("UPDATE analysis_results SET followup_sent_at = ? WHERE id = ?", _ago(2), world["ids"]["0"])
    assert reminders.run_due_followup_reminders()["nothing"] == 1
    _set("UPDATE analysis_results SET status_updated_at = ? WHERE id = ?", _ago(8), world["ids"]["1"])
    assert reminders.run_due_followup_reminders()["sent"] == 1
    assert "Offre 1" in world["mails"][-1][2] and "Offre 0" not in world["mails"][-1][2]


def test_at_most_one_reminder_a_day(world):
    reminders.run_due_followup_reminders()
    _set("UPDATE analysis_results SET status_updated_at = ? WHERE id = ?", _ago(8), world["ids"]["1"])
    assert sum(reminders.run_due_followup_reminders().values()) == 0
    assert len(world["mails"]) == 1


def test_failed_email_is_sent_again_later(world):
    world["ok"] = False
    assert reminders.run_due_followup_reminders()["failed"] == 1
    world["ok"] = True
    assert reminders.run_due_followup_reminders()["sent"] == 1


def test_nothing_is_sent_when_disabled(world):
    save_notification_settings(world["user_id"], {"followup_emails_enabled": False})
    assert sum(reminders.run_due_followup_reminders().values()) == 0
    assert world["mails"] == []
