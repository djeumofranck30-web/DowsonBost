"""Students who find nothing, visits in companies, and the share at work after six and twelve months."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from database import adapt_sql, connect
from services import school_alerts, school_outcomes, school_students, school_visits
from tests.test_company_api import CANDIDATE, Session, admin, candidate, client, company  # noqa: F401 - fixtures
from tests.test_schools import join, school  # noqa: F401 - fixture

PLACE = {
    "company": "Boulangerie Martin", "city": "Lyon", "tutor_name": "Paul Martin", "tutor_role": "Gérant",
    "tutor_contact": "paul@example.org", "starts_on": date.today().isoformat(), "ends_on": "",
}


def ago(**wait):
    return (datetime.now(timezone.utc) - timedelta(**wait)).replace(microsecond=0).isoformat()


def change(sql, *values):
    with connect() as conn:
        conn.execute(adapt_sql(sql), values)


def one(school):  # noqa: F811
    return school("GET", "/school/students")["followed"][0]


def followed(student, school):  # noqa: F811
    join(student, school)
    student("PATCH", "/me/school", {"follow": True})


def more_students(client, school, count, **choice):  # noqa: F811
    sessions = []
    for number in range(count):
        email = f"eleve{number}@example.com"
        client.post("/auth/register", json={**CANDIDATE, "full_name": f"Élève {number}", "email": email})
        sessions.append(Session(client, email))
        join(sessions[-1], school, **choice)
    return sessions


@pytest.fixture()
def mails(monkeypatch):
    sent = []
    for module in (school_alerts, school_outcomes):
        monkeypatch.setattr(module, "notify", lambda user, kind, *_, **more: sent.append((user, kind, more)) or True)
    return sent


# --- Point 25 --------------------------------------------------------------


def test_alert_for_a_followed_student(school, candidate):  # noqa: F811
    followed(candidate, school)
    assert one(school)["help"] == []
    change("UPDATE school_students SET joined_at = ?", ago(weeks=9))
    student = one(school)
    assert student["help"][0] == "no_application" and student["searching_days"] == 63
    assert candidate("GET", "/me/school")["school"]["help"] == student["help"]  # the student reads the same

    school("POST", f"/school/students/{student['id']}/helped")
    assert one(school)["help"] == []  # put off, not forgotten
    change("UPDATE school_students SET help_after = ?", ago(days=1))
    assert one(school)["help"]

    school("PUT", "/school/alerts", {"weeks": 12})
    assert one(school)["help"] == []
    school("PUT", "/school/alerts", {"weeks": 0})
    school("PUT", "/school/alerts", {"weeks": 5}, code=400)
    school("PUT", "/school/alerts", {"weeks": 4})
    assert one(school)["help"]
    group = school("POST", "/school/groups", {"name": "BTS", "ends_on": "2026-01-31"})["id"]
    change("UPDATE school_students SET group_id = ?", group)
    assert one(school)["help"] == []  # the training is over
    change("UPDATE school_students SET group_id = 0")
    assert one(school)["help"]
    candidate("PATCH", "/me/school", {"found": True})
    assert one(school)["help"] == []


@pytest.mark.parametrize(("facts", "first"), [
    ({"cv": False}, "no_cv"),
    ({}, "no_application"),
    ({"applications": 9}, "no_interview"),
    ({"applications": 3, "last_applied_at": ago(days=40)}, "quiet"),
    ({"applications": 9, "interviews": 2, "last_applied_at": ago(days=2)}, "long"),
])
def test_the_alert_says_why(facts, first):
    student = {
        "found": False, "search_status": "active", "searching_days": 60, "cv": True, "applications": 0, "interviews": 0,
        "last_applied_at": "", "last_seen_at": ago(days=1), **facts,
    }
    assert school_alerts.reasons(student, 8) == [first]
    assert school_alerts.reasons({**student, "last_seen_at": ago(days=30)}, 8) == [first, "unseen"]
    assert school_alerts.reasons({**student, "search_status": "closed"}, 8) == []


def test_the_others_are_a_number(client, school, mails):  # noqa: F811
    students = more_students(client, school, 2)
    change("UPDATE school_students SET joined_at = ?", ago(weeks=20))
    change("UPDATE users SET email_verified = 1")
    assert school("GET", "/school/students")["alone"] == {"count": 0, "to_offer": 0}  # too few
    assert school("POST", "/school/offer-follow-up")["asked"] == 0
    client.post("/auth/register", json={**CANDIDATE, "email": "dernier@example.com"})
    join(Session(client, "dernier@example.com"), school)
    change("UPDATE school_students SET joined_at = ?", ago(weeks=20))
    change("UPDATE users SET email_verified = 1")
    assert school("GET", "/school/students")["alone"] == {"count": 3, "to_offer": 3}
    assert school("POST", "/school/offer-follow-up")["asked"] == 3
    assert {kind for _, kind, _ in mails} == {"student_follow_offer"} and len(mails) == 3
    assert school("POST", "/school/offer-follow-up")["asked"] == 0  # once a month
    students[0]("POST", "/school/offer-follow-up", code=403)


# --- Point 26 --------------------------------------------------------------


def test_visits_need_the_company_given_by_the_student(school, candidate):  # noqa: F811
    join(candidate, school)
    candidate("PUT", "/me/school/placement", PLACE, code=403)  # not followed
    candidate("PATCH", "/me/school", {"follow": True})
    student = one(school)["id"]
    assert one(school)["placement"] is None
    assert school("POST", f"/school/students/{student}/ask-placement")["asked"]
    assert not school("POST", f"/school/students/{student}/ask-placement")["asked"]
    later = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    school("POST", f"/school/students/{student}/visits", {"mode": "onsite", "visits_at": later}, code=404)

    candidate("PUT", "/me/school/placement", {**PLACE, "tutor_name": ""}, code=400)
    candidate("PUT", "/me/school/placement", PLACE)
    assert (one(school)["placement"]["company"], one(school)["visit_step"]) == ("Boulangerie Martin", "plan")
    school("POST", f"/school/students/{student}/visits", {"mode": "onsite", "visits_at": "2026-13-01"}, code=400)
    school("POST", f"/school/students/{student}/visits", {"mode": "onsite", "visits_at": later})
    [visit] = one(school)["visits"]
    school("PUT", f"/school/visits/{visit['id']}", {"level": "good", "report": "Tout va bien."}, code=404)  # not yet
    change("UPDATE school_visits SET visits_at = ?", ago(hours=2))
    assert one(school)["visit_step"] == "report"
    school("PUT", f"/school/visits/{visit['id']}", {"level": "good", "report": "Tout va bien."})
    assert one(school)["visit_step"] == ""
    seen = candidate("GET", "/me/school")
    assert "Tout va bien." in str(seen) and "Boulangerie Martin" in str(seen)

    candidate("DELETE", "/me/school/placement")
    assert (one(school)["placement"], one(school)["visits"]) == (None, [])
    candidate("PUT", "/me/school/placement", PLACE)
    candidate("PATCH", "/me/school", {"follow": False})
    with connect() as conn:
        assert not conn.execute("SELECT 1 FROM school_placements").fetchone()


def test_a_school_cannot_touch_the_visits_of_another(school, candidate):  # noqa: F811
    followed(candidate, school)
    candidate("PUT", "/me/school/placement", PLACE)
    student = candidate.user["id"]
    school("POST", f"/school/students/{student}/visits", {"mode": "video", "visits_at": ago(hours=1)})
    visit = one(school)["visits"][0]["id"]
    from services.companies import CompanyError

    for call in (
        lambda: school_visits.cancel(999, visit), lambda: school_visits.report(999, 999, visit, "good", ""),
        lambda: school_visits.ask(999, student), lambda: school_visits.plan(999, 999, student, "phone", ago(hours=1)),
        lambda: school_alerts.helped(999, student),
    ):
        with pytest.raises(CompanyError):
            call()
    school("DELETE", f"/school/visits/{visit}")
    assert one(school)["visits"] == []


@pytest.mark.parametrize(("start", "visits", "step"), [
    (10, [], "plan"), (70, [], "late"),
    (70, [{"level": "", "visits_at": ago(days=-3)}], ""), (70, [{"level": "", "visits_at": ago(days=3)}], "report"),
    (70, [{"level": "good", "visits_at": ago(days=3)}], ""),
])
def test_what_to_do_next(start, visits, step):
    place = {"starts_on": (date.today() - timedelta(days=start)).isoformat(), "ends_on": ""}
    assert school_visits.next_step(place, visits) == step


# --- Point 27 --------------------------------------------------------------


def ended(months):
    return school_outcomes.add_months(date.today(), -months).isoformat()


def test_stages():
    assert school_outcomes.add_months(date(2026, 8, 31), 6) == date(2027, 2, 28)
    end = "2026-01-31"
    days = {date(2026, 7, 30): 0, date(2026, 7, 31): 6, date(2026, 11, 29): 6, date(2026, 12, 1): 0, date(2027, 1, 31): 12,
            date(2027, 6, 1): 0}
    assert {day: school_outcomes.stage_of(end, day) for day in days} == days


def test_share_at_work_after_six_months(client, school):  # noqa: F811
    group = school("POST", "/school/groups", {"name": "BTS MCO", "ends_on": ended(7)})["id"]
    students = more_students(client, school, 7, show_name=True)
    assert students[0]("GET", "/me/today")["school_outcome"] is None
    students[0]("POST", "/me/school/outcome", {"stage": 6, "situation": "job"}, code=404)
    for student in students:
        school("PUT", f"/school/students/{student.user['id']}/group", {"group_id": group})
    assert students[0]("GET", "/me/today")["school_outcome"] == {"school": "CFA des Ateliers", "stage": 6}
    students[0]("POST", "/me/school/outcome", {"stage": 12, "situation": "job"}, code=404)
    for student, situation in zip(students, ("job", "job", "job", "searching")):
        student("POST", "/me/school/outcome", {"stage": 6, "situation": situation})
    first = school("GET", "/school/report")["outcomes"]["stages"][0]
    assert (first["concerned"], first["answered"], first["situations"], first["rate"]) == (7, 4, None, None)
    students[4]("POST", "/me/school/outcome", {"stage": 6, "situation": "studies"})
    first = school("GET", "/school/report")["outcomes"]["stages"][0]
    assert (first["situations"]["job"], first["rate"]) == (3, None)  # four people only are counted
    students[5]("POST", "/me/school/outcome", {"stage": 6, "situation": "other"})
    outcomes = school("GET", "/school/report")["outcomes"]
    assert outcomes["stages"][0]["rate"] == 60 and outcomes["groups"][0]["rates"] == [60, None]
    assert outcomes["stages"][1]["concerned"] == 0
    assert students[0]("GET", "/me/today")["school_outcome"] is None
    students[0]("DELETE", "/me/school")
    assert school("GET", "/school/report")["outcomes"]["stages"][0]["answered"] == 5


def test_group_end(school):  # noqa: F811
    group = school("POST", "/school/groups", {"name": "CAP", "ends_on": "2026-06-30"})["id"]
    school("PUT", f"/school/groups/{group}", {"name": "CAP Cuisine"})
    assert school("GET", "/school/students")["groups"][0]["ends_on"] == "2026-06-30"
    school("PUT", f"/school/groups/{group}", {"name": "CAP Cuisine", "ends_on": ""})
    assert school("GET", "/school/students")["groups"][0]["ends_on"] == ""
    school("PUT", f"/school/groups/{group}", {"name": "CAP", "ends_on": "hier"}, code=400)


def test_one_email_for_each_stage(client, school, candidate, mails, monkeypatch):  # noqa: F811
    monkeypatch.setattr("email_service.email_configured", lambda: True)
    group = school_students.save_group(school.user["id"], "BTS", ends_on=ended(6))
    join(candidate, school)
    change("UPDATE school_students SET group_id = ?", group)
    change("UPDATE users SET email_verified = 1")
    assert school_outcomes.run_due_outcome_questions()["sent"] == 1
    assert school_outcomes.run_due_outcome_questions()["sent"] == 0
    later = datetime.now(timezone.utc) + timedelta(days=190)
    assert school_outcomes.run_due_outcome_questions(later)["sent"] == 1
    assert [more["months"] for _, _, more in mails] == [6, 12]
