"""Routes of the students of a school: groups, invitations by name, follow-up, team, events and contracts."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, EmailStr, Field

from api.deps import approved_school, current_school, current_user, school_owner
from api.slow_routes import waits
from api.throttle import check_agreement_limit, check_public_form_limit
from i18n import get_locale, t
from latex_engine import LatexError
from services import (
    companies,
    company_team,
    school_agreements,
    school_alerts,
    school_events,
    school_students,
    school_visits,
    schools,
    student_contracts,
)
from services.companies import STATUS_APPROVED, CompanyError
from services.llm_usage import bind_usage_user_id
from services.offer_import import MAX_BYTES

router = APIRouter(tags=["students"])


class GroupBody(BaseModel):
    name: str = Field(max_length=300)
    # Last day of the training; empty: not known; left out: as it was.
    ends_on: str | None = Field(default=None, max_length=20)


class AlertBody(BaseModel):
    weeks: int


class VisitBody(BaseModel):
    mode: str = Field(max_length=20)
    visits_at: str = Field(max_length=60)


class VisitReportBody(BaseModel):
    level: str = Field(max_length=20)
    report: str = Field(default="", max_length=school_visits.MAX_REPORT)


class MoveBody(BaseModel):
    group_id: int = 0


class NoteBody(BaseModel):
    body: str = Field(max_length=school_students.MAX_NOTE)


class MeetingBody(BaseModel):
    # Empty: no appointment any more.
    meets_at: str = Field(default="", max_length=60)
    place: str = Field(default="", max_length=1000)


class ColleagueBody(BaseModel):
    email: EmailStr


class NameBody(BaseModel):
    full_name: str = Field(max_length=200)


class EventBody(BaseModel):
    title: str = Field(max_length=300)
    description: str = Field(default="", max_length=8000)
    starts_at: str = Field(max_length=60)
    duration: int = Field(default=120, ge=1, le=10_000)
    place: str = Field(max_length=600)
    audience: str = school_events.MINE
    companies: bool = True
    # 0: no limit for the students.
    seats: int = Field(default=0, ge=0, le=100_000)


class SignUpBody(BaseModel):
    message: str = Field(default="", max_length=1000)


def _school(user: dict[str, Any]) -> int:
    return int(user["school_id"])


# --- Team of the school ---------------------------------------------------


@router.get("/school/team")
def read_team(user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    return company_team.list_team(_school(user))


@router.post("/school/team/invitations", dependencies=[Depends(check_public_form_limit)])
def invite_adviser(body: ColleagueBody, user: dict[str, Any] = Depends(school_owner)) -> dict[str, str]:
    return company_team.invite(_school(user), user["full_name"], str(body.email))


@router.delete("/school/team/invitations/{invitation_id}")
def cancel_adviser(invitation_id: int, user: dict[str, Any] = Depends(school_owner)) -> dict[str, bool]:
    company_team.cancel_invitation(_school(user), invitation_id)
    return {"ok": True}


@router.delete("/school/team/{member_id}")
def remove_adviser(member_id: int, user: dict[str, Any] = Depends(school_owner)) -> dict[str, bool]:
    company_team.remove_member(_school(user), member_id)
    return {"ok": True}


@router.put("/school/me")
def put_own_name(body: NameBody, user: dict[str, Any] = Depends(current_school)) -> dict[str, bool]:
    company_team.rename(int(user["id"]), body.full_name)
    return {"ok": True}


# --- Students -------------------------------------------------------------


@router.get("/school/students")
def read_students(user: dict[str, Any] = Depends(approved_school)) -> dict[str, Any]:
    school_id = _school(user)
    return {
        "groups": school_students.list_groups(school_id),
        "invitations": school_students.waiting_invitations(school_id),
        "followed": school_students.followed(school_id, int(user["id"])),
        "alone": school_alerts.alone(school_id),
        "alert_weeks": int((schools.get_school(school_id) or {}).get("alert_weeks") or 0),
    }


@router.post("/school/groups")
def add_group(body: GroupBody, user: dict[str, Any] = Depends(approved_school)) -> dict[str, int]:
    return {"id": school_students.save_group(_school(user), body.name, ends_on=body.ends_on)}


@router.put("/school/groups/{group_id}")
def rename_group(group_id: int, body: GroupBody, user: dict[str, Any] = Depends(approved_school)) -> dict[str, int]:
    return {"id": school_students.save_group(_school(user), body.name, group_id, body.ends_on)}


@router.delete("/school/groups/{group_id}")
def remove_group(group_id: int, user: dict[str, Any] = Depends(approved_school)) -> dict[str, bool]:
    school_students.delete_group(_school(user), group_id)
    return {"ok": True}


@router.put("/school/students/{student_id}/group")
def move_student(student_id: int, body: MoveBody, user: dict[str, Any] = Depends(approved_school)) -> dict[str, bool]:
    school_students.move(_school(user), student_id, body.group_id)
    return {"ok": True}


@router.post("/school/student-list")
def import_students(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    save: bool = Form(default=False),
    user: dict[str, Any] = Depends(approved_school),
) -> dict[str, Any]:
    """Without ``save``: what the file holds. With it, each student gets their own link by e-mail."""
    school_id = _school(user)
    found = school_students.import_list(school_id, file.file.read(MAX_BYTES + 1), save=save)
    if found["waiting"]:
        name = str((schools.get_school(school_id) or {}).get("name") or "")
        background.add_task(school_students.invite_all, school_id, name, found["waiting"], get_locale())
    return {"lines": found["lines"], "invited": len(found["waiting"])}


@router.delete("/school/student-invitations/{invitation_id}")
def cancel_student_invitation(
    invitation_id: int, user: dict[str, Any] = Depends(approved_school)
) -> dict[str, bool]:
    school_students.cancel_invitation(_school(user), invitation_id)
    return {"ok": True}


@router.post("/school/students/{student_id}/notes")
def add_student_note(student_id: int, body: NoteBody, user: dict[str, Any] = Depends(approved_school)) -> dict[str, bool]:
    school_students.add_note(_school(user), int(user["id"]), student_id, body.body)
    return {"ok": True}


@router.delete("/school/student-notes/{note_id}")
def delete_student_note(note_id: int, user: dict[str, Any] = Depends(approved_school)) -> dict[str, bool]:
    school_students.delete_note(_school(user), int(user["id"]), note_id)
    return {"ok": True}


@router.put("/school/students/{student_id}/meeting")
def put_meeting(
    student_id: int, body: MeetingBody, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_school)
) -> dict[str, str]:
    school_id = _school(user)
    meets_at = school_students.set_meeting(school_id, student_id, body.meets_at, body.place)
    name = str((schools.get_school(school_id) or {}).get("name") or "")
    kind = "student_meeting" if meets_at else "student_meeting_cancelled"
    background.add_task(companies.notify, student_id, kind, "/profil", company=name)
    return {"meets_at": meets_at}


def _name_of(school_id: int) -> str:
    return str((schools.get_school(school_id) or {}).get("name") or "")


# --- Those who search for long --------------------------------------------


@router.put("/school/alerts")
def put_alerts(body: AlertBody, user: dict[str, Any] = Depends(approved_school)) -> dict[str, int]:
    school_alerts.set_weeks(_school(user), body.weeks)
    return {"weeks": body.weeks}


@router.post("/school/students/{student_id}/helped")
def student_helped(student_id: int, user: dict[str, Any] = Depends(approved_school)) -> dict[str, bool]:
    school_alerts.helped(_school(user), student_id)
    return {"ok": True}


@router.post("/school/offer-follow-up")
def offer_follow_up(background: BackgroundTasks, user: dict[str, Any] = Depends(approved_school)) -> dict[str, int]:
    """The school never learns who is written to."""
    school_id = _school(user)
    students = school_alerts.offer_follow_up(school_id)
    background.add_task(school_alerts.write, _name_of(school_id), students)
    return {"asked": len(students)}


# --- Companies, tutors and visits -----------------------------------------


@router.post("/school/students/{student_id}/ask-placement")
def ask_placement(
    student_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_school)
) -> dict[str, bool]:
    school_id = _school(user)
    asked = school_visits.ask(school_id, student_id)
    if asked:
        background.add_task(companies.notify, student_id, "student_placement", "/profil", company=_name_of(school_id))
    return {"asked": asked}


@router.post("/school/students/{student_id}/visits")
def plan_visit(
    student_id: int, body: VisitBody, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_school)
) -> dict[str, str]:
    school_id = _school(user)
    moment = school_visits.plan(school_id, int(user["id"]), student_id, body.mode, body.visits_at)
    if moment > companies.now_iso():
        background.add_task(companies.notify, student_id, "student_visit", "/profil", company=_name_of(school_id))
    return {"visits_at": moment}


@router.put("/school/visits/{visit_id}")
def report_visit(visit_id: int, body: VisitReportBody, user: dict[str, Any] = Depends(approved_school)) -> dict[str, bool]:
    school_visits.report(_school(user), int(user["id"]), visit_id, body.level, body.report)
    return {"ok": True}


@router.delete("/school/visits/{visit_id}")
def cancel_visit(
    visit_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_school)
) -> dict[str, bool]:
    school_id = _school(user)
    student_id, to_come = school_visits.cancel(school_id, visit_id)
    if to_come:
        background.add_task(
            companies.notify, student_id, "student_visit_cancelled", "/profil", company=_name_of(school_id)
        )
    return {"ok": True}


# --- Events ---------------------------------------------------------------


@router.get("/school/events")
def read_events(user: dict[str, Any] = Depends(approved_school)) -> dict[str, Any]:
    return {"events": school_events.events_of_school(_school(user))}


@router.post("/school/events")
def add_event(body: EventBody, user: dict[str, Any] = Depends(approved_school)) -> dict[str, int]:
    return {"id": school_events.save(_school(user), body.model_dump())}


@router.put("/school/events/{event_id}")
def change_event(event_id: int, body: EventBody, user: dict[str, Any] = Depends(approved_school)) -> dict[str, int]:
    return {"id": school_events.save(_school(user), body.model_dump(), event_id)}


@router.delete("/school/events/{event_id}")
def cancel_event(
    event_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_school)
) -> dict[str, bool]:
    background.add_task(school_events.tell_cancelled, school_events.cancel(_school(user), event_id))
    return {"ok": True}


def visitor(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """A candidate, or a recruiter of an approved company."""
    if user["account_type"] == "company":
        company = companies.get_company(int(user["company_id"])) or {}
        if company.get("status") != STATUS_APPROVED:
            raise CompanyError("company.error.not_approved", status=403)
        if user.get("company_role") == "read":
            user = {**user, "reads_only": True}
    elif user["account_type"] != "candidate":
        raise CompanyError("company.error.candidates_only", status=403)
    return user


@router.get("/events")
def read_upcoming(user: dict[str, Any] = Depends(visitor)) -> dict[str, Any]:
    return {"events": school_events.upcoming(user)}


@router.put("/events/{event_id}")
def sign_up(
    event_id: int, body: SignUpBody, background: BackgroundTasks, user: dict[str, Any] = Depends(visitor)
) -> dict[str, bool]:
    if user.get("reads_only"):
        raise CompanyError("company.error.read_only", status=403)
    event = school_events.sign_up(user, event_id, body.message)
    if user["account_type"] == "company" and not event["coming"]:
        name = str((companies.get_company(int(user["company_id"])) or {}).get("name") or "")
        background.add_task(
            company_team.notify_team, event["school_id"], "event_company", "/rencontres", company=name, title=event["title"]
        )
    return {"coming": True}


@router.delete("/events/{event_id}")
def withdraw(event_id: int, user: dict[str, Any] = Depends(visitor)) -> dict[str, bool]:
    if user.get("reads_only"):
        raise CompanyError("company.error.read_only", status=403)
    school_events.withdraw(user, event_id)
    return {"coming": False}


# --- Contracts ------------------------------------------------------------


class InternshipDates(BaseModel):
    starts_on: str = Field(max_length=20)
    ends_on: str = Field(max_length=20)
    weekly_hours: float = Field(default=35, ge=1, le=60)


class ApprenticeshipDates(InternshipDates):
    born_on: str = Field(max_length=20)
    first_year: int = Field(default=1, ge=1, le=3)


_LINE = Field(default="", max_length=400)
_BLOCK = Field(default="", max_length=3000)


class ContractBody(BaseModel):
    """What is not filled in is left as dots on the paper."""

    kind: str
    starts_on: str = Field(max_length=20)
    ends_on: str = Field(max_length=20)
    weekly_hours: float = Field(default=35, ge=1, le=60)
    born_on: str = Field(default="", max_length=20)
    first_year: int = Field(default=1, ge=1, le=3)
    school: str = _LINE
    school_address: str = _LINE
    teacher: str = _LINE
    teacher_contact: str = _LINE
    company: str = _LINE
    company_number: str = _LINE
    company_address: str = _LINE
    company_person: str = _LINE
    company_size: str = _LINE
    company_agreement: str = _LINE
    tutor: str = _LINE
    tutor_contact: str = _LINE
    student: str = _LINE
    student_contact: str = _LINE
    student_diploma: str = _LINE
    guardian: str = _LINE
    training: str = _LINE
    training_hours: str = _LINE
    missions: str = _BLOCK
    skills: str = _BLOCK
    special_hours: str = _LINE
    follow_up: str = _BLOCK
    # Outside France: "50 000 F CFA par mois".
    pay: str = _LINE
    pay_hour: str = Field(default="", max_length=10, pattern=r"^(\d{1,3}([.,]\d{1,2})?)?$")
    benefits: str = _BLOCK
    insurance: str = _LINE
    leave: str = _LINE

    def texts(self) -> dict[str, str]:
        return {key: f"{value:g}" if isinstance(value, float) else str(value) for key, value in self.model_dump().items()}


def organisation(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    if user["account_type"] not in ("school", "company"):
        raise HTTPException(status_code=403, detail=t("company.error.companies_only"))
    return user


def _country(user: dict[str, Any]) -> str:
    """The rules of France are only for its schools and its companies."""
    if user["account_type"] == "school":
        found = schools.get_school(int(user["school_id"]))
    else:
        found = companies.get_company(int(user["company_id"]))
    return str((found or {}).get("country") or "France")


@router.post("/contracts/internship")
def estimate_internship(body: InternshipDates, user: dict[str, Any] = Depends(organisation)) -> dict[str, Any]:
    french = _country(user) == "France"
    return {
        **student_contracts.internship(body.starts_on, body.ends_on, body.weekly_hours, french=french),
        "steps": student_contracts.steps("internship" if french else "internship_abroad", body.starts_on),
    }


@router.post("/contracts/apprenticeship")
def estimate_apprenticeship(body: ApprenticeshipDates, user: dict[str, Any] = Depends(organisation)) -> dict[str, Any]:
    del user
    return {
        **student_contracts.apprentice(body.born_on, body.starts_on, body.ends_on, body.first_year),
        "steps": student_contracts.steps("apprenticeship", body.starts_on),
    }


@router.post("/contracts/pdf")
@waits
def print_contract(body: ContractBody, user: dict[str, Any] = Depends(organisation)) -> Response:
    """Nothing is kept: neither the paper nor what was typed."""
    country = _country(user)
    data = body.texts()
    try:
        if country != "France":  # the official form of the apprenticeship is French
            figures = student_contracts.internship(body.starts_on, body.ends_on, body.weekly_hours, french=False)
            name, pdf = "convention-de-stage", student_contracts.agreement_abroad(data, figures, country)
        elif body.kind == "internship":
            figures = student_contracts.internship(body.starts_on, body.ends_on, body.weekly_hours)
            name, pdf = "convention-de-stage", student_contracts.internship_agreement(data, figures)
        else:
            figures = student_contracts.apprentice(body.born_on, body.starts_on, body.ends_on, body.first_year)
            plan = student_contracts.steps("apprenticeship", body.starts_on)
            name, pdf = "contrat-apprentissage-preparation", student_contracts.apprenticeship_sheet(data, figures, plan)
    except LatexError as exc:
        raise HTTPException(status_code=502, detail=t("api.technical_problem")) from exc
    return Response(
        pdf, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}.pdf"', "Cache-Control": "no-store"},
    )


# --- The agreement of the school ------------------------------------------
# Open before the approval: nobody else reads it, and a school can try it at once.


class BlankBody(BaseModel):
    id: int = Field(ge=0)
    # Empty: left as it is. "ask": asked under ``label`` each time.
    field: str = Field(default="", max_length=40)
    label: str = Field(default="", max_length=400)


class AgreementCheckBody(BaseModel):
    updated_at: str = Field(max_length=60)
    blanks: list[BlankBody] = Field(max_length=500)


class AgreementBody(BaseModel):
    values: dict[str, str] = Field(max_length=300)


@router.get("/school/agreement")
def read_agreement(user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    return {"agreement": school_agreements.read(_school(user))}


@router.post("/school/agreement")
@waits
def put_agreement(file: UploadFile = File(...), user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    check_agreement_limit(_school(user))
    bind_usage_user_id(int(user["id"]))
    data = file.file.read(school_agreements.MAX_BYTES + 1)
    return {"agreement": school_agreements.store(_school(user), file.filename or "", data)}


@router.put("/school/agreement")
def check_agreement(body: AgreementCheckBody, user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    choices = [one.model_dump() for one in body.blanks]
    return {"agreement": school_agreements.check(_school(user), choices, body.updated_at)}


@router.delete("/school/agreement")
def delete_agreement(user: dict[str, Any] = Depends(current_school)) -> dict[str, bool]:
    school_agreements.forget(_school(user))
    return {"ok": True}


@router.post("/school/agreement/document")
def fill_agreement(body: AgreementBody, user: dict[str, Any] = Depends(current_school)) -> Response:
    """What was typed is not kept."""
    name, document = school_agreements.fill(_school(user), body.values)
    return Response(
        document, media_type=school_agreements.MIME_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )
