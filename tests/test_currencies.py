"""The minimum salary of a candidate is in euros; offers are written in any currency."""

from __future__ import annotations

import pytest

from freelance_platforms import infer_mission_daily_rate
from job_filters import apply_strict_job_filters, infer_job_salary_min, parse_annual_salary_eur


@pytest.mark.parametrize(
    ("text", "country", "euros"),
    [
        ("Salary: £45,000 - £55,000 per year", "gb", 53_828),
        ("£45k-£55k", "gb", 53_828),
        ("$120k", "us", 112_150),
        ("$120,000 per year", "ca", 78_431),
        ("$35 per hour", "us", 59_533),
        ("CHF 95'000", "ch", 102_703),
        ("600 000 FCFA par mois", "cm", 10_976),
        ("Salaire : 500 000 F CFA", "sn", 9_147),
        ("15 000 - 20 000 PLN", "pl", 40_632),
        ("12 000 DH / mois", "ma", 12_973),
        ("90k-110k", "us", 84_112),
        # Euros are read as before, also abroad.
        ("45 000 € par an", "", 45_000),
        ("45 000 € - 50 000 €", "ch", 45_000),
        ("40k-50k", "fr", 40_000),
        # Not a salary.
        ("Nous avons levé $25 million", "us", None),
        ("$500 signing bonus", "us", None),
        ("$500 bonus, then $90,000 per year", "us", 84_112),
        ("Équipe de 1200 personnes, 24/7", "cm", None),
    ],
)
def test_yearly_salary_in_euros(text, country, euros):
    assert parse_annual_salary_eur(text, country) == euros


def test_the_country_of_the_offer_gives_the_currency():
    offer = {"title": "Dev", "description": "90k-110k", "location": "Austin, Texas, United States"}
    assert infer_job_salary_min(offer) == 84_112
    assert infer_job_salary_min({**offer, "location": "Lyon"}, "France") == 90_000


def test_the_minimum_is_compared_in_euros():
    profile = {"country": "Cameroun", "countries": "Cameroun", "contract_type": "CDI", "salary_min": 12_000}
    jobs = [
        {"title": title, "location": "Douala, Cameroun", "description": f"CDI. Salaire {pay}"}
        for title, pay in (("Bas", "300 000 FCFA par mois"), ("Haut", "900 000 FCFA par mois"), ("Muet", "à discuter"))
    ]
    kept, stats = apply_strict_job_filters(jobs, profile)
    assert [job["title"] for job in kept] == ["Haut", "Muet"]
    assert stats["rejected_salary"] == 1


def test_day_rates_are_compared_in_euros():
    rates = [infer_mission_daily_rate({"description": text}) for text in ("Budget: 500 $/day", "TJM 100 000 FCFA", "TJM : 450 €")]
    assert rates == [467, 152, 450]
