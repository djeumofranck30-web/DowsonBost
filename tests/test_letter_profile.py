"""Cover letters follow the candidate's language and the "Parcours" fields."""

from __future__ import annotations

import pytest

from cv_layout import is_french_letter, render_cover_letter_pdf
from document_generation import (
    fallback_cover_letter,
    generate_adapted_cv,
    generate_cover_letter,
    generate_freelance_proposal,
    letter_language,
)

JOB = {"title": "Python Developer", "company": "Acme", "description": "Python"}
MATCH = {"modifications_cv": ["Reformuler les expériences de gestion de projet informatique"]}
PROFILE = {
    "full_name": "Jane Doe",
    "diplomas_text": "Master informatique 2020",
    "experiences_text": "Trois ans de support applicatif",
    "portfolio_url": "https://folio.example.com",
    "skills_text": "Kotlin",
}
ENGLISH = (
    "Subject: Application for the Python Developer position — Acme\n\n"
    "Dear Hiring Manager,\n\n"
    "I am writing to apply for the Python Developer position at Acme, where my experience "
    "with Python services would be useful to your team from the first weeks.\n\n"
    "I look forward to meeting you.\n\nKind regards,\n\nJane Doe"
)


@pytest.mark.parametrize("generate", [generate_cover_letter, generate_adapted_cv])
def test_profile_facts_reach_the_ai(generate):
    prompts = []
    generate("CV Python", JOB, {}, PROFILE, llm_call=lambda s, u, **_k: prompts.append(u) or "Python Developer Acme")
    for value in ("Master informatique 2020", "Trois ans de support", "folio.example.com", "Kotlin"):
        assert value in prompts[0]


def test_english_letter_is_asked_once_and_kept_in_english():
    calls = []

    def llm(system, user, **_kwargs):
        calls.append(system)
        return ENGLISH

    letter = generate_cover_letter("CV", JOB, MATCH, {**PROFILE, "preferred_language": "en"}, llm_call=llm)
    assert "en anglais." in calls[0] and "en français." not in calls[0]
    assert len(calls) == 1  # French report wording is not searched for in an English letter
    assert letter == ENGLISH

    import fitz

    text = fitz.open(stream=render_cover_letter_pdf(letter, job=JOB, user_profile=PROFILE))[0].get_text()
    assert "Dear Hiring Manager" in text
    assert "Madame" not in text and "Cordialement" not in text


def test_letters_follow_the_chosen_language_whatever_its_alphabet():
    assert letter_language({"preferred_language": "de"}) == "de"
    assert letter_language({"preferred_language": "ar"}) == "ar"
    assert letter_language({"preferred_language": "xx"}) == "fr"
    assert letter_language({}) == "fr"


def test_letters_written_without_ai_follow_language_and_profile():
    french = fallback_cover_letter("", JOB, {}, PROFILE)
    assert "Madame, Monsieur," in french and "Master informatique 2020" in french
    english = fallback_cover_letter("", JOB, {}, {**PROFILE, "preferred_language": "en"})
    assert "Dear Sir or Madam," in english and "Master informatique 2020" in english
    assert "Madame" not in english and not is_french_letter(english)
    proposal = generate_freelance_proposal("", JOB, {**PROFILE, "preferred_language": "en"})
    assert proposal.startswith("Hello,") and "Education: Master" in proposal
