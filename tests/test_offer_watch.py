"""New-offer alert: only unseen offers are scored, good ones are e-mailed once."""

from __future__ import annotations

import pytest

import services.cv_analysis as cv_analysis
import services.offer_watch as watch
import services.pipeline as pipeline
from persistence import (
    get_analysis,
    get_notification_settings,
    get_users_due_for_offer_watch,
    list_analyses,
    save_analysis,
    save_notification_settings,
    upsert_active_cv_document,
)
from test_token_savings import _answer, _user


def _job(score: int, *, link: str = "") -> dict:
    return {
        "title": f"Data engineer {score}",
        "company": f"Acme {score}",
        "location": "Paris, France",
        "description": "CDI Data engineer Python SQL",
        "contract_type": "CDI",
        "url": link or f"https://example.com/{score}",
    }


@pytest.fixture()
def world(sqlite_db, monkeypatch):
    """A candidate with a CV, a fake job board, a fake AI and a fake mailbox."""
    state = {"jobs": [], "asked": [], "mails": [], "mail_ok": True, "searches": 0}
    user_id = _user("jane.watch@example.com")
    state["user_id"] = user_id
    upsert_active_cv_document(user_id, "fp", "CV Python SQL", {"mots_cles": ["Python"]})
    save_notification_settings(user_id, {"watch_enabled": True, "watch_min_score": 75})

    def fake_search(*_args, **_kwargs):
        state["searches"] += 1
        return {"jobs": [dict(job) for job in state["jobs"]]}

    def fake_direct(_provider, _system, user, **_kwargs):
        state["asked"].append(user)
        return _answer(user)

    def fake_send(to, subject, body, **_kwargs):
        state["mails"].append((to, subject, body))
        return state["mail_ok"], "" if state["mail_ok"] else "SMTP down"

    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com")
    monkeypatch.setattr(watch, "cached_search_jobs", fake_search)
    monkeypatch.setattr(cv_analysis, "call_llm_direct", fake_direct)
    monkeypatch.setattr(pipeline, "collect_parallel_llm_slots", lambda _n: [("gemini", "k1")])
    monkeypatch.setattr(watch, "send_alert_email", fake_send)
    monkeypatch.setattr(watch, "email_configured", lambda: True)
    return state


def _make_due(user_id: int) -> None:
    from database import connect

    with connect() as conn:
        conn.execute(
            "UPDATE user_notification_settings SET next_watch_at = '2020-01-01T00:00:00+00:00' "
            "WHERE user_id = ?",
            (user_id,),
        )


def _run(state) -> dict[str, int]:
    _make_due(state["user_id"])
    return watch.run_due_offer_watches()


def test_only_offers_at_the_threshold_are_announced(world):
    world["jobs"] = [_job(75), _job(90), _job(74)]
    assert _run(world)["sent"] == 1
    ((to, subject, body),) = world["mails"]
    assert to == "jane.watch@example.com"
    assert "2" in subject
    assert "Data engineer 90" in body and "Data engineer 75" in body
    assert "Data engineer 74" not in body
    saved = list_analyses(world["user_id"])[0]
    assert saved["analysis_depth"] == "alerte"
    assert f"https://app.example.com/analyse/{saved['id']}" in body
    assert len(get_analysis(world["user_id"], saved["id"])["results"]) == 2


def test_same_offers_are_neither_announced_nor_scored_twice(world):
    world["jobs"] = [_job(90), _job(40)]
    _run(world)
    asked = len(world["asked"])
    # The board gives a new tracking link to the same offer.
    world["jobs"] = [_job(90, link="https://example.com/90?se=xyz"), _job(40)]
    assert _run(world)["nothing"] == 1
    assert len(world["asked"]) == asked
    assert len(world["mails"]) == 1

    world["jobs"].append(_job(88))
    assert _run(world)["sent"] == 1
    assert world["asked"][-1].count("--- OFFRE") == 1
    assert "Data engineer 88" in world["mails"][-1][2]
    assert "Data engineer 90" not in world["mails"][-1][2]


def test_offers_of_an_earlier_analysis_are_not_new(world):
    save_analysis(
        world["user_id"],
        {"results": [{"job": _job(95), "match": {"score_correspondance": 95}}]},
        cv_fingerprint="fp",
    )
    world["jobs"] = [_job(95)]
    assert _run(world)["nothing"] == 1
    assert world["asked"] == [] and world["mails"] == []


def test_failed_email_is_retried_without_paying_again(world):
    world["jobs"] = [_job(90)]
    world["mail_ok"] = False
    assert _run(world)["failed"] == 1
    assert list_analyses(world["user_id"]) == []
    # Not retried at every pass of the scheduler.
    assert get_users_due_for_offer_watch() == []

    world["mail_ok"] = True
    asked = len(world["asked"])
    assert _run(world)["sent"] == 1
    assert len(world["asked"]) == asked


def test_unscored_offers_are_not_announced(world, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("429")

    monkeypatch.setattr(cv_analysis, "call_llm_direct", broken)
    save_notification_settings(world["user_id"], {"watch_enabled": True, "watch_min_score": 0})
    world["jobs"] = [_job(90)]
    assert _run(world)["nothing"] == 1
    assert world["mails"] == []


def test_nothing_is_spent_without_email_or_when_disabled(world, monkeypatch):
    world["jobs"] = [_job(90)]
    monkeypatch.setattr(watch, "email_configured", lambda: False)
    _run(world)
    monkeypatch.setattr(watch, "email_configured", lambda: True)
    save_notification_settings(world["user_id"], {"watch_enabled": False})
    assert get_users_due_for_offer_watch() == []
    assert sum(watch.run_due_offer_watches().values()) == 0
    assert world["searches"] == 0


def test_saving_other_settings_keeps_the_next_run_date(world):
    user_id = world["user_id"]
    world["jobs"] = []
    _run(world)
    planned = get_notification_settings(user_id)["next_watch_at"]
    save_notification_settings(user_id, {"watch_enabled": True, "watch_min_score": 60})
    settings = get_notification_settings(user_id)
    assert settings["next_watch_at"] == planned
    assert settings["watch_min_score"] == 60
    save_notification_settings(user_id, {"watch_enabled": True, "watch_interval_hours": 6})
    assert get_notification_settings(user_id)["next_watch_at"] < planned


def test_offer_text_cannot_inject_html_in_the_email():
    from email_service import build_alert_email

    body, text = build_alert_email(
        "Jane",
        "Dev",
        [{"score": 80, "job": {"title": "<img src=x>", "company": "A&B", "url": "javascript:alert(1)"}}],
        locale="fr",
    )
    assert "<img" not in body and "javascript:" not in body + text
    assert "A&amp;B" in body
