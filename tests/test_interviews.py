"""Interviews: dates proposed by the company, answer of the candidate, reminders by e-mail."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest

from database import connect
from services import companies, interviews
from tests.test_company_api import (  # noqa: F401 - fixtures
    COMPANY,
    OFFER,
    Session,
    admin,
    approved,
    candidate,
    client,
    company,
)

LANGUAGES = ("fr", "en", "de", "es", "it", "pt")


def moment(**delta) -> str:
    return (datetime.now(timezone.utc) + timedelta(**delta)).replace(second=0, microsecond=0).isoformat()


def plan(*slots: str, **changes) -> dict:
    return {
        "slots": list(slots), "duration": 45, "mode": "onsite", "place": "1 rue de la Paix, 75002 Paris",
        "note": "Demandez Rita", "timezone": "Europe/Paris", **changes,
    }


@pytest.fixture()
def outbox(monkeypatch):
    """Everything stops before the network."""
    sent: list[dict] = []
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    monkeypatch.setattr(interviews, "email_configured", lambda: True)
    monkeypatch.setattr(
        "email_service.send_alert_email",
        lambda to, subject, html, *, text_body, **_: sent.append({"to": to, "subject": subject, "text": text_body, "html": html}) or (True, ""),
    )
    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com")
    return sent


@pytest.fixture()
def application(approved, candidate, outbox):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)["id"]
    candidate("POST", f"/company-offers/{offer}/apply")
    [received] = approved("GET", f"/company/offers/{offer}/applications")["applications"]
    assert received["interview"] is None
    outbox.clear()
    return {"offer": offer, "path": f"/company/applications/{received['id']}/interview",
            "answer": f"/company-applications/{received['id']}/interview", "id": received["id"]}


def seen_by(session: Session) -> dict:
    [mine] = session("GET", "/company-applications")["applications"]
    return mine


def accept(approved, candidate, application, slot: str) -> None:  # noqa: F811
    approved("PUT", application["path"], plan(slot))
    candidate("POST", application["answer"], {"starts_at": slot})


def test_propose_then_accept(approved, candidate, application, outbox):  # noqa: F811
    first, second = moment(days=3), moment(days=4)
    approved("PUT", application["path"], plan(second, first))
    mine = seen_by(candidate)
    assert mine["status"] == "interview"
    assert (mine["interview"]["status"], mine["interview"]["slots"]) == ("proposed", [first, second])
    [mail] = outbox
    assert mail["to"] == "jeanne@example.com" and "Acme" in mail["text"]
    assert mail["text"].count("(Europe/Paris)") == 2 and "1 rue de la Paix" in mail["text"]
    assert "https://app.example.com/candidatures" in mail["text"]

    candidate("POST", application["answer"], {"starts_at": moment(days=9)}, code=400)  # not one of the dates
    candidate("POST", application["answer"], {"starts_at": second})
    [received] = approved("GET", f"/company/offers/{application['offer']}/applications")["applications"]
    assert (received["interview"]["status"], received["interview"]["starts_at"]) == ("accepted", second)
    assert outbox[1]["to"] == COMPANY["email"] and "Jeanne Martin" in outbox[1]["text"]
    assert f"https://app.example.com/offres/{application['offer']}" in outbox[1]["text"]
    candidate("POST", application["answer"], {"starts_at": first}, code=400)  # already answered


def test_the_agenda_of_the_company(approved, candidate, application, monkeypatch):  # noqa: F811
    def agenda() -> list[tuple]:
        return [(item["candidate"], item["interview"]["status"], item["over"]) for item in approved("GET", "/company/week")["agenda"]]

    slot = moment(days=3)
    approved("PUT", application["path"], plan(slot))
    assert agenda() == []  # no answer yet
    candidate("POST", application["answer"], {"starts_at": slot})
    assert agenda() == [("Jeanne Martin", "accepted", False)]
    assert interviews.agenda(approved.user["id"] + 1) == []  # another company
    decide = interviews.count_to_decide
    assert decide(approved.user["id"], datetime.now(timezone.utc)) == 0
    assert decide(approved.user["id"], datetime.now(timezone.utc) + timedelta(days=4)) == 1
    with monkeypatch.context() as later:
        later.setattr(interviews, "_AGENDA_HOURS", -24 * 4)  # as if four days had passed
        assert agenda() == [("Jeanne Martin", "accepted", True)]
        later.setattr(interviews, "_OUTCOME_DAYS", -4)  # too long ago
        assert agenda() == []
    candidate("POST", application["answer"], {"message": "Plutôt jeudi"})
    assert agenda() == [("Jeanne Martin", "declined", False)]
    approved("PATCH", f"/company/applications/{application['id']}", {"status": "rejected"})
    assert agenda() == []


def test_an_interview_that_took_place_is_not_cancelled(approved, candidate, application):  # noqa: F811
    accept(approved, candidate, application, moment(days=3))
    with connect() as conn:
        conn.execute("UPDATE company_interviews SET starts_at = '2026-01-05T09:00:00+00:00'")
    approved("PATCH", f"/company/applications/{application['id']}", {"status": "hired"})
    assert seen_by(candidate)["interview"]["status"] == "accepted"


def test_decline_then_new_dates_then_cancel(approved, candidate, application, outbox):  # noqa: F811
    slot = moment(days=3)
    accept(approved, candidate, application, slot)
    candidate("POST", application["answer"], {"message": "Plutôt jeudi <b>"})
    assert seen_by(candidate)["interview"]["starts_at"] is None
    assert "Plutôt jeudi" in outbox[-1]["text"] and "<b>" not in outbox[-1]["html"]
    approved("DELETE", application["path"], code=400)  # nothing to cancel
    approved("PUT", application["path"], plan(moment(days=5)))
    assert seen_by(candidate)["interview"]["answer"] == ""
    approved("DELETE", application["path"])
    assert seen_by(candidate)["interview"]["status"] == "cancelled"
    assert outbox[-1]["to"] == "jeanne@example.com" and "annulé" in outbox[-1]["subject"]
    candidate("POST", application["answer"], {"starts_at": moment(days=5)}, code=400)


@pytest.mark.parametrize(
    "body",
    [
        plan(moment(days=-1)),
        plan(moment(days=1), moment(days=500)),
        plan("2035-01-01T10:00"),  # no time zone
        plan("demain"),
        plan(moment(days=1), place=" "),
        plan(moment(days=1), mode="video", place="javascript:alert(1)"),
        plan(moment(days=1), mode="lunch"),
    ],
)
def test_refused_proposals(approved, application, outbox, body):  # noqa: F811
    approved("PUT", application["path"], body, code=400)
    assert outbox == []


def test_only_the_two_people_concerned(client, admin, approved, candidate, application, monkeypatch):  # noqa: F811
    monkeypatch.setattr("email_service.email_configured", lambda: False)  # no address to confirm
    other = {**COMPANY, "email": "rh@globex.fr", "name": "Globex", "registration_number": "55210055400013"}
    assert client.post("/auth/register-company", json=other).status_code == 200
    globex = Session(client, "rh@globex.fr")
    globex("PUT", application["path"], plan(moment(days=1)), code=403)
    admin("POST", f"/api/admin/companies/{globex.user['id']}/status", {"status": "approved"})
    globex("PUT", application["path"], plan(moment(days=1)), code=404)
    globex("DELETE", application["path"], code=404)
    candidate("PUT", application["path"], plan(moment(days=1)), code=403)
    approved("POST", application["answer"], {}, code=403)
    candidate("POST", application["answer"], {}, code=400)  # nothing proposed yet


def test_a_candidate_who_blocked_the_company_is_left_alone(approved, candidate, application, outbox):  # noqa: F811
    chat = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]})["id"]
    candidate("PUT", f"/me/company-conversations/{chat}/block", {"blocked": True})
    approved("PUT", application["path"], plan(moment(days=1)), code=403)
    assert outbox == []


@pytest.mark.parametrize("status", ["rejected", "hired"])
def test_the_end_of_an_application_cancels_its_interview(approved, candidate, application, outbox, status):  # noqa: F811
    accept(approved, candidate, application, moment(hours=20))
    approved("PATCH", f"/company/applications/{application['id']}", {"status": status})
    assert seen_by(candidate)["interview"]["status"] == "cancelled"
    approved("PUT", application["path"], plan(moment(days=1)), code=400)
    answered_long_ago()
    assert interviews.run_due_interview_reminders() == {"sent": 0, "failed": 0}


def test_withdrawing_tells_the_company_when_a_date_was_agreed(approved, candidate, application, outbox):  # noqa: F811
    accept(approved, candidate, application, moment(days=2))
    candidate("DELETE", f"/company-applications/{application['id']}")
    assert outbox[-1]["to"] == COMPANY["email"] and "retiré" in outbox[-1]["text"]
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM company_interviews").fetchone()["n"] == 0


def answered_long_ago() -> None:
    with connect() as conn:
        conn.execute("UPDATE company_interviews SET answered_at = '2020-01-01T00:00:00+00:00'")


def test_reminder_goes_once_to_each_side(approved, candidate, application, outbox, monkeypatch):  # noqa: F811
    accept(approved, candidate, application, moment(hours=20))
    outbox.clear()
    assert interviews.run_due_interview_reminders()["sent"] == 0  # just agreed
    answered_long_ago()
    with monkeypatch.context() as patch:
        patch.setattr("email_service.send_alert_email", lambda *a, **k: (False, "down"))
        assert interviews.run_due_interview_reminders() == {"sent": 0, "failed": 2}
    assert interviews.run_due_interview_reminders() == {"sent": 2, "failed": 0}
    assert interviews.run_due_interview_reminders() == {"sent": 0, "failed": 0}
    assert {mail["to"] for mail in outbox} == {"jeanne@example.com", COMPANY["email"]}
    assert all("(Europe/Paris)" in mail["text"] and "Demandez Rita" in mail["text"] for mail in outbox)


def test_no_reminder_for_a_date_far_away_or_past(approved, candidate, application, outbox):  # noqa: F811
    accept(approved, candidate, application, moment(days=3))
    answered_long_ago()
    assert interviews.run_due_interview_reminders()["sent"] == 0
    with connect() as conn:
        conn.execute("UPDATE company_interviews SET starts_at = '2020-01-01T00:00:00+00:00'")
    assert interviews.run_due_interview_reminders()["sent"] == 0


@pytest.mark.parametrize("locale", LANGUAGES)
def test_emails_in_every_language(outbox, monkeypatch, locale):
    user = {"email": "j@example.com", "full_name": "Jeanne", "preferred_language": locale}
    monkeypatch.setattr(companies, "get_user_by_id", lambda _: user)
    interview = {
        "user_id": 1, "company_id": 2, "offer_id": 3, "company": "Acme", "candidate": "Jeanne", "title": "Dev",
        "slots_json": '["2027-07-05T08:00:00+00:00"]', "starts_at": None, "duration": 30, "mode": "phone", "place": "",
        "note": "Note", "answer": "Merci", "timezone": "Europe/Paris",
    }
    for kind in ("dates", "accepted", "declined", "cancelled", "withdrawn", "reminder"):
        assert interviews.tell("candidate", interview, kind)
        mail = outbox[-1]
        assert not re.search(r"interview[._][a-z]|\{", mail["subject"] + mail["text"])  # no missing translation
    assert "10:00" in outbox[0]["text"] and "2027" in outbox[0]["text"]  # summer time in Paris
    assert interviews.format_moment("2027-07-05T08:00:00+00:00", "../etc/passwd", locale).count("UTC") == 1


def test_date_in_french():
    assert interviews.format_moment("2027-01-05T09:00:00+00:00", "Europe/Paris", "fr") == (
        "mardi 5 janvier 2027 à 10:00 (Europe/Paris)"
    )
