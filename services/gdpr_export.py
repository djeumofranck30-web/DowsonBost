"""GDPR data export — portable JSON of the candidate's own records."""

from __future__ import annotations

from typing import Any

from persistence import (
    get_active_cv_document,
    get_notification_settings,
    list_analyses,
    list_connected_job_accounts,
    list_user_applications,
    utc_now_iso,
)
from services.application_notes import notes_about_candidate, notes_of_company
from services.companies import STATUS_APPROVED, get_company
from services.company_chat import COMPANY, list_conversations, read_messages
from services.company_images import list_photos
from services.company_offers import applications_of_candidate, invitations_of_candidate, list_offers
from services.company_replies import list_replies
from services.company_showcase import followed_companies, list_posts
from services.company_team import data_of_member
from services.cv_files import current_cv_file
from services import new_job
from services.interview_practice import practice_data
from services.offer_browse import saved_offers
from services.offer_questions import answers_of
from services.push import devices_of
from services.recruitment_reviews import reviews_about, reviews_of
from services.site_reviews import review_of
from services.referrals import referral_data
from services.reports import reports_of
from services.recommendations import recommendation_data
from services import minors, school_agreements
from services.school_requests import request_of
from services.school_shares import shares_of
from services.school_events import events_of_person
from services.schools import get_school, school_of_student
from services.talent_pool import companies_keeping, list_pool
from services.travel import read_home


def _company_data(user_id: int, side: str) -> dict[str, Any]:
    if side == "school":  # it writes to nobody but the administrator
        return {"school_posts": list_posts(user_id, removed=True)}
    company = get_company(user_id) if side == COMPANY else None
    # What candidates wrote is closed to a company that is not approved, or suspended: here too.
    candidates_closed = side == COMPANY and (company or {}).get("status") != STATUS_APPROVED
    data: dict[str, Any] = {
        "company_conversations": []
        if candidates_closed
        else [
            {**conversation, "messages": read_messages(side, user_id, conversation["id"], mark=False)}
            for conversation in list_conversations(side, user_id)
        ]
    }
    if side == COMPANY:
        data["company"] = company
        data["company_offers"] = list_offers(user_id)
        data["company_photos"] = list_photos(user_id)
        data["company_application_notes"] = [] if candidates_closed else notes_of_company(user_id)
        data["company_pool"] = [] if candidates_closed else list_pool(user_id)
        data["company_replies"] = list_replies(user_id)
        data["company_reviews"] = reviews_about(user_id)
        data["company_posts"] = list_posts(user_id, removed=True)
    return data


def _company_applications(user_id: int) -> list[dict[str, Any]]:
    """With what the companies wrote about the candidate: these notes are personal data too."""
    notes, answers = notes_about_candidate(user_id), answers_of(user_id)
    return [
        {
            **application, "company_notes": notes.get(int(application["id"]), []),
            "answers": answers.get(int(application["id"]), []),
        }
        for application in applications_of_candidate(user_id)
    ]


def export_user_data(user: dict[str, Any]) -> dict[str, Any]:
    """Build a JSON-serialisable export without secrets (no password hash)."""
    user_id = int(user["id"])
    profile = {
        key: user.get(key)
        for key in (
            "id",
            "full_name",
            "email",
            "phone",
            "created_at",
            "target_job_title",
            "contract_type",
            "contract_types",
            "search_status",
            "experience_level",
            "work_mode",
            "salary_min",
            "pay_min",
            "pay_currency",
            "skills_text",
            "diplomas_text",
            "experiences_text",
            "daily_rate",
            "portfolio_url",
            "background",
            "selected_countries",
            "home_city",
            "preferred_language",
            "cv_template",
            "cv_color",
            "google_linked",
            "two_factor",
        )
        if key in user or user.get(key) is not None
    }
    cv_doc = get_active_cv_document(user_id) or {}
    analyses = []
    for row in list_analyses(user_id, limit=50):
        analyses.append(
            {
                "id": row.get("id"),
                "created_at": row.get("created_at"),
                "target_job_title": row.get("target_job_title"),
                "jobs_found": row.get("jobs_found"),
                "job_provider": row.get("job_provider"),
                "analysis_depth": row.get("analysis_depth"),
            }
        )
    applications = []
    for entry in list_user_applications(user_id):
        job = entry.get("job") or {}
        applications.append(
            {
                "result_id": entry.get("result_id"),
                "status": entry.get("application_status"),
                "method": entry.get("application_method"),
                "cv": entry.get("applied_cv"),
                "score": entry.get("score"),
                "updated_at": entry.get("status_updated_at"),
                "title": job.get("title"),
                "company": job.get("company"),
                "url": job.get("url"),
            }
        )
    accounts = list_connected_job_accounts(user_id)
    settings = get_notification_settings(user_id)
    return {
        "exported_at": utc_now_iso(),
        "profile": profile,
        **minors.data_of(user_id),
        "cv": {
            "uploaded_at": cv_doc.get("uploaded_at"),
            "extracted_text": cv_doc.get("extracted_text") or "",
            # The file itself is downloaded from the profile page.
            "file": current_cv_file(user_id),
        },
        "notification_settings": {
            "email_alerts_enabled": bool(settings.get("email_alerts_enabled")),
            "auto_search_enabled": bool(settings.get("auto_search_enabled")),
            "auto_search_daily_limit": settings.get("auto_search_daily_limit"),
            "alert_min_score": settings.get("alert_min_score"),
            "watch_enabled": bool(settings.get("watch_enabled")),
            "watch_min_score": settings.get("watch_min_score"),
            "watch_interval_hours": settings.get("watch_interval_hours"),
            "company_offers_enabled": bool(settings.get("company_offers_enabled")),
            "weekly_goal": settings.get("weekly_goal"),
            "week_summary_enabled": bool(settings.get("week_summary_enabled")),
        },
        "notification_devices": devices_of(user_id),
        "job_accounts": [
            {
                "provider": item.get("provider"),
                "account_email": item.get("account_email"),
                "profile_url": item.get("profile_url"),
            }
            for item in accounts
        ],
        "analyses": analyses,
        "applications": applications,
        "visible_to_companies": bool(user.get("visible_to_companies")),
        "company_applications": _company_applications(user_id),
        "kept_by_companies": companies_keeping(user_id),
        "company_invitations": invitations_of_candidate(user_id),
        "reports": reports_of(user_id),
        "recruitment_reviews": reviews_of(user_id),
        "site_review": review_of(user_id),
        "followed_companies": followed_companies(user_id),
        "saved_company_offers": saved_offers(user_id),
        **recommendation_data(user_id),
        "travel": read_home(user_id),
        "interview_practices": practice_data(user_id),
        "new_job": new_job.read(user_id),
        **referral_data(user_id),
        "school": {**(get_school(user_id) or {}), "shared_offers": shares_of(user_id), "agreement": school_agreements.read(user_id)}
        if user.get("school_id") == user_id
        else school_of_student(user_id),
        "school_request": request_of(user_id),
        "school_events": events_of_person(user),
        **(
            data_of_member(user_id, company_id)
            if (company_id := int(user.get("company_id") or user.get("school_id") or user_id)) != user_id
            else _company_data(user_id, str(user.get("account_type") or "candidate"))
        ),
    }
