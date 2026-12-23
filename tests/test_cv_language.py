"""The adapted CV is written, and its sections named, in the language the candidate chose."""

from __future__ import annotations

import pytest

from cv_layout import ATS_2026_RULES, ats_section_title, parse_adapted_cv, prepare_structured_cv, public_cv_text
from document_generation import LETTER_LANGUAGES, generate_adapted_cv
from i18n import LOCALE_LABELS

JOB = {"title": "React Developer", "company": "Acme", "description": "React, Python"}
MATCH = {"titre_cv_recommande": "Développeuse React", "modifications_cv": ["Mettre en avant la logistique"]}
FRENCH_CV = """NOM: Jane Doe

## PROFIL
Développeuse avec quatre ans dans la logistique.

## EXPERIENCE
POSTE: Développeuse web
ENTREPRISE: Beta
PERIODE: janvier 2020 - aujourd'hui
LIEU: Lyon
- Conception de services web pour les entrepôts du groupe
- Mise en place des tests dans une équipe de cinq personnes
"""
ENGLISH_CV = """NOM: Jane Doe
TITRE: whatever

## PROFIL
Web developer with four years in logistics.

## COMPETENCES
React | Python

## EXPERIENCE
POSTE: Web developer
ENTREPRISE: Beta
PERIODE: January 2020 - present
LIEU: Paris
- Designed web services for the warehouses of the group
- Set up testing in a team of five people
"""


def _generate(answer: str, language: str) -> tuple[str, list[str]]:
    prompts: list[str] = []

    def llm(system: str, _user: str, **_kwargs) -> str:
        prompts.append(system)
        return answer

    profile = {"preferred_language": language}
    return generate_adapted_cv(FRENCH_CV, JOB, MATCH, profile, llm_call=llm), prompts


def test_a_translated_cv_keeps_the_facts_without_doubling_the_missions():
    text, prompts = _generate(ENGLISH_CV, "en")
    assert len(prompts) == 1 and "rédigé en anglais" in prompts[0]
    job = parse_adapted_cv(text).experiences[0]
    assert (job.title, job.company, job.period, job.location) == ("Web developer", "Beta", "January 2020 - present", "Lyon")
    assert len(job.bullets) == 2 and not any("entrepôts" in bullet for bullet in job.bullets)
    cv = prepare_structured_cv(text, job=JOB, match=MATCH, user_profile={"preferred_language": "en"})
    printed = public_cv_text(cv)
    assert cv.title == "React Developer"
    assert "WORK EXPERIENCE" in printed and "EXPÉRIENCE" not in printed


def test_dates_changed_by_the_translation_are_put_back():
    text, _ = _generate(ENGLISH_CV.replace("January 2020", "January 2018"), "en")
    assert "PERIODE: janvier 2020 - aujourd'hui" in text


def test_a_french_cv_is_written_as_before():
    text, prompts = _generate(FRENCH_CV, "fr")
    assert "LANGUE OBLIGATOIRE" not in prompts[0] and ATS_2026_RULES in prompts[0]
    assert "Conception de services web" in text


def test_a_cv_that_stayed_in_french_keeps_french_titles():
    cv = prepare_structured_cv(FRENCH_CV, job=JOB, user_profile={"preferred_language": "de"})
    assert cv.language == "fr"


def test_missions_in_another_alphabet_are_not_merged():
    cv = prepare_structured_cv(
        "## EXPERIENCE\nPOSTE: Разработчик\nENTREPRISE: Beta\n"
        "- Разработка сервисов на Python для складов\n- Обучение новых коллег языку Python\n",
        user_profile={"preferred_language": "ru"},
    )
    assert len(cv.experiences[0].bullets) == 2 and cv.language == "ru"


@pytest.mark.parametrize("language", sorted(LOCALE_LABELS))
def test_every_language_names_its_sections(language):
    assert language in LETTER_LANGUAGES
    for key in ("profile", "skills", "experience", "education", "languages", "licenses", "projects", "publications", "interests"):
        title = ats_section_title(key, language)
        assert title and not title.startswith("cv.section")
    if language not in ("fr", "en"):
        assert ats_section_title("experience", language) != ats_section_title("experience", "en")
