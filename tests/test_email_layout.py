"""One layout for the e-mails of the site, and none for the letters to recruiters."""

from __future__ import annotations

import re

import pytest

import email_layout
import email_service
from email_layout import Item, Link, render_email
from services import companies, incident_alerts

LANGUAGES = ("fr", "en", "de", "es", "it", "pt")
JOB = {"title": "Dev <b>", "company": "A&B", "url": "https://jobs.example.com/1?a=1&b=2"}


@pytest.fixture()
def outbox(monkeypatch):
    """Everything stops before the network."""
    sent: list[dict] = []
    monkeypatch.setattr(email_service, "email_configured", lambda: True)
    monkeypatch.setattr(
        email_service, "_send", lambda to, subject, **options: sent.append({"subject": subject, **options}) or (True, "")
    )
    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com")
    return sent


@pytest.mark.parametrize("locale", LANGUAGES)
def test_every_email_has_the_layout_and_a_text_version(outbox, locale):
    offers = [{"score": 90, "job": JOB}]
    email_service.send_email_confirmation_code("j@example.com", "ABCD2345", locale=locale)
    email_service.send_password_reset_code_email("j@example.com", "ABCD2345", locale=locale)
    email_service.send_password_reset_email("j@example.com", "https://app.example.com/reset?t=1", locale=locale)
    email_service.send_application_confirmation_email("j@example.com", "Jeanne", JOB, locale=locale)
    email_service.maybe_send_analysis_alert(
        "j@example.com", "Jeanne", "Dev", offers, {"email_alerts_enabled": True}, locale=locale
    )
    companies._send_mail("j@example.com", "", locale, "message", "/messages", {"sender": "A&B"})
    assert len(outbox) == 6
    for mail in outbox:
        page, text = mail["html_body"], mail["text_body"]
        assert f'<html lang="{locale}">' in page and "DowsonBost</td>" in page
        assert "<b>" not in page
        assert not re.search(r"\bemail\.\w", page + text)  # no missing translation
        assert "<td" not in text and "&amp;" not in text
    for code_mail in outbox[:2]:
        assert "ABCD2345" in code_mail["html_body"] and "ABCD2345" in code_mail["text_body"]
    for mail, url in zip(
        outbox[2:],
        ("/reset?t=1", "/candidatures", "/alertes", "/messages"),
        strict=True,
    ):
        assert f'href="https://app.example.com{url}"' in mail["html_body"]
        assert f"https://app.example.com{url}" in mail["text_body"]
    assert JOB["url"] in outbox[4]["text_body"]


def test_letter_to_the_recruiter_stays_personal(outbox):
    email_service.send_application_email("rh@example.com", "Candidature", "Madame,\n\nMon CV.\n\nJeanne", locale="fr")
    page = outbox[0]["html_body"]
    assert "DowsonBost" not in page and "<table" not in page and "<a " not in page
    assert outbox[0]["text_body"] == "Madame,\n\nMon CV.\n\nJeanne"


def test_unsafe_addresses_never_become_links():
    bad = Link("Voir", "javascript:alert(1)")
    page, text = render_email(locale="fr", heading="H", intro=["I"], items=[Item("T", link=bad)], button=bad)
    assert "javascript" not in page + text


def test_logo_replaces_the_name_from_one_place(monkeypatch):
    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com")
    monkeypatch.setattr(email_layout, "LOGO_PATH", "/logo-email.png")
    page, _text = render_email(locale="fr", heading="H", intro=["I"])
    assert '<img src="https://app.example.com/logo-email.png" alt="DowsonBost"' in page


def test_incident_email_has_a_text_version():
    page, text = incident_alerts._incident_email("[DowsonBost] Limite", [{"title": "Limite IA", "message": "<b>"}] * 2)
    assert "Limite IA (2 fois)" in page and "Limite IA (2 fois) · <b>" in text
