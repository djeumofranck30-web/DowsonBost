"""« Ma semaine »: what is counted, and the summary of Monday, only with something new."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import services.my_week as week
from database import adapt_sql, connect
from persistence import list_dashboard_results, save_analysis, update_application_status
from tests.test_company_api import (  # noqa: F401
    OFFER, admin, approved, candidate, client, company,
)

# A Monday, 9 a.m. in Paris.
MONDAY = datetime(2026, 12, 7, 8, tzinfo=timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat()


def _set(sql: str, *params) -> None:
    with connect() as conn:
        conn.execute(adapt_sql(sql), params)


@pytest.fixture()
def world(candidate, monkeypatch):  # noqa: F811
    """``analyse(day, *scores)`` returns the numbers of the offers, by score."""
    user_id = int(candidate.user["id"])
    mails: list[tuple[str, str]] = []
    pushed: list[tuple] = []
    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com")
    monkeypatch.setattr(week, "email_configured", lambda: True)
    monkeypatch.setattr(
        week, "send_alert_email", lambda to, subject, html, **k: (mails.append((subject, k["text_body"])) or True, "")
    )
    monkeypatch.setattr(week.push, "send", lambda *args, **_k: pushed.append(args) or True)

    def analyse(day: datetime, *scores: int, name: str = "Offre") -> dict[int, int]:
        jobs = [
            {"job": {"title": f"{name} {s}", "company": "Acme", "url": f"https://example.com/{name}/{s}"},
             "match": {"score_correspondance": s}}
            for s in scores
        ]
        analysis_id = save_analysis(user_id, {"results": jobs}, cv_fingerprint="fp")
        _set("UPDATE analyses SET created_at = ? WHERE id = ?", _iso(day), analysis_id)
        return {r["score"]: r["result_id"] for r in list_dashboard_results(user_id, analysis_id=analysis_id)}

    return {"id": user_id, "mails": mails, "pushed": pushed, "analyse": analyse}


def _apply(user_id: int, result_id: int, day: datetime) -> None:
    update_application_status(user_id, result_id, "applied")
    _set("UPDATE analysis_results SET applied_at = ?, status_updated_at = ? WHERE id = ?", _iso(day), _iso(day), result_id)


def test_the_week_starts_on_monday_in_paris():
    assert week.week_start(datetime(2027, 1, 3, 22, 59, tzinfo=timezone.utc)).day == 28
    assert week.week_start(datetime(2027, 1, 3, 23, 1, tzinfo=timezone.utc)).day == 4
    # The clocks change on the last Sunday of March: midnight stays midnight.
    assert week.week_start(datetime(2027, 3, 28, 12, tzinfo=timezone.utc)).isoformat() == "2027-03-22T00:00:00+01:00"


def test_an_application_counts_once_the_week_it_is_sent(world):
    ids = world["analyse"](MONDAY, 90, 80, 70)
    _apply(world["id"], ids[90], MONDAY - timedelta(days=3))
    _apply(world["id"], ids[80], MONDAY)
    this_week = (_iso(MONDAY - timedelta(hours=9)), _iso(MONDAY + timedelta(days=6)))
    assert week.progress(world["id"], *this_week) == {"sent": 1, "answers": 0, "interviews": 0}

    # An answer to an older application is of this week, the application is not.
    update_application_status(world["id"], ids[90], "interview")
    _set("UPDATE analysis_results SET status_updated_at = ? WHERE id = ?", _iso(MONDAY), ids[90])
    # Refused without having applied: not an answer.
    update_application_status(world["id"], ids[70], "rejected")
    _set("UPDATE analysis_results SET status_updated_at = ? WHERE id = ?", _iso(MONDAY), ids[70])
    assert week.progress(world["id"], *this_week) == {"sent": 1, "answers": 1, "interviews": 1}

    update_application_status(world["id"], ids[80], "saved")  # marked by mistake
    assert week.progress(world["id"], *this_week)["sent"] == 0


def test_the_page_shows_the_goal_and_what_is_new(world, candidate, approved):  # noqa: F811
    assert candidate("GET", "/me/week")["goal"] == 0
    assert candidate("PUT", "/me/week", {"goal": 5})["goal"] == 5
    now = datetime.now(timezone.utc)
    world["analyse"](now, 90, 85, 40)
    world["analyse"](now, 90)  # the same offer again
    offer = approved("POST", "/company/offers", OFFER)["id"]
    answer = candidate("GET", "/me/week")
    assert (answer["found_offers"], answer["company_offers"], answer["sent"]) == (2, 1, 0)

    candidate("POST", f"/company-offers/{offer}/apply", {"message": ""})
    answer = candidate("PUT", "/me/week", {"summary": True})
    assert (answer["goal"], answer["summary"], answer["company_offers"], answer["sent"]) == (5, True, 0, 1)
    # The page of the alerts and the card write the same choice, and the goal stays.
    settings = candidate("GET", "/me/notifications")
    assert settings["week_summary_enabled"] is True
    candidate("PUT", "/me/notifications", {**settings, "week_summary_enabled": False})
    answer = candidate("GET", "/me/week")
    assert (answer["goal"], answer["summary"]) == (5, False)
    candidate("PUT", "/me/week", {"goal": 51}, code=422)


def test_the_summary_leaves_once_on_monday_morning(world):
    world["analyse"](MONDAY - timedelta(days=2), 90, 50)
    week.save_week(world["id"], goal=5, summary=True)
    assert week.run_due_week_summaries(MONDAY - timedelta(days=1))["sent"] == 0  # Sunday
    assert week.run_due_week_summaries(MONDAY - timedelta(hours=3))["sent"] == 0  # 6 a.m.
    assert week.run_due_week_summaries(MONDAY) == {"sent": 1, "nothing": 0, "failed": 0}
    ((subject, text),) = world["mails"]
    assert "semaine" in subject
    assert "candidatures envoyées : 0. Votre objectif : 5." in text
    assert "Offre 90" in text and "Offre 50" not in text
    assert "https://app.example.com/alertes" in text  # how to stop it
    assert week.run_due_week_summaries(MONDAY + timedelta(hours=1))["sent"] == 0
    assert week.run_due_week_summaries(MONDAY + timedelta(days=7)) == {"sent": 0, "nothing": 1, "failed": 0}


def test_no_summary_without_news_even_with_an_old_follow_up(world):
    ids = world["analyse"](MONDAY - timedelta(days=30), 90, 80)
    week.save_week(world["id"], goal=5, summary=True)
    _apply(world["id"], ids[90], MONDAY - timedelta(days=20))
    assert week.run_due_week_summaries(MONDAY)["nothing"] == 1
    # Sent ten days ago: it has become due during the week.
    _apply(world["id"], ids[80], MONDAY - timedelta(days=10))
    _set("UPDATE user_notification_settings SET last_week_summary_at = NULL")
    assert week.run_due_week_summaries(MONDAY)["sent"] == 1
    assert "2 candidature(s) à relancer" in world["mails"][0][1]


def test_nobody_is_written_to_without_asking_and_a_failure_is_tried_again(world, monkeypatch):
    world["analyse"](MONDAY - timedelta(days=2), 90)
    assert sum(week.run_due_week_summaries(MONDAY).values()) == 0
    week.save_week(world["id"], summary=True)
    monkeypatch.setattr(week, "send_alert_email", lambda *_a, **_k: (False, "down"))
    assert week.run_due_week_summaries(MONDAY)["failed"] == 1
    assert [user_id for user_id, *_ in week.users_due_for_summary(MONDAY)] == [world["id"]]


def test_the_notification_alone_is_enough(world, monkeypatch):
    monkeypatch.setattr(week, "email_configured", lambda: False)
    world["analyse"](MONDAY - timedelta(days=2), 90)
    _set(
        "INSERT INTO push_devices (endpoint, user_id, p256dh, auth, password_mark, week, created_at)"
        " VALUES ('https://fcm.googleapis.com/x', ?, '', '', '', 1, '')",
        world["id"],
    )
    assert week.run_due_week_summaries(MONDAY)["sent"] == 1
    assert world["mails"] == []
    ((user_id, choice, _title, text, path),) = world["pushed"]
    assert (user_id, choice, text, path) == (world["id"], "week", "1 nouvelle(s) offre(s)", "/")
