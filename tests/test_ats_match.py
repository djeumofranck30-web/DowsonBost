"""Score and ATS filters between a company offer and a candidate."""

from __future__ import annotations

import pytest

from datetime import date

from job_filters import normalize_text
from services.ats_match import build_candidate, evaluate, title_score
from services.experience import years_worked
from services.skills import mentions

USER = {
    "target_job_title": "Développeur Python",
    "contract_type": "CDI",
    "experience_level": "confirme",
    "preferred_language": "fr",
    "selected_countries": ["France"],
    "admin_regions": ["Île-de-France"],
    "selected_departments": [{"code": "75", "name": "Paris", "region": "Île-de-France"}],
    "selected_cities": ["Paris"],
    "work_mode": "tous",
    "salary_min": 40000,
    "skills_text": "Python, JavaScript, C++, Docker",
    "diplomas_text": "Master informatique",
    "experiences_text": "5 ans d'expérience en développement. Anglais courant.",
}
OFFER = {
    "title": "Développeuse Python (H/F)",
    "contract_type": "CDI",
    "country": "France",
    "region": "Île-de-France",
    "department_code": "75",
    "city": "Paris",
    "required_skills": ["Python", "Docker"],
    "min_experience_years": 3,
    "min_diploma": "bac3",
    "languages": ["Anglais"],
    "min_score": 60,
}


def _match(offer=None, user=None):
    return evaluate({**OFFER, **(offer or {})}, build_candidate({**USER, **(user or {})}))


def test_perfect_match():
    match = _match()
    assert match["score"] == 100 and match["eligible"]
    assert match["failed"] == match["unknown"] == match["missing"] == []


@pytest.mark.parametrize("skill,known", [("Java", False), ("C", False), ("c++", True), ("Kotlin ou Docker", True)])
def test_skills_are_whole_words(skill, known):
    assert (_match({"required_skills": [skill]})["found"] == [skill]) is known


def test_missing_skill_only_blocks_with_strict_filters():
    lacking = {"required_skills": ["Python", "Docker", "JavaScript", "Rust"]}
    match = _match(lacking)
    assert match["missing"] == ["Rust"] and match["eligible"]
    assert not _match({**lacking, "strict_filters": True})["eligible"]


@pytest.mark.parametrize(
    "offer,user,code",
    [
        ({"contract_type": "Stage"}, {}, "contract"),
        ({"region": "Occitanie", "department_code": "31", "city": "Toulouse"}, {}, "location"),
        ({"country": "Allemagne", "work_mode": "remote"}, {}, "location"),
        ({"work_mode": "onsite"}, {"work_mode": "remote"}, "work_mode"),
        ({"salary_min": 25000, "salary_max": 30000}, {}, "salary"),
    ],
)
def test_wishes_of_the_candidate_always_block(offer, user, code):
    match = _match(offer, user)
    assert match["failed"] == [code] and not match["eligible"]


def test_remote_offer_ignores_the_city():
    assert _match({"work_mode": "remote", "region": "", "department_code": "31", "city": "Toulouse"})["eligible"]


def test_experience_and_diploma():
    assert "experience" in _match({"min_experience_years": 8})["failed"]
    assert "diploma" in _match({"min_diploma": "bac8"})["failed"]
    assert "diploma" in _match(user={"diplomas_text": "Certification scrum master"})["unknown"]


def test_minimum_score():
    assert not _match({"title": "Boulanger", "required_skills": ["Pain"], "min_score": 60})["eligible"]


def test_title_score():
    assert title_score("Python Developer", ["Développeur Python"]) == 100
    assert title_score("Infirmier de nuit", ["Développeur Python"]) == 0


@pytest.mark.parametrize(
    "offer,candidate,low,high",
    [
        ("Assistant administratif", "Secrétaire", 85, 100),
        ("Vendeur", "Conseiller de vente", 85, 100),
        ("Comptable", "Accountant", 85, 100),
        ("Boulanger", "Pâtissier", 50, 50),
        ("Serveur", "Développeur serveur", 0, 30),
        ("Plombier", "Comptable", 0, 0),
    ],
)
def test_jobs_are_compared_by_meaning(offer, candidate, low, high):
    assert low <= title_score(offer, [candidate]) <= high


def test_another_job_is_never_proposed():
    offer = {"title": "Comptable", "required_skills": [], "min_experience_years": 0, "min_score": 0}
    match = _match(offer)
    assert "job" in match["failed"] and not match["eligible"]
    assert not _match({**offer, "required_skills": ["Docker"]})["eligible"]
    # Changing jobs with the right skills stays possible.
    assert _match({**offer, "required_skills": ["Docker", "Python", "Excel"]})["eligible"]


@pytest.mark.parametrize(
    "skill,text,known",
    [
        ("JavaScript", "HTML, JS", True),
        ("React", "ReactJS", True),
        ("Node.js", "NodeJS", True),
        ("Gestion de projet", "Gestion de projets", True),
        ("Relation client", "relation clientèle", True),
        ("Anglais", "English", True),
        (".NET", "salaire net", False),
        ("Java", "JavaScript", False),
        ("Sass", "SA", False),
    ],
)
def test_other_names_of_a_skill(skill, text, known):
    assert mentions(normalize_text(text), skill) is known


@pytest.mark.parametrize(
    "work,cv,years",
    [
        ("2012 - 2024 : comptable", "", 12),
        ("janv. 2019 à mars 2021", "", 2),
        ("Mars 2020 au 15 avril 2021", "", 1),
        ("Depuis 2018 : vendeur", "", 9),
        ("2015 - 2018 A\n2017 - 2020 B", "", 5),
        ("Stage 2019 - 2021", "", None),
        ("", "Expérience professionnelle\n2016 - 2020 Vendeur\nFormation\n2012 - 2015 Licence", 4),
        ("", "2012 - 2015 Licence", None),
    ],
)
def test_years_come_from_the_dates(work, cv, years):
    assert years_worked(work, cv, today=date(2026, 12, 25)) == years


def test_dates_win_over_the_level_of_the_profile():
    match = _match({"min_experience_years": 10}, {"experience_level": "junior", "experiences_text": "2012 - 2024 : dev"})
    assert "experience" not in match["failed"]
