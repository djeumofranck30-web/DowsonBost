"""Analysis summary e-mail: the chosen frequency decides when it leaves."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import services.analysis_digest as digest
from database import adapt_sql, connect
from persistence import get_notification_settings, save_analysis, save_notification_settings
from services import analysis_worker
from test_token_savings import _user


def _set(sql: str, *params) -> None:
    with connect() as conn:
        conn.execute(adapt_sql(sql), params)


def _ago(**delta) -> str:
    return (datetime.now(timezone.utc) - timedelta(**delta)).replace(microsecond=0).isoformat()


@pytest.fixture()
def world(sqlite_db, monkeypatch):
    user_id = _user("jane.digest@example.com")
    mails: list[str] = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr(digest, "email_configured", lambda: True)
    monkeypatch.setattr(
        "email_service.send_alert_email", lambda to, subject, body, **_k: (mails.append(body) or True, "")
    )

    def analyse(*scores, depth="standard", **ago):
        results = [
            {
                "job": {"title": f"Offre {s}", "company": "Acme", "url": f"https://example.com/{s}"},
                "match": {"score_correspondance": s},
            }
            for s in scores
        ]
        analysis_id = save_analysis(
            user_id, {"results": results}, cv_fingerprint="fp", analysis_depth=depth
        )
        _set("UPDATE analyses SET created_at = ? WHERE id = ?", _ago(**ago), analysis_id)

    def settings(frequency, **extra):
        save_notification_settings(
            user_id,
            {"email_alerts_enabled": True, "alert_min_score": 70, "alert_frequency": frequency, **extra},
        )

    return {"id": user_id, "mails": mails, "analyse": analyse, "settings": settings}


def test_daily_summary_groups_analyses_and_waits_a_day(world):
    world["settings"]("daily")
    world["analyse"](90, 50, hours=3)
    world["analyse"](90, 80, hours=2)
    world["analyse"](99, depth="alerte", hours=1)
    assert digest.run_due_analysis_digests()["sent"] == 1
    (body,) = world["mails"]
    assert body.count("Offre 90") == 1 and "Offre 80" in body
    assert "Offre 50" not in body  # under the minimum score
    assert "Offre 99" not in body  # already announced by the new-offer alert

    world["analyse"](85, minutes=0)
    assert sum(digest.run_due_analysis_digests().values()) == 0


def test_analysis_right_after_a_summary_is_in_the_next_one(world):
    world["settings"]("daily")
    world["analyse"](95, hours=30)
    world["analyse"](85, hours=24, minutes=10)
    _set("UPDATE user_notification_settings SET last_alert_sent_at = ?", _ago(hours=24, minutes=15))
    assert digest.run_due_analysis_digests()["sent"] == 1
    assert "Offre 85" in world["mails"][0] and "Offre 95" not in world["mails"][0]


def test_weekly_summary_waits_a_week(world):
    world["settings"]("weekly")
    world["analyse"](85, hours=1)
    _set("UPDATE user_notification_settings SET last_alert_sent_at = ?", _ago(days=6))
    assert sum(digest.run_due_analysis_digests().values()) == 0
    _set("UPDATE user_notification_settings SET last_alert_sent_at = ?", _ago(days=8))
    assert digest.run_due_analysis_digests()["sent"] == 1


def test_failed_summary_is_sent_again(world, monkeypatch):
    world["settings"]("daily")
    world["analyse"](85, hours=1)
    monkeypatch.setattr("email_service.send_alert_email", lambda *_a, **_k: (False, "down"))
    assert digest.run_due_analysis_digests()["failed"] == 1
    assert get_notification_settings(world["id"])["last_alert_sent_at"] is None


@pytest.mark.parametrize(("frequency", "sent"), [("after_search", 1), ("daily", 0), ("weekly", 0)])
def test_worker_only_writes_at_once_when_asked(world, frequency, sent):
    world["settings"](frequency, auto_search_daily_limit=12)
    offers = [
        {"job": {"title": f"Poste {i}", "url": f"https://example.com/p{i}"}, "match": {"score_correspondance": 90}}
        for i in range(20)
    ]
    analysis_worker._persist_success(
        {"user_id": world["id"], "cv_fingerprint": "fp"}, {"results": offers, "cv_text": "cv"}, []
    )
    assert len(world["mails"]) == sent
    if sent:
        assert world["mails"][0].count("/100</span>") == 12  # the number chosen by the candidate
