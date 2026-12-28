"""First weeks in a new job: dates, private notes and the only e-mail."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from services import new_job
from tests.test_company_api import candidate, client  # noqa: F401 - fixtures

TODAY = date.today()
JOB = {"title": "Vendeuse", "company": "Atelier Nova", "contract": "cdi", "started_on": TODAY.isoformat(), "trial_end": (TODAY + timedelta(days=60)).isoformat()}


def _in(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


def test_follow_a_job(candidate):  # noqa: F811
    assert candidate("GET", "/me/new-job") == {"job": None}
    job = candidate("PUT", "/me/new-job", JOB)["job"]
    assert (job["title"], job["status"], job["steps"], job["moods"], job["ending"]) == ("Vendeuse", "employee", [], [], "")
    candidate("PUT", "/me/new-job/steps", {"step": "people", "done": True})
    assert candidate("PUT", "/me/new-job/steps", {"step": "contract", "done": True})["job"]["steps"] == ["contract", "people"]
    assert candidate("PUT", "/me/new-job/steps", {"step": "people", "done": False})["job"]["steps"] == ["contract"]
    candidate("POST", "/me/new-job/moods", {"mood": 2, "note": "Dur", "day": _in(0)})
    # A second one the same day replaces the first; the corrected dates keep all that was written.
    candidate("POST", "/me/new-job/moods", {"mood": 4, "note": " Mieux ", "day": _in(0)})
    job = candidate("PUT", "/me/new-job", {**JOB, "company": "Nova"})["job"]
    assert job["moods"] == [{"day": _in(0), "mood": 4, "note": "Mieux"}]
    assert (job["company"], job["steps"]) == ("Nova", ["contract"])
    assert candidate("GET", "/me/today")["new_job"]["title"] == "Vendeuse"
    assert candidate("PUT", "/me/new-job/ending", {"ending": "kept"})["job"]["ending"] == "kept"
    assert candidate("GET", "/me/today")["new_job"] is None
    assert candidate("DELETE", "/me/new-job") == {"job": None}
    candidate("PUT", "/me/new-job/steps", {"step": "people", "done": True}, code=404)


@pytest.mark.parametrize(
    "change", [{"started_on": "hier"}, {"started_on": _in(-900)}, {"trial_end": _in(-3)}, {"contract_end": _in(-3)}, {"title": "  "}]
)
def test_refused(candidate, change):  # noqa: F811
    candidate("PUT", "/me/new-job", {**JOB, **change}, code=400)


def test_mood_of_another_day(candidate):  # noqa: F811
    candidate("PUT", "/me/new-job", JOB)
    candidate("POST", "/me/new-job/moods", {"mood": 3, "day": _in(-20)}, code=400)


def test_one_reminder_a_week_before(candidate, monkeypatch):  # noqa: F811
    left = []
    answers = iter([False, True, True])
    monkeypatch.setattr(new_job, "email_configured", lambda: True)
    monkeypatch.setattr(new_job, "notify", lambda _id, kind, path, **values: left.append((kind, path, values)) or next(answers))
    candidate("PUT", "/me/new-job", {**JOB, "trial_end": _in(8)})
    assert new_job.run_due_trial_reminders() == {"sent": 0, "failed": 0}
    candidate("PUT", "/me/new-job", {**JOB, "trial_end": _in(7)})
    assert new_job.run_due_trial_reminders() == {"sent": 0, "failed": 1}
    assert new_job.run_due_trial_reminders() == {"sent": 1, "failed": 0}
    assert new_job.run_due_trial_reminders() == {"sent": 0, "failed": 0}
    assert left[0] == ("trial_end", "/nouveau-poste", {"title": "Vendeuse", "date": f"{TODAY + timedelta(days=7):%d/%m/%Y}"})
    # Moved: announced again. Refused or over: never.
    candidate("PUT", "/me/new-job", {**JOB, "trial_end": _in(5)})
    assert new_job.run_due_trial_reminders()["sent"] == 1
    candidate("PUT", "/me/new-job", {**JOB, "trial_end": _in(4), "remind": False})
    assert new_job.run_due_trial_reminders() == {"sent": 0, "failed": 0}
    candidate("PUT", "/me/new-job", {**JOB, "trial_end": _in(3)})
    candidate("PUT", "/me/new-job/ending", {"ending": "stopped"})
    assert new_job.run_due_trial_reminders() == {"sent": 0, "failed": 0}


def test_an_accepted_offer_starts_it(candidate):  # noqa: F811
    tracked = candidate("POST", "/applications/tracked", {"title": "Serveuse", "company": "Le Lys", "status": "offer"})
    assert tracked
    found = candidate("GET", "/me/today")["new_job"]
    assert (found["title"], found["company"], found["started_on"]) == ("Serveuse", "Le Lys", "")
