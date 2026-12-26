"""The sector is a preference: it moves offers up and never drops one."""

from __future__ import annotations

import pytest

from job_filters import apply_strict_job_filters, in_preferred_sector
from services.pipeline import job_closeness, rank_jobs_for_cv

PROFILE = {
    "contract_type": "CDI",
    "experience_level": "tous",
    "country": "France",
    "selected_countries": ["France"],
    "admin_regions": ["Île-de-France"],
    "selected_departments": [{"code": "75", "name": "Paris", "region": "Île-de-France"}],
    "selected_cities": ["Paris"],
    "job_max_age_days": 30,
}


def _offer(title: str, description: str = "", company: str = "Acme") -> dict:
    return {"title": title, "description": description, "company": company, "location": "Paris (75)", "url": title}


def _titles(jobs: list[dict], wanted: str, sectors: list[str]) -> list[str]:
    profile = {**PROFILE, "target_sectors": sectors}
    return [job["title"] for job in rank_jobs_for_cv(jobs, "", [], target_job_title=wanted, user_profile=profile)]


@pytest.mark.parametrize("sectors", [["Santé"], ["Autre"], []])
def test_no_offer_is_dropped_for_its_sector(sectors) -> None:
    offers = [_offer("Infirmier de nuit", "Poste en clinique."), _offer("Développeur Python", "API internes.")]
    # Nor for the sectors the AI read in the CV.
    kept, _stats = apply_strict_job_filters(offers, {**PROFILE, "target_sectors": sectors}, {"secteurs": ["Finance"]})
    assert len(kept) == 2


@pytest.mark.parametrize(
    "offer,expected",
    [
        (_offer("Infirmier de nuit"), True),
        (_offer("Développeur Python", "Logiciels pour les hôpitaux et le suivi des patients."), True),
        (_offer("Développeur Python", "Mutuelle santé et tickets restaurant."), False),  # a benefit
        (_offer("Développeur Python", "Il fait beau."), False),
    ],
)
def test_health_is_recognised(offer, expected) -> None:
    assert in_preferred_sector(offer, {"target_sectors": ["Santé"]}) is expected


def test_preferred_sector_comes_first_but_after_the_job() -> None:
    offers = [
        _offer("Développeur Python"),
        _offer("Business Developer", company="Clinique du Parc"),
        _offer("Développeur Python - Santé"),
    ]
    assert _titles(offers, "Développeur Python", ["Santé"]) == [
        "Développeur Python - Santé", "Développeur Python", "Business Developer",
    ]
    assert _titles(offers, "Développeur Python", [])[0] == "Développeur Python"


@pytest.mark.parametrize(
    "title,wanted,expected",
    [
        ("Développeur Python Angular (H/F)", "Développeur Python", 3),
        ("Data Analyst Marketing", "Data analyst", 3),
        ("Software Engineer Go", "Développeur Python", 2),
        ("Business Developer", "Développeur Python", 0),
        ("Business Analyst", "Data analyst", 0),
        ("Sjuksköterska", "Infirmier", 1),  # nothing tells: another language
    ],
)
def test_job_closeness(title, wanted, expected) -> None:
    assert job_closeness(title, wanted) == expected
