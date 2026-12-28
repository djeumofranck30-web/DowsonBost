"""Offers of companies without a closing date: told first, closed a week later."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from database import connect
from services import company_offer_closing
from services.company_offer_closing import run_due_company_offer_closings
from tests.test_company_api import OFFER, admin, approved, client, company  # noqa: F401 — fixtures


def ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()


@pytest.fixture
def mails(monkeypatch):
    sent: list[tuple] = []
    monkeypatch.setattr(company_offer_closing, "email_configured", lambda: True)
    monkeypatch.setattr(
        company_offer_closing, "notify_team", lambda user_id, kind, path, **values: sent.append((path, values)) or True
    )
    return sent


def set_dates(offer_id: int, **dates: str) -> None:
    with connect() as conn:
        for column, value in dates.items():
            conn.execute(f"UPDATE company_offers SET {column} = ? WHERE id = ?", (value, offer_id))


def test_told_a_week_before_then_closed(approved, mails) -> None:  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    path = f"/company/offers/{offer['id']}"
    assert offer["auto_closes_on"] == (datetime.now(timezone.utc).date() + timedelta(days=60)).isoformat()
    assert run_due_company_offer_closings() == {"closed": 0, "told": 0}

    set_dates(offer["id"], published_at=ago(54))
    assert run_due_company_offer_closings() == {"closed": 0, "told": 1}
    assert mails == [(f"/offres/{offer['id']}", {"offers": {offer["id"]}, "title": OFFER["title"], "days": 7})]
    assert approved("GET", path)["closing_soon"] is True
    assert run_due_company_offer_closings() == {"closed": 0, "told": 0}  # once

    set_dates(offer["id"], closing_notice_at=ago(8))
    assert run_due_company_offer_closings()["closed"] == 1
    assert approved("GET", path)["status"] == "closed"
    assert approved.client.get(f"/public-offers/{offer['id']}").status_code == 404
    # Published again: 60 new days.
    again = approved("PUT", path, OFFER)
    assert (again["status"], again["closing_soon"]) == ("published", False)
    assert run_due_company_offer_closings() == {"closed": 0, "told": 0}


def test_kept_online_by_the_company(approved, mails) -> None:  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    set_dates(offer["id"], published_at=ago(70), closing_notice_at=ago(6))
    kept = approved("POST", f"/company/offers/{offer['id']}/renew")
    assert (kept["closing_soon"], kept["published_at"]) == (False, ago(70)[:10] + kept["published_at"][10:])
    assert run_due_company_offer_closings() == {"closed": 0, "told": 0}
    set_dates(offer["id"], renewed_at=ago(54))
    assert run_due_company_offer_closings()["told"] == 1


def test_an_old_offer_is_never_closed_without_an_email(approved, mails, monkeypatch) -> None:  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    set_dates(offer["id"], published_at=ago(300))
    monkeypatch.setattr(company_offer_closing, "notify_team", lambda *_a, **_k: False)
    for _ in range(2):
        assert run_due_company_offer_closings() == {"closed": 0, "told": 0}
    assert approved("GET", f"/company/offers/{offer['id']}")["auto_closes_on"] >= date.today().isoformat()


def test_a_closing_date_or_a_draft_is_left_alone(approved, mails) -> None:  # noqa: F811
    later = (date.today() + timedelta(days=90)).isoformat()
    dated = approved("POST", "/company/offers", {**OFFER, "closes_on": later})
    draft = approved("POST", "/company/offers", {**OFFER, "status": "draft"})
    set_dates(dated["id"], published_at=ago(100))
    assert run_due_company_offer_closings() == {"closed": 0, "told": 0}
    assert dated["auto_closes_on"] == draft["auto_closes_on"] == ""
    approved("POST", f"/company/offers/{draft['id']}/renew", code=400)


def test_the_email_exists_in_every_language() -> None:
    from i18n import t

    texts = {t("company.mail.offer_closing_subject", locale=code, title="X", days=7) for code in ("fr", "en", "de", "es", "it", "pt")}
    assert len(texts) == 6 and all("X" in text and "7" in text for text in texts)
