"""Score and ATS filters between a company offer and a candidate."""

from __future__ import annotations

import pytest

from services.ats_match import build_candidate, evaluate, title_score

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
