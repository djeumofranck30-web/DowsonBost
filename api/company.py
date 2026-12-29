"""REST routes of the company area, and what candidates see of companies."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, EmailStr, Field

from api.deps import approved_company, company_owner, current_candidate, current_company
from api.slow_routes import computes
from api.throttle import check_public_form_limit, check_public_search_limit, count_view
from auth import account_exists, get_user_by_id
from constants import ANALYSIS_JOB_MAX_PDF_BYTES, COMPANY_IMAGE_MAX_UPLOAD_BYTES
from database import connect
from persistence import get_notification_settings
from services import (
    apprenticeships,
    application_notes,
    candidate_compare,
    companies,
    company_api,
    company_chat,
    company_images,
    company_offer_alerts,
    company_offer_closing,
    company_offers,
    company_replies,
    company_roles,
    company_showcase,
    company_team,
    company_week,
    cv_files,
    interviews,
    offer_browse,
    offer_import,
    offer_proposals,
    offer_questions,
    recommendations,
    recruitment_reviews,
    talent_pool,
    video_rooms,
)
from services.ats_match import DIPLOMA_LEVELS
from services.eu_vat import VAT_PREFIXES
from services.skills import LANGUAGES
from services.support import user_support_unread

router = APIRouter(tags=["company"])


class CompanyDetails(BaseModel):
    contact_name: str = Field(max_length=200)
    phone: str = Field(max_length=60)
    name: str = Field(max_length=300)
    country: str = "France"
    registration_number: str = Field(default="", max_length=60)
    vat_number: str = Field(default="", max_length=60)
    sector: str = ""
    size: str = ""
    address: str = Field(default="", max_length=400)
    postal_code: str = Field(default="", max_length=40)
    city: str = Field(default="", max_length=200)
    website: str = Field(default="", max_length=400)
    description: str = Field(default="", max_length=6000)
    contact_role: str = Field(default="", max_length=200)

    def details(self) -> dict[str, Any]:
        return self.model_dump(exclude={"contact_name", "phone", "email", "password", "preferred_language"})


class CompanyRegistration(CompanyDetails):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    preferred_language: str = "fr"
    # End of the link of the organisation that recommended the site.
    recommended_by: str = Field(default="", max_length=100)


class Criteria(BaseModel):
    """Job, place and ATS filters."""

    title: str = Field(default="", max_length=300)
    contract_type: str = ""
    work_mode: str = ""
    country: str = ""
    region: str = Field(default="", max_length=200)
    department_code: str = Field(default="", max_length=100)
    city: str = Field(default="", max_length=200)
    required_skills: list[str] = Field(default_factory=list, max_length=60)
    preferred_skills: list[str] = Field(default_factory=list, max_length=60)
    min_experience_years: int = 0
    min_diploma: str = "none"
    languages: list[str] = Field(default_factory=list, max_length=20)
    language_level: str = ""
    certifications: list[str] = Field(default_factory=list, max_length=60)
    min_score: int = 50
    strict_filters: bool = False


class SearchBody(Criteria):
    available_by: str = ""
    # Leaves out the profiles where one of the filters could not be read.
    confirmed_only: bool = False
    # Leaves out those who are not looking right now, or did not say.
    available_only: bool = False


class Question(BaseModel):
    text: str = Field(max_length=1000)
    kind: str
    options: list[str] = Field(default_factory=list, max_length=20)
    # What the company hopes to read: never told to the candidate.
    expected: list[str] = Field(default_factory=list, max_length=20)
    required: bool = True


class TestQuestion(BaseModel):
    text: str = Field(max_length=2000)
    options: list[str] = Field(max_length=20)
    answer: str = Field(max_length=1000)


class SkillsTest(BaseModel):
    # 0: as long as they want.
    minutes: int = Field(default=0, ge=0, le=offer_questions.MAX_MINUTES)
    questions: list[TestQuestion] = Field(default_factory=list, max_length=offer_questions.MAX_TEST_QUESTIONS)


class OfferBody(Criteria):
    description: str = Field(default="", max_length=20000)
    salary_min: int = 0
    salary_max: int = 0
    # Instead of the two above, in another currency than the euro: by month or by year, as in the country.
    pay_min: int = 0
    pay_max: int = 0
    pay_currency: str = Field(default="", max_length=3)
    closes_on: str = ""
    # What it arranges for disabled people, see ``services.accessibility``.
    accommodations: list[str] = Field(default_factory=list, max_length=20)
    # The company studies the files of people who live in another country.
    open_abroad: bool = False
    # How many people it hires. None to leave it as it is.
    openings: int | None = Field(default=None, ge=1, le=company_offers.MAX_OPENINGS)
    status: str = "draft"
    # Token of the picture, "" to remove it, None to leave it as it is.
    image: str | None = Field(default=None, max_length=64)
    # None to leave them as they are.
    questions: list[Question] | None = Field(default=None, max_length=offer_questions.MAX_QUESTIONS)
    test: SkillsTest | None = None


class PageBody(BaseModel):
    """Parts of the public page; an empty one is not shown."""

    video_url: str = Field(default="", max_length=400)
    culture: str = Field(default="", max_length=6000)
    commitment_social: str = Field(default="", max_length=2000)
    commitment_environment: str = Field(default="", max_length=2000)
    commitment_diversity: str = Field(default="", max_length=2000)
    commitment_wellbeing: str = Field(default="", max_length=2000)


class PostBody(BaseModel):
    kind: str
    # Name of the person for a testimonial, name of the job for a job sheet.
    title: str = Field(max_length=300)
    # Function of the person, or prospects of the job.
    detail: str = Field(default="", max_length=2000)
    body: str = Field(max_length=8000)
    image: str = Field(default="", max_length=64)
    # The person of a testimonial agreed to appear on the page.
    consent: bool = False


class ReplyBody(BaseModel):
    name: str = Field(max_length=200)
    body: str = Field(max_length=company_replies.MAX_BODY)


class ReviewBody(BaseModel):
    clarity: int = Field(ge=1, le=5)
    speed: int = Field(ge=1, le=5)
    respect: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=recruitment_reviews.MAX_COMMENT)


class ReviewReplyBody(BaseModel):
    # Empty: taken back.
    reply: str = Field(default="", max_length=recruitment_reviews.MAX_COMMENT)


class ConversationStart(BaseModel):
    candidate_id: int
    offer_id: int | None = None


class MessageBody(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class InvitationBody(BaseModel):
    offer_id: int
    message: str = Field(min_length=1, max_length=4000)


class StatusBody(BaseModel):
    status: str


class RejectionBody(BaseModel):
    application_ids: list[int] = Field(min_length=1, max_length=company_offers.MAX_REJECTED_TOGETHER)


class MoveBody(RejectionBody):
    status: Literal["shortlisted", "hired"]


class FinishBody(BaseModel):
    application_ids: list[int] = Field(max_length=company_offers.MAX_REJECTED_TOGETHER)


class NoteBody(BaseModel):
    body: str = Field(max_length=application_notes.MAX_NOTE)


class RoleBody(BaseModel):
    role: str = company_roles.FULL
    # Only for someone limited to some offers.
    offers: list[int] = Field(default_factory=list, max_length=company_offers.MAX_OFFERS_PER_COMPANY)


class TeamInvitationBody(RoleBody):
    email: EmailStr


class PoolBody(BaseModel):
    note: str = Field(default="", max_length=talent_pool.MAX_NOTE)
    tags: list[str] = Field(default_factory=list, max_length=20)
    remind_on: str = Field(default="", max_length=20)


class KeyBody(BaseModel):
    name: str = Field(max_length=200)


class WebhookBody(BaseModel):
    url: str = Field(default="", max_length=600)


class InvitationToken(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class JoinBody(InvitationToken):
    full_name: str = Field(max_length=200)
    password: str = Field(min_length=8, max_length=200)
    preferred_language: str = "fr"


class NameBody(BaseModel):
    full_name: str = Field(max_length=200)


class VisibilityBody(BaseModel):
    visible: bool


class SearchStatusBody(BaseModel):
    status: str


class ApplicationBody(BaseModel):
    message: str = Field(default="", max_length=company_offers.MAX_APPLICATION_MESSAGE)
    # The score is too low: a person of the company is asked to read the file all the same.
    review: bool = False
    # By number of the question.
    answers: dict[str, str] = Field(default_factory=dict, max_length=20)


class TestStart(BaseModel):
    # A third more, for a disability for instance. The company does not know.
    extra_time: bool = False


class TestAnswers(BaseModel):
    answers: list[str] = Field(max_length=offer_questions.MAX_TEST_QUESTIONS)
    done: bool = False


class InterviewBody(BaseModel):
    # ISO moments with their time zone.
    slots: list[str] = Field(min_length=1, max_length=interviews.MAX_SLOTS)
    duration: int = Field(default=30, ge=5, le=480)
    mode: str
    place: str = Field(default="", max_length=interviews.MAX_PLACE)
    # Video call in DowsonBost: no link to give.
    in_site: bool = False
    note: str = Field(default="", max_length=interviews.MAX_NOTE)
    timezone: str = Field(default="", max_length=60)


class GroupInterviewBody(InterviewBody):
    application_ids: list[int] = Field(min_length=1, max_length=company_offers.MAX_REJECTED_TOGETHER)


class GroupInvitationBody(BaseModel):
    candidate_ids: list[int] = Field(min_length=1, max_length=company_offers.MAX_RESULTS)
    # ``{prenom}`` stands for the first name of each candidate.
    message: str = Field(min_length=1, max_length=4000)


class InterviewAnswer(BaseModel):
    # One of the proposed dates, or None when none suits.
    starts_at: str | None = None
    message: str = Field(default="", max_length=interviews.MAX_NOTE)


class CompanyWeekBody(BaseModel):
    summary: bool


class CompanyAlertsBody(BaseModel):
    enabled: bool


class BlockBody(BaseModel):
    blocked: bool


def _profile(user: dict[str, Any]) -> dict[str, Any]:
    company_id = int(user["company_id"])
    owner = user if company_id == user["id"] else get_user_by_id(company_id) or user
    return {
        **(companies.get_company(company_id) or {}),
        "photos": company_images.list_photos(company_id),
        "posts": company_showcase.list_posts(company_id, removed=True),
        "followers": company_showcase.count_followers(company_id),
        "contact_name": owner["full_name"],
        "email": owner["email"],
        "phone": owner["phone"],
    }


def cv_response(data: bytes, kind: str, name: str) -> Response:
    """Always a download: a file written by someone else is never opened inside the site."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-")
    filename = "-".join(filter(None, ("CV", slug)))
    return Response(
        data,
        media_type=cv_files.MIME_TYPES[kind],
        headers={
            "Content-Disposition": f'attachment; filename="{filename}.{kind}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _unread(user: dict[str, Any]) -> int:
    company_id = int(user["company_id"])
    if not company_roles.is_limited(user):
        return company_chat.unread_count(company_chat.COMPANY, company_id)
    return sum(one["unread"] for one in _conversations(user))


def _conversations(user: dict[str, Any]) -> list[dict[str, Any]]:
    found = company_chat.list_conversations(company_chat.COMPANY, int(user["company_id"]))
    return company_roles.conversations_of(user, found)


@router.post("/auth/register-company", dependencies=[Depends(check_public_form_limit)])
def register_company(body: CompanyRegistration, background: BackgroundTasks) -> dict[str, str]:
    known = account_exists(str(body.email))
    message = companies.register_company(
        email=str(body.email),
        password=body.password,
        contact_name=body.contact_name,
        phone=body.phone,
        details=body.details(),
        preferred_language=body.preferred_language,
    )
    if not known:
        recommendations.remember(str(body.email), body.recommended_by)
        background.add_task(companies.notify_admins, " ".join(body.name.split()))
    return {"message": message}


@router.get("/meta/company")
def company_options() -> dict[str, Any]:
    return {
        "sizes": list(companies.COMPANY_SIZES),
        "vat_prefixes": VAT_PREFIXES,
        "diplomas": list(DIPLOMA_LEVELS),
        "languages": list(LANGUAGES),
    }


# --- Company --------------------------------------------------------------


@router.get("/company")
def read_company(user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    """Profile, offers and unread messages: everything the shell and the home page show."""
    company_id = int(user["company_id"])
    return {
        "company": _profile(user),
        "offers": company_roles.only_theirs(user, company_offers.list_offers(company_id)),
        "unread": _unread(user),
        "video": video_rooms.available(),
        "support_unread": user_support_unread(int(user["id"])),
    }


@router.get("/company/week")
def read_company_week(user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    week = company_week.read_company_week(int(user["company_id"]), int(user["id"]))
    if company_roles.is_limited(user):
        week["agenda"] = company_roles.only_theirs(user, week["agenda"], "offer_id")
        week["tasks"] = company_week.tasks_of(
            company_roles.entrusted(int(user["id"])), week["tasks"], week["agenda"], _unread(user)
        )
        week["results"] = company_week.read_results(
            int(user["company_id"]), offers=company_roles.entrusted(int(user["id"]))
        )
    return week


@router.put("/company/week")
def put_company_week(body: CompanyWeekBody, user: dict[str, Any] = Depends(current_company)) -> dict[str, bool]:
    company_week.set_company_summary(int(user["id"]), body.summary)
    return {"summary": body.summary}


@router.put("/company")
def put_company(
    body: CompanyDetails, background: BackgroundTasks, user: dict[str, Any] = Depends(company_owner)
) -> dict[str, Any]:
    before = (companies.get_company(int(user["company_id"])) or {}).get("status")
    company = companies.update_company(
        int(user["company_id"]), contact_name=body.contact_name, phone=body.phone, details=body.details()
    )
    if company["status"] == companies.STATUS_PENDING != before:
        background.add_task(companies.notify_admins, company["name"])
    return {"status": company["status"]}


@router.put("/company/logo")
def put_logo(file: UploadFile = File(...), user: dict[str, Any] = Depends(company_owner)) -> dict[str, str]:
    data = file.file.read(COMPANY_IMAGE_MAX_UPLOAD_BYTES + 1)
    return {"logo": company_images.set_logo(int(user["company_id"]), data)}


@router.delete("/company/logo")
def delete_logo(user: dict[str, Any] = Depends(company_owner)) -> dict[str, str]:
    return {"logo": company_images.set_logo(int(user["company_id"]), None)}


@router.put("/company/banner")
def put_banner(file: UploadFile = File(...), user: dict[str, Any] = Depends(company_owner)) -> dict[str, str]:
    data = file.file.read(COMPANY_IMAGE_MAX_UPLOAD_BYTES + 1)
    return {"banner": company_images.set_banner(int(user["company_id"]), data)}


@router.delete("/company/banner")
def delete_banner(user: dict[str, Any] = Depends(company_owner)) -> dict[str, str]:
    return {"banner": company_images.set_banner(int(user["company_id"]), None)}


@router.post("/company/photos")
def post_photo(file: UploadFile = File(...), user: dict[str, Any] = Depends(company_owner)) -> dict[str, list[str]]:
    data = file.file.read(COMPANY_IMAGE_MAX_UPLOAD_BYTES + 1)
    return {"photos": company_images.add_photo(int(user["company_id"]), data)}


@router.delete("/company/photos/{token}")
def delete_photo(token: str, user: dict[str, Any] = Depends(company_owner)) -> dict[str, list[str]]:
    return {"photos": company_images.remove_photo(int(user["company_id"]), token)}


@router.get("/company/page")
def read_own_page(user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    """Preview: also before the administrator has approved the company."""
    return company_offers.company_page(int(user["company_id"]), owner=True)


@router.put("/company/page")
def put_own_page(body: PageBody, user: dict[str, Any] = Depends(company_owner)) -> dict[str, bool]:
    company_showcase.save_page(int(user["company_id"]), body.model_dump())
    return {"ok": True}


@router.post("/company/posts")
def post_company_post(body: PostBody, user: dict[str, Any] = Depends(company_owner)) -> dict[str, bool]:
    company_showcase.save_post(int(user["company_id"]), body.model_dump())
    return {"ok": True}


@router.put("/company/posts/{post_id}")
def put_company_post(
    post_id: int, body: PostBody, user: dict[str, Any] = Depends(company_owner)
) -> dict[str, bool]:
    company_showcase.save_post(int(user["company_id"]), body.model_dump(), post_id)
    return {"ok": True}


@router.delete("/company/posts/{post_id}")
def remove_company_post(post_id: int, user: dict[str, Any] = Depends(company_owner)) -> dict[str, bool]:
    company_showcase.delete_post(int(user["company_id"]), post_id)
    return {"ok": True}


@router.get("/companies/{company_id}")
def read_company_page(company_id: int) -> dict[str, Any]:
    """Public page, without sign-in."""
    return company_offers.company_page(company_id)


@router.get("/companies/{company_id}/reviews")
def read_company_reviews(company_id: int) -> dict[str, Any]:
    """What candidates say about its recruitment, without sign-in."""
    company_offers.require_page(company_id)
    return recruitment_reviews.reviews_about(company_id)


@router.get("/company/reviews")
def read_own_reviews(user: dict[str, Any] = Depends(approved_company)) -> dict[str, Any]:
    return recruitment_reviews.reviews_about(int(user["company_id"]))


@router.put("/company/reviews/{review_id}/reply")
def reply_to_review(
    review_id: int, body: ReviewReplyBody, user: dict[str, Any] = Depends(approved_company)
) -> dict[str, Any]:
    recruitment_reviews.reply(int(user["company_id"]), review_id, body.reply)
    return recruitment_reviews.reviews_about(int(user["company_id"]))


@router.post("/companies/{company_id}/view")
def post_page_view(company_id: int, request: Request) -> dict[str, bool]:
    """Without sign-in, like the views of an offer: nothing says who opened the page."""
    count_view(request, "company", company_id, company_showcase.add_page_view)
    return {"ok": True}


@router.post("/company-posts/{post_id}/view")
def post_post_view(post_id: int, request: Request) -> dict[str, bool]:
    """A piece of news that came on the screen of a reader, without sign-in."""
    count_view(request, "post", post_id, lambda number: company_showcase.add_to_post(number, "views"))
    return {"ok": True}


@router.post("/company-posts/{post_id}/click")
def post_post_click(
    post_id: int, request: Request, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, bool]:
    """From the news of the home page to the page of the company."""
    count_view(request, "post-click", post_id, lambda number: company_showcase.add_to_post(number, "clicks"))
    return {"ok": True}


@router.get("/public-offers", dependencies=[Depends(check_public_search_limit)])
def browse_public_offers(filters: offer_browse.Filters = Depends()) -> dict[str, Any]:
    """Every open offer, without sign-in."""
    return offer_browse.browse_as_visitor(filters)


@router.get("/public-offers/{offer_id}")
def read_public_offer(offer_id: int) -> dict[str, Any]:
    """One offer online, without sign-in."""
    return company_offers.public_offer(offer_id)


@router.post("/company/offer-images")
def post_offer_image(
    file: UploadFile = File(...), user: dict[str, Any] = Depends(current_company)
) -> dict[str, str]:
    data = file.file.read(COMPANY_IMAGE_MAX_UPLOAD_BYTES + 1)
    return {"image": company_images.upload_offer_image(int(user["company_id"]), data)}


@router.get("/company-images/{token}")
def read_company_image(token: str) -> Response:
    """No sign-in, for <img>: the token cannot be guessed, and a new picture has a new one."""
    return Response(
        company_images.read_image(token),
        media_type=company_images.MIME_TYPE,
        headers={"Cache-Control": "private, max-age=604800, immutable", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/company/offers")
def post_offer(
    body: OfferBody, background: BackgroundTasks, user: dict[str, Any] = Depends(current_company)
) -> dict[str, Any]:
    offer = company_offers.save_offer(int(user["company_id"]), body.model_dump(), body.status)
    company_roles.entrust_own(user, offer["id"])
    _tell_check(background, user, offer)
    return offer


def _tell_check(background: BackgroundTasks, user: dict[str, Any], offer: dict[str, Any]) -> None:
    """Somebody has to read it before it goes online."""
    if offer["status"] == "checking":
        name = str((companies.get_company(int(user["company_id"])) or {}).get("name") or "")
        background.add_task(companies.notify_admins, name, "offer_to_check")


@router.get("/company/import-offers/template")
def read_import_template(user: dict[str, Any] = Depends(current_company)) -> Response:
    return Response(
        offer_import.template(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="offres-dowsonbost.csv"'},
    )


@router.post("/company/import-offers")
def import_offers(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    save: bool = Form(default=False),
    publish: bool = Form(default=False),
    user: dict[str, Any] = Depends(current_company),
) -> dict[str, Any]:
    """Without ``save``: what each line would become."""
    data = file.file.read(offer_import.MAX_BYTES + 1)
    lines = offer_import.import_offers(int(user["company_id"]), data, save=save, publish=publish)
    for line in lines:
        if line["status"] == "checking":
            _tell_check(background, user, line)
            break
    return {"lines": lines}


@router.get("/company/offers/{offer_id}")
def read_offer(offer_id: int, user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    return company_offers.get_offer(int(user["company_id"]), offer_id)


@router.put("/company/offers/{offer_id}")
def put_offer(
    offer_id: int, body: OfferBody, background: BackgroundTasks, user: dict[str, Any] = Depends(current_company)
) -> dict[str, Any]:
    offer = company_offers.save_offer(int(user["company_id"]), body.model_dump(), body.status, offer_id)
    _tell_check(background, user, offer)
    return offer


@router.post("/company/offers/{offer_id}/renew")
def keep_offer_online(offer_id: int, user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    return company_offer_closing.renew_offer(int(user["company_id"]), offer_id)


@router.delete("/company/offers/{offer_id}")
def remove_offer(offer_id: int, user: dict[str, Any] = Depends(current_company)) -> dict[str, bool]:
    company_offers.delete_offer(int(user["company_id"]), offer_id)
    return {"ok": True}


@router.get("/company/offers/{offer_id}/applications")
def read_offer_applications(
    offer_id: int, user: dict[str, Any] = Depends(approved_company)
) -> dict[str, Any]:
    company_id = int(user["company_id"])
    applications = company_offers.list_applications(company_id, offer_id)
    return {"applications": application_notes.attach_notes(company_id, int(user["id"]), applications)}


@router.get("/company/offers/{offer_id}/compare")
def compare_applications(
    offer_id: int,
    ids: list[int] = Query(max_length=candidate_compare.MOST),
    user: dict[str, Any] = Depends(approved_company),
) -> dict[str, Any]:
    return candidate_compare.compare(int(user["company_id"]), offer_id, ids)


def _tell_each(candidate_ids: list[int], kind: str, path: str, company_name: str, title: str) -> None:
    for candidate_id in candidate_ids:
        companies.notify(candidate_id, kind, path, sender=company_name, title=title)


def _tell_moved(background: BackgroundTasks, company_id: int, title: str, moved: dict[int, int], status: str) -> None:
    """The candidates, then the software of the company."""
    if moved:
        name = (companies.get_company(company_id) or {}).get("name", "")
        background.add_task(_tell_each, list(moved.values()), status, "/candidatures", name, title)
        background.add_task(
            company_api.call, company_id, "application.updated", application_ids=list(moved), status=status
        )


@router.post("/company/offers/{offer_id}/reject")
def reject_offer_applications(
    offer_id: int,
    body: RejectionBody,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(approved_company),
) -> dict[str, int]:
    """Several applications at once. ``rejected``: how many really changed."""
    company_id = int(user["company_id"])
    title, moved = company_offers.move_applications(company_id, offer_id, body.application_ids, "rejected")
    _tell_moved(background, company_id, title, moved, "rejected")
    return {"rejected": len(moved)}


@router.post("/company/offers/{offer_id}/move")
def move_offer_applications(
    offer_id: int, body: MoveBody, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_company)
) -> dict[str, int]:
    """Shortlists or hires several applicants at once. ``moved``: how many really changed."""
    company_id = int(user["company_id"])
    title, moved = company_offers.move_applications(company_id, offer_id, body.application_ids, body.status)
    _tell_moved(background, company_id, title, moved, body.status)
    return {"moved": len(moved)}


def _tell_interviews(planned: list[dict[str, Any]]) -> None:
    for interview in planned:
        interviews.tell("candidate", interview, "dates")


@router.post("/company/offers/{offer_id}/interviews")
def propose_interviews(
    offer_id: int, body: GroupInterviewBody, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_company)
) -> dict[str, int]:
    """The same dates to several applicants. ``invited``: how many got them."""
    planned = interviews.propose_several(int(user["company_id"]), offer_id, body.application_ids, body.model_dump())
    background.add_task(_tell_interviews, planned)
    return {"invited": len(planned)}


@router.post("/company/offers/{offer_id}/invite")
def invite_candidates(
    offer_id: int, body: GroupInvitationBody, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_company)
) -> dict[str, list[int]]:
    """Asks several candidates to apply. ``invited``: those who got the message."""
    company_id = int(user["company_id"])
    title, invited = company_chat.invite_several(company_id, body.candidate_ids, offer_id, body.message, int(user["id"]))
    name = (companies.get_company(company_id) or {}).get("name", "")
    background.add_task(_tell_each, invited, "invitation", f"/offres/{offer_id}", name, title)
    return {"invited": invited}


@router.get("/company/offers/{offer_id}/schools")
def read_schools_reached(offer_id: int, user: dict[str, Any] = Depends(approved_company)) -> dict[str, Any]:
    return offer_proposals.reach(int(user["company_id"]), offer_id)


@router.post("/company/offers/{offer_id}/schools")
def propose_to_schools(offer_id: int, user: dict[str, Any] = Depends(approved_company)) -> dict[str, Any]:
    """Every school of France; each one sends the offer to its students or not."""
    return offer_proposals.propose(int(user["company_id"]), offer_id)


@router.post("/company/offers/{offer_id}/finish")
def finish_offer(
    offer_id: int,
    body: FinishBody,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(approved_company),
) -> dict[str, int]:
    """The job is filled: closes the offer and answers the other candidates."""
    company_id = int(user["company_id"])
    title, moved = company_offers.finish_offer(company_id, offer_id, body.application_ids)
    _tell_moved(background, company_id, title, moved, "rejected")
    return {"rejected": len(moved)}


@router.get("/company/offers/{offer_id}/candidates")
def read_offer_candidates(offer_id: int, user: dict[str, Any] = Depends(approved_company)) -> dict[str, Any]:
    offer = company_offers.get_offer(int(user["company_id"]), offer_id)
    return {"candidates": company_offers.search_candidates(int(user["company_id"]), offer)}


@router.get("/company/applications/{application_id}")
def read_application(application_id: int, user: dict[str, Any] = Depends(approved_company)) -> dict[str, Any]:
    application = company_offers.get_application(int(user["company_id"]), application_id)
    company_offers.mark_application_seen(application_id)
    return application


@router.get("/company/applications/{application_id}/cv")
def read_application_cv(application_id: int, user: dict[str, Any] = Depends(approved_company)) -> Response:
    name = company_offers.get_application(int(user["company_id"]), application_id)["name"]
    return cv_response(*cv_files.read_application_cv(int(user["company_id"]), application_id), name)


@router.patch("/company/applications/{application_id}")
def patch_application(
    application_id: int,
    body: StatusBody,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(approved_company),
) -> dict[str, bool]:
    changed = company_offers.set_application_status(int(user["company_id"]), application_id, body.status)
    if changed and body.status != "received":
        name = (companies.get_company(int(user["company_id"])) or {}).get("name", "")
        background.add_task(
            companies.notify, changed["candidate_id"], body.status, "/candidatures",
            sender=name, title=changed["offer_title"],
        )
    if changed:
        _tell_software(background, user["company_id"], "application.updated", application_id, body.status)
    return {"ok": True}


def _tell_software(background: BackgroundTasks, company_id: int, event: str, application_id: int, status: str) -> None:
    background.add_task(company_api.call, int(company_id), event, application_id=int(application_id), status=status)


@router.get("/company/replies")
def read_replies(user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    return {"replies": company_replies.list_replies(int(user["company_id"]))}


@router.post("/company/replies")
def post_reply(body: ReplyBody, user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    return {"replies": company_replies.add_reply(int(user["company_id"]), body.name, body.body)}


@router.delete("/company/replies/{reply_id}")
def delete_reply(reply_id: int, user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    return {"replies": company_replies.delete_reply(int(user["company_id"]), reply_id)}


@router.post("/company/applications/{application_id}/notes")
def post_note(
    application_id: int, body: NoteBody, user: dict[str, Any] = Depends(approved_company)
) -> dict[str, bool]:
    application_notes.add_note(int(user["company_id"]), int(user["id"]), application_id, body.body)
    return {"ok": True}


@router.put("/company/notes/{note_id}")
def put_note(note_id: int, body: NoteBody, user: dict[str, Any] = Depends(approved_company)) -> dict[str, bool]:
    application_notes.update_note(int(user["company_id"]), int(user["id"]), note_id, body.body)
    return {"ok": True}


@router.delete("/company/notes/{note_id}")
def delete_note(note_id: int, user: dict[str, Any] = Depends(approved_company)) -> dict[str, bool]:
    application_notes.delete_note(int(user["company_id"]), int(user["id"]), note_id)
    return {"ok": True}


@router.put("/company/applications/{application_id}/interview")
def put_interview(
    application_id: int,
    body: InterviewBody,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(approved_company),
) -> dict[str, bool]:
    interview = interviews.propose(int(user["company_id"]), application_id, body.model_dump())
    background.add_task(interviews.tell, "candidate", interview, "dates")
    return {"ok": True}


@router.delete("/company/applications/{application_id}/interview")
def delete_interview(
    application_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(approved_company)
) -> dict[str, bool]:
    interview = interviews.cancel(int(user["company_id"]), application_id)
    background.add_task(interviews.tell, "candidate", interview, "cancelled")
    return {"ok": True}


@router.post("/company/candidates/search")
@computes
def search_candidates(body: SearchBody, user: dict[str, Any] = Depends(approved_company)) -> dict[str, Any]:
    criteria = company_offers.clean_search(body.model_dump())
    return {"candidates": company_offers.search_candidates(int(user["company_id"]), criteria)}


@router.post("/company/candidates/count")
@computes
def count_candidates(body: OfferBody, user: dict[str, Any] = Depends(approved_company)) -> dict[str, int]:
    """Shown while an offer is being written."""
    return {"count": company_offers.count_candidates(int(user["company_id"]), body.model_dump())}


@router.post("/company/candidates/{candidate_id}/invite")
def invite_candidate(
    candidate_id: int,
    body: InvitationBody,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(approved_company),
) -> dict[str, int]:
    company_roles.check_offer(user, body.offer_id)
    sent = company_chat.invite(int(user["company_id"]), candidate_id, body.offer_id, body.message, int(user["id"]))
    name = (companies.get_company(int(user["company_id"])) or {}).get("name", "")
    background.add_task(
        companies.notify, candidate_id, "invitation", f"/offres/{body.offer_id}", sender=name, title=sent["title"]
    )
    return {"conversation_id": sent["conversation_id"]}


@router.get("/company/conversations")
def read_company_conversations(user: dict[str, Any] = Depends(approved_company)) -> dict[str, Any]:
    return {"conversations": _conversations(user)}


@router.post("/company/conversations")
def post_company_conversation(
    body: ConversationStart, user: dict[str, Any] = Depends(approved_company)
) -> dict[str, int]:
    if not company_roles.offers_with(int(user["company_id"]), body.candidate_id):
        company_roles.check_offer(user, body.offer_id)
    return {"id": company_chat.start_conversation(int(user["company_id"]), body.candidate_id, body.offer_id)}


@router.get("/company/conversations/{conversation_id}")
def read_company_messages(
    conversation_id: int, user: dict[str, Any] = Depends(approved_company)
) -> dict[str, Any]:
    messages = company_chat.read_messages(
        company_chat.COMPANY, int(user["company_id"]), conversation_id, reader_id=int(user["id"])
    )
    return {"messages": messages}


@router.post("/company/conversations/{conversation_id}")
def post_company_message(
    conversation_id: int,
    body: MessageBody,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(approved_company),
) -> dict[str, bool]:
    sent = company_chat.send_message(
        company_chat.COMPANY, int(user["company_id"]), conversation_id, body.body, int(user["id"])
    )
    if sent["notify"]:
        name = (companies.get_company(int(user["company_id"])) or {}).get("name", "")
        background.add_task(companies.notify, sent["notify"], "message", "/messages", sender=name)
    return {"ok": True}


# --- Team -----------------------------------------------------------------


@router.get("/company/team")
def read_team(user: dict[str, Any] = Depends(current_company)) -> dict[str, Any]:
    return company_team.list_team(int(user["company_id"]))


@router.post("/company/team/invitations", dependencies=[Depends(check_public_form_limit)])
def post_team_invitation(body: TeamInvitationBody, user: dict[str, Any] = Depends(company_owner)) -> dict[str, str]:
    """``link`` is only given when the site cannot send e-mails."""
    return company_team.invite(int(user["id"]), user["full_name"], str(body.email), body.role, body.offers)


@router.delete("/company/team/invitations/{invitation_id}")
def delete_team_invitation(invitation_id: int, user: dict[str, Any] = Depends(company_owner)) -> dict[str, bool]:
    company_team.cancel_invitation(int(user["id"]), invitation_id)
    return {"ok": True}


@router.put("/company/team/{member_id}")
def put_team_role(member_id: int, body: RoleBody, user: dict[str, Any] = Depends(company_owner)) -> dict[str, bool]:
    company_roles.set_role(int(user["id"]), member_id, body.role, body.offers)
    return {"ok": True}


@router.delete("/company/team/{member_id}")
def delete_team_member(member_id: int, user: dict[str, Any] = Depends(company_owner)) -> dict[str, bool]:
    company_team.remove_member(int(user["id"]), member_id)
    return {"ok": True}


@router.put("/company/me")
def put_own_name(body: NameBody, user: dict[str, Any] = Depends(current_company)) -> dict[str, bool]:
    company_team.rename(int(user["id"]), body.full_name)
    return {"ok": True}


@router.post("/auth/team-invitation", dependencies=[Depends(check_public_form_limit)])
def read_team_invitation(body: InvitationToken) -> dict[str, str]:
    """Without sign-in: the company and the address behind a link. The token stays out of the server logs."""
    return company_team.read_invitation(body.token)


@router.post("/auth/join-company", dependencies=[Depends(check_public_form_limit)])
def join_company(body: JoinBody) -> dict[str, str]:
    return {"email": company_team.join(body.token, body.full_name, body.password, body.preferred_language)}


# --- Pool of candidates ----------------------------------------------------


@router.get("/company/pool")
def read_pool(user: dict[str, Any] = Depends(approved_company)) -> dict[str, Any]:
    return {"people": talent_pool.list_pool(int(user["company_id"]))}


@router.put("/company/pool/{candidate_id}")
def keep_candidate(
    candidate_id: int,
    body: PoolBody,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(approved_company),
) -> dict[str, bool]:
    company_id = int(user["company_id"])
    if talent_pool.keep(company_id, int(user["id"]), candidate_id, **body.model_dump()):
        name = (companies.get_company(company_id) or {}).get("name", "")
        background.add_task(companies.notify, candidate_id, "pool", "/profil", sender=name)
    return {"ok": True}


@router.delete("/company/pool/{candidate_id}")
def forget_candidate(candidate_id: int, user: dict[str, Any] = Depends(approved_company)) -> dict[str, bool]:
    talent_pool.remove(int(user["company_id"]), candidate_id)
    return {"ok": True}


# --- Recruitment software --------------------------------------------------


@router.get("/company/software")
def read_software_link(user: dict[str, Any] = Depends(company_owner)) -> dict[str, Any]:
    return company_api.read_link(int(user["id"]))


@router.post("/company/software/keys")
def post_software_key(body: KeyBody, user: dict[str, Any] = Depends(company_owner)) -> dict[str, str]:
    """The only time the key is shown."""
    company_offers.require_approved(int(user["id"]))
    return {"key": company_api.create_key(int(user["id"]), body.name)}


@router.delete("/company/software/keys/{key_id}")
def delete_software_key(key_id: int, user: dict[str, Any] = Depends(company_owner)) -> dict[str, bool]:
    company_api.delete_key(int(user["id"]), key_id)
    return {"ok": True}


@router.put("/company/software/webhook")
def put_webhook(body: WebhookBody, user: dict[str, Any] = Depends(company_owner)) -> dict[str, Any]:
    company_api.set_webhook(int(user["id"]), body.url)
    return company_api.read_link(int(user["id"]))


@router.post("/company/software/webhook/test")
def try_webhook(user: dict[str, Any] = Depends(company_owner)) -> dict[str, Any]:
    company_api.call(int(user["id"]), "ping")
    return company_api.read_link(int(user["id"]))


# --- Candidate ------------------------------------------------------------


@router.get("/company-offers")
def read_matching_offers(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    # One connection for the whole page instead of one per block.
    with connect():
        return {
            **company_offers.offers_for_candidate(user),
            "applications": company_offers.applications_of_candidate(int(user["id"])),
            "visible": bool(user["visible_to_companies"]),
            "alerts": bool(get_notification_settings(int(user["id"]))["company_offers_enabled"]),
        }


@router.get("/company-offers/all")
def browse_offers(
    filters: offer_browse.Filters = Depends(), user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    """Every open offer, with the score of the candidate."""
    return offer_browse.browse(filters, user)


@router.get("/apprenticeships")
def browse_apprenticeships(
    filters: apprenticeships.Filters = Depends(), user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    """Work-study offers of the companies and of the career sites. Free for every candidate."""
    return apprenticeships.browse(filters, user)


@router.get("/me/saved-offers")
def read_saved_offers(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"offers": offer_browse.saved_offers(int(user["id"]))}


@router.put("/me/saved-offers/{offer_id}")
def save_company_offer(offer_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    offer_browse.save_offer(int(user["id"]), offer_id)
    return {"saved": True}


@router.delete("/me/saved-offers/{offer_id}")
def forget_company_offer(offer_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    offer_browse.forget_offer(int(user["id"]), offer_id)
    return {"saved": False}


@router.get("/company-offers/{offer_id}")
def read_matching_offer(offer_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return company_offers.offer_for_candidate(user, offer_id)


@router.post("/company-offers/{offer_id}/view")
def post_offer_view(offer_id: int, request: Request) -> dict[str, bool]:
    """Without sign-in: visitors of the public pages count too. Nothing says who opened the offer."""
    count_view(request, "offer", offer_id, company_offers.add_view)
    return {"ok": True}


@router.post("/company-offers/{offer_id}/apply")
def apply_to_company_offer(
    offer_id: int,
    background: BackgroundTasks,
    body: ApplicationBody | None = None,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, bool]:
    offer = company_offers.apply_to_offer(
        user, offer_id, body.message if body else "", review=bool(body and body.review),
        answers=body.answers if body else {},
    )
    background.add_task(
        company_team.notify_team, offer["company_id"], "application", f"/offres/{offer['id']}",
        offers={int(offer["id"])}, sender=user["full_name"], title=offer["title"],
    )
    background.add_task(
        companies.notify, int(user["id"]), "applied", "/candidatures",
        sender=offer["company"]["name"], title=offer["title"],
    )
    _tell_software(background, offer["company_id"], "application.created", offer["application_id"], "received")
    return {"ok": True}


@router.post("/company-offers/{offer_id}/test")
def start_skills_test(
    offer_id: int, body: TestStart, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    return offer_questions.start_test(int(user["id"]), offer_id, body.extra_time)


@router.put("/company-offers/{offer_id}/test")
def answer_skills_test(
    offer_id: int, body: TestAnswers, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    return offer_questions.answer_test(int(user["id"]), offer_id, body.answers, body.done)


@router.get("/company-applications")
def read_my_company_applications(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return _my_applications(int(user["id"]))


def _my_applications(user_id: int) -> dict[str, Any]:
    applications = company_offers.applications_of_candidate(user_id)
    known = {int(application["company_id"]) for application in applications}
    return {
        "applications": recruitment_reviews.attach_reviews(user_id, applications),
        # Their application is gone; the review is still theirs to delete.
        "other_reviews": [one for one in recruitment_reviews.reviews_of(user_id) if one["company_id"] not in known],
    }


@router.put("/me/reviews/{company_id}")
def put_review(company_id: int, body: ReviewBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    notes = body.model_dump()
    recruitment_reviews.write(int(user["id"]), company_id, notes, notes.pop("comment"))
    return _my_applications(int(user["id"]))


@router.delete("/me/reviews/{company_id}")
def delete_review(company_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    recruitment_reviews.delete(int(user["id"]), company_id)
    return _my_applications(int(user["id"]))


@router.delete("/company-applications/{application_id}")
def withdraw_company_application(
    application_id: int, background: BackgroundTasks, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, bool]:
    interview = interviews.agreed(int(user["id"]), application_id)
    company_id = company_offers.withdraw_application(int(user["id"]), application_id)
    _tell_software(background, company_id, "application.withdrawn", application_id, "withdrawn")
    if interview:
        background.add_task(interviews.tell, "company", interview, "withdrawn")
    return {"ok": True}


@router.post("/company-applications/{application_id}/interview")
def post_interview_answer(
    application_id: int,
    body: InterviewAnswer,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, bool]:
    interview = interviews.answer(int(user["id"]), application_id, body.starts_at, body.message)
    background.add_task(interviews.tell, "company", interview, "accepted" if body.starts_at else "declined")
    return {"ok": True}


@router.get("/me/company-news")
def read_company_news(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"news": company_showcase.latest_news(int(user["id"]))}


@router.get("/me/followed-companies")
def read_followed_companies(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"companies": company_showcase.followed_companies(int(user["id"]))}


@router.put("/me/followed-companies/{company_id}")
def follow_company(company_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    company_showcase.follow(int(user["id"]), company_id)
    return {"followed": True}


@router.delete("/me/followed-companies/{company_id}")
def unfollow_company(company_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    company_showcase.unfollow(int(user["id"]), company_id)
    return {"followed": False}


@router.get("/me/pools")
def read_my_pools(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    """Companies that keep this profile for later."""
    return {"companies": talent_pool.companies_keeping(int(user["id"]))}


@router.delete("/me/pools/{company_id}")
def leave_pool(company_id: int, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    talent_pool.remove(company_id, int(user["id"]))
    return {"ok": True}


@router.put("/me/visibility")
def put_visibility(body: VisibilityBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    company_offers.set_visibility(int(user["id"]), body.visible)
    return {"visible": body.visible}


@router.put("/me/search-status")
def put_search_status(body: SearchStatusBody, user: dict[str, Any] = Depends(current_candidate)) -> dict[str, str]:
    company_offers.set_search_status(int(user["id"]), body.status)
    return {"status": body.status}


@router.put("/me/company-alerts")
def put_company_alerts(
    body: CompanyAlertsBody, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, bool]:
    company_offer_alerts.set_enabled(int(user["id"]), body.enabled)
    return {"enabled": body.enabled}


@router.get("/me/cv-file")
def read_my_cv_file(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"file": cv_files.current_cv_file(int(user["id"]))}


@router.put("/me/cv-file")
def put_my_cv_file(
    file: UploadFile = File(...), user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    data = file.file.read(ANALYSIS_JOB_MAX_PDF_BYTES + 1)
    return {"file": cv_files.upload_cv_file(int(user["id"]), data)}


@router.delete("/me/cv-file")
def delete_my_cv_file(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, bool]:
    cv_files.remove_cv_file(int(user["id"]))
    return {"ok": True}


@router.get("/me/cv-file/content")
def download_my_cv_file(user: dict[str, Any] = Depends(current_candidate)) -> Response:
    return cv_response(*cv_files.read_cv_file(int(user["id"])), user["full_name"])


@router.get("/me/company-conversations")
def read_my_conversations(user: dict[str, Any] = Depends(current_candidate)) -> dict[str, Any]:
    return {"conversations": company_chat.list_conversations(company_chat.CANDIDATE, int(user["id"]))}


@router.get("/me/company-conversations/{conversation_id}")
def read_my_messages(
    conversation_id: int, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, Any]:
    return {"messages": company_chat.read_messages(company_chat.CANDIDATE, int(user["id"]), conversation_id)}


@router.post("/me/company-conversations/{conversation_id}")
def post_my_message(
    conversation_id: int,
    body: MessageBody,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(current_candidate),
) -> dict[str, bool]:
    sent = company_chat.send_message(company_chat.CANDIDATE, int(user["id"]), conversation_id, body.body)
    if sent["notify"]:
        name = company_offers.short_name(user["full_name"])
        offers = company_roles.offers_with(sent["notify"], int(user["id"]))
        background.add_task(
            company_team.notify_team, sent["notify"], "message", "/messages", offers=offers, sender=name
        )
    return {"ok": True}


@router.put("/me/company-conversations/{conversation_id}/block")
def put_block(
    conversation_id: int, body: BlockBody, user: dict[str, Any] = Depends(current_candidate)
) -> dict[str, bool]:
    company_chat.set_blocked(int(user["id"]), conversation_id, body.blocked)
    return {"blocked": body.blocked}
