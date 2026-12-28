"""REST routes of the schools (CFA), and of the students who join one."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile
from pydantic import BaseModel, EmailStr, Field

from api.deps import approved_school, current_candidate, current_school, school_owner
from api.throttle import check_public_form_limit, check_school_code_limit
from auth import account_exists
from constants import COMPANY_IMAGE_MAX_UPLOAD_BYTES
from services import (
    companies,
    company_images,
    company_showcase,
    company_team,
    directory,
    offer_proposals,
    recommendations,
    school_emails,
    school_outcomes,
    school_pages,
    school_report,
    school_requests,
    school_shares,
    school_visits,
    school_week,
    schools,
    student_offers,
)
from services.support import user_support_unread

router = APIRouter(tags=["schools"])


class SchoolDetails(BaseModel):
    contact_name: str = Field(max_length=200)
    phone: str = Field(max_length=60)
    contact_role: str = Field(default="", max_length=200)
    name: str = Field(max_length=300)
    registration_number: str = Field(default="", max_length=60)
    postal_code: str = Field(default="", max_length=40)
    city: str = Field(max_length=200)
    country: str = Field(default="France", max_length=80)

    def details(self) -> dict[str, Any]:
        return self.model_dump(
            include={"name", "registration_number", "postal_code", "city", "country", "contact_role"}
        )


class SchoolRegistration(SchoolDetails):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    preferred_language: str = "fr"
    # End of the link of the organisation that recommended the site.
    recommended_by: str = Field(default="", max_length=100)


class InvitationCode(BaseModel):
    code: str = Field(min_length=1, max_length=100)


class JoinBody(InvitationCode):
    # The student read what the school will see.
    agreed: bool
    show_name: bool = False
    # What the student looks for. Left out: their search stays as it is.
    contracts: list[str] = Field(default_factory=list, max_length=10)
    # When the account uses another address: one of the school, and the code sent to it.
    email: str = Field(default="", max_length=200)
    email_code: str = Field(default="", max_length=20)
    # The student has none: the school reads their name and decides.
    ask: bool = False


class SchoolEmailBody(InvitationCode):
    email: str = Field(min_length=3, max_length=200)


class AnswerBody(BaseModel):
    students: list[int] = Field(min_length=1, max_length=school_requests.MAX_SHOWN)
    accept: bool


class DomainsBody(BaseModel):
    domains: list[str] = Field(max_length=20)


class StudentBody(BaseModel):
    show_name: bool | None = None
    found: bool | None = None
    # The school sees their progress: a choice of its own.
    follow: bool | None = None


class PlacementBody(BaseModel):
    """Where the student works, and who follows them there."""

    company: str = Field(max_length=400)
    city: str = Field(default="", max_length=300)
    tutor_name: str = Field(max_length=300)
    tutor_role: str = Field(default="", max_length=300)
    tutor_contact: str = Field(default="", max_length=400)
    starts_on: str = Field(max_length=20)
    ends_on: str = Field(default="", max_length=20)


class OutcomeBody(BaseModel):
    stage: int
    situation: str = Field(max_length=20)


class SchoolPageBody(BaseModel):
    description: str = Field(default="", max_length=school_pages.MAX_TEXT)
    trainings: str = Field(default="", max_length=school_pages.MAX_TEXT)
    website: str = Field(default="", max_length=school_pages.MAX_WEBSITE)
    # Shown to everybody.
    online: bool = False


class SchoolPostBody(BaseModel):
    title: str = Field(max_length=300)
    body: str = Field(max_length=8000)
    image: str = Field(default="", max_length=64)

    def news(self) -> dict[str, Any]:
        return {**self.model_dump(), "kind": company_showcase.NEWS}


class ShareBody(BaseModel):
    """An offer of DowsonBost, or the address of one of a career site."""

    offer_id: int | None = None
    url: str = Field(default="", max_length=2000)
    # Only these groups of students; none: all of them.
    groups: list[int] = Field(default_factory=list, max_length=100)


class SchoolWeekBody(BaseModel):
    # The e-mail of Monday.
    summary: bool


def _tell_admins(background: BackgroundTasks, name: str) -> None:
    background.add_task(companies.notify_admins, name, "school_to_approve")


@router.post("/auth/register-school", dependencies=[Depends(check_public_form_limit)])
def register_school(body: SchoolRegistration, background: BackgroundTasks) -> dict[str, str]:
    known = account_exists(str(body.email))
    message = schools.register_school(
        email=str(body.email),
        password=body.password,
        contact_name=body.contact_name,
        phone=body.phone,
        details=body.details(),
        preferred_language=body.preferred_language,
    )
    if not known:
        recommendations.remember(str(body.email), body.recommended_by)
        _tell_admins(background, " ".join(body.name.split()))
    return {"message": message}


@router.get("/school")
def read_school(user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    return {**schools.school_home(int(user["school_id"])), "support_unread": user_support_unread(int(user["id"]))}


@router.get("/school/week")
def read_school_week(user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    return school_week.read_school_week(int(user["school_id"]), int(user["id"]))


@router.put("/school/week")
def put_school_week(body: SchoolWeekBody, user: dict[str, Any] = Depends(current_school)) -> dict[str, bool]:
    school_week.set_school_summary(int(user["id"]), body.summary)
    return {"summary": body.summary}


@router.get("/school/report")
def read_report(user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    return school_report.read_report(int(user["school_id"]))


@router.post("/school/ask-news")
def ask_news(background: BackgroundTasks, user: dict[str, Any] = Depends(current_school)) -> dict[str, int]:
    """Writes to the students without news for a month: did they find a contract?"""
    name, students = school_report.ask_news(int(user["school_id"]))
    background.add_task(school_report.write, name, students)
    return {"asked": len(students)}


@router.get("/school/offers")
def browse_offers(
    filters: student_offers.Filters = Depends(), user: dict[str, Any] = Depends(current_school)
) -> dict[str, Any]:
    """Offers of every contract, to send to the students."""
    country = str((schools.get_school(int(user["school_id"])) or {}).get("country") or student_offers.COUNTRY)
    found = student_offers.browse(filters, country)
    school_shares.mark_shared(int(user["school_id"]), found["offers"])
    return found


@router.post("/school/shares")
def share_offer(body: ShareBody, user: dict[str, Any] = Depends(approved_school)) -> dict[str, str]:
    return {"shared_at": school_shares.share(int(user["school_id"]), offer_id=body.offer_id, url=body.url)}


@router.get("/school/proposals")
def read_proposals(user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    """Offers that companies propose, those of its region first."""
    return {"offers": offer_proposals.waiting_for(int(user["school_id"]))}


@router.delete("/school/proposals/{offer_id}")
def put_proposal_aside(offer_id: int, user: dict[str, Any] = Depends(current_school)) -> dict[str, bool]:
    offer_proposals.put_aside(int(user["school_id"]), offer_id)
    return {"ok": True}


@router.post("/school/sent-offers")
def send_offer(
    body: ShareBody, background: BackgroundTasks, user: dict[str, Any] = Depends(current_school)
) -> dict[str, Any]:
    """On the home page of the students who still search."""
    school_id = int(user["school_id"])
    sent = school_shares.send(school_id, offer_id=body.offer_id, url=body.url, groups=body.groups)
    background.add_task(school_shares.tell, school_id, sent.pop("name"), sent.pop("offer"), body.groups)
    return sent


@router.post("/school/sent-offers/take-back")
def take_offer_back(body: ShareBody, user: dict[str, Any] = Depends(current_school)) -> dict[str, bool]:
    school_shares.take_back(int(user["school_id"]), offer_id=body.offer_id, url=body.url)
    return {"ok": True}


@router.put("/school")
def put_school(
    body: SchoolDetails, background: BackgroundTasks, user: dict[str, Any] = Depends(school_owner)
) -> dict[str, str]:
    before = (schools.get_school(int(user["school_id"])) or {}).get("status")
    school = schools.update_school(
        int(user["school_id"]), contact_name=body.contact_name, phone=body.phone, details=body.details()
    )
    if school["status"] == companies.STATUS_PENDING != before:
        _tell_admins(background, school["name"])
    return {"status": school["status"]}


@router.get("/school/page")
def read_own_page(user: dict[str, Any] = Depends(current_school)) -> dict[str, Any]:
    return school_pages.own_page(int(user["school_id"]))


@router.put("/school/page")
def put_page(body: SchoolPageBody, user: dict[str, Any] = Depends(school_owner)) -> dict[str, Any]:
    return school_pages.save_page(int(user["school_id"]), **body.model_dump())


@router.post("/school/post-images")
def post_image(file: UploadFile = File(...), user: dict[str, Any] = Depends(current_school)) -> dict[str, str]:
    data = file.file.read(COMPANY_IMAGE_MAX_UPLOAD_BYTES + 1)
    return {"image": company_images.upload_offer_image(int(user["school_id"]), data)}


@router.post("/school/posts")
def add_post(body: SchoolPostBody, user: dict[str, Any] = Depends(current_school)) -> dict[str, bool]:
    company_showcase.save_post(int(user["school_id"]), body.news())
    return {"ok": True}


@router.put("/school/posts/{post_id}")
def change_post(
    post_id: int, body: SchoolPostBody, user: dict[str, Any] = Depends(current_school)
) -> dict[str, bool]:
    company_showcase.save_post(int(user["school_id"]), body.news(), post_id)
    return {"ok": True}


@router.delete("/school/posts/{post_id}")
def remove_post(post_id: int, user: dict[str, Any] = Depends(current_school)) -> dict[str, bool]:
    company_showcase.delete_post(int(user["school_id"]), post_id)
    return {"ok": True}


@router.get("/me/directory")
def search_directory(
    q: str = Query(default="", max_length=100),
    kind: str = Query(default="", max_length=20),
    page: int = Query(default=1, ge=1, le=1000),
    _user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, Any]:
    """Companies and schools that have a page."""
    return directory.search(q, kind, page)


@router.get("/schools/{school_id}")
def read_school_page(school_id: int) -> dict[str, Any]:
    """Public page, without sign-in."""
    return school_pages.public_page(school_id)


@router.put("/school/email-domains")
def put_email_domains(body: DomainsBody, user: dict[str, Any] = Depends(current_school)) -> dict[str, list[str]]:
    """End of the addresses of its students: the link accepts no other."""
    return {"domains": school_emails.save_domains(int(user["school_id"]), body.domains)}


def _tell_students(student_ids: list[int], kind: str, school: str) -> None:
    for student_id in student_ids:
        companies.notify(student_id, kind, "/profil", company=school)


@router.post("/school/requests")
def answer_requests(
    body: AnswerBody, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_school)
) -> dict[str, int]:
    """One student or a whole class at once."""
    school_id = int(user["school_id"])
    done = school_requests.answer(school_id, body.students, body.accept)
    name = str((schools.get_school(school_id) or {}).get("name") or "")
    background.add_task(_tell_students, done, "student_accepted" if body.accept else "student_refused", name)
    return {"answered": len(done)}


@router.post("/school/link")
def renew_link(user: dict[str, Any] = Depends(school_owner)) -> dict[str, str]:
    return {"code": schools.renew_code(int(user["school_id"]))}


@router.post("/auth/school-invitation")
def read_invitation(body: InvitationCode) -> dict[str, Any]:
    """Open to visitors: the name of the school, before creating an account."""
    return schools.read_invitation(body.code)


def _mine(user: dict[str, Any]) -> dict[str, Any]:
    user_id = int(user["id"])
    return {"school": schools.school_of_student(user_id), "request": school_requests.request_of(user_id)}


@router.get("/me/school")
def read_my_school(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return _mine(user)


@router.post("/me/school/email-code")
def send_school_email_code(body: SchoolEmailBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, str]:
    """Proves that the student has an address of the school."""
    school = schools.invited_by(body.code)
    check_school_code_limit(int(user["id"]))
    return {"message": school_emails.send_code(user, school, body.email)}


@router.post("/me/school")
def join_school(
    body: JoinBody, background: BackgroundTasks, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    if not body.agreed:
        raise companies.CompanyError("school.error.agreement")
    waiting = schools.join(
        user, body.code, body.show_name, body.contracts, email=body.email, email_code=body.email_code, ask=body.ask
    )
    if waiting:
        background.add_task(company_team.notify_team, waiting, "student_asks", "/")
    return _mine(user)


@router.delete("/me/school/request")
def take_request_back(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    school_requests.take_back(int(user["id"]))
    return _mine(user)


@router.patch("/me/school")
def patch_my_school(body: StudentBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    schools.update_student(int(user["id"]), show_name=body.show_name, found=body.found, follow=body.follow)
    return _mine(user)


@router.put("/me/school/placement")
def share_placement(body: PlacementBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    school_visits.share(int(user["id"]), body.model_dump())
    return _mine(user)


@router.delete("/me/school/placement")
def take_placement_back(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    """The visits and their reports are deleted too."""
    school_visits.take_back(int(user["id"]))
    return _mine(user)


@router.post("/me/school/outcome")
def answer_outcome(body: OutcomeBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    """Six or twelve months after the training. The school reads numbers only."""
    school_outcomes.answer(int(user["id"]), body.stage, body.situation)
    return {"ok": True}


@router.delete("/me/school")
def leave_school(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    schools.leave(int(user["id"]))
    return _mine(user)
