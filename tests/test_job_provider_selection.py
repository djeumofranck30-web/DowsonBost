"""Users can pick two, three or more job-search engines."""

from __future__ import annotations

from pathlib import Path

from job_providers import (
    JOB_PROVIDER_ADZUNA,
    JOB_PROVIDER_ALL,
    JOB_PROVIDER_CAREER_SITES,
    JOB_PROVIDER_CHOICES,
    JOB_PROVIDER_WTTJ,
    encode_job_providers,
    parse_job_providers,
    selected_job_providers,
    uses_provider_fusion,
)

ROOT = Path(__file__).resolve().parents[1]


def test_parse_and_encode_multiple_job_providers() -> None:
    assert parse_job_providers("wttj,adzuna") == [JOB_PROVIDER_WTTJ, JOB_PROVIDER_ADZUNA]
    assert parse_job_providers("adzuna, wttj, career_sites") == [
        JOB_PROVIDER_CAREER_SITES,
        JOB_PROVIDER_WTTJ,
        JOB_PROVIDER_ADZUNA,
    ]
    assert parse_job_providers("all") == [JOB_PROVIDER_ALL]
    assert encode_job_providers([JOB_PROVIDER_WTTJ, JOB_PROVIDER_ADZUNA]) == "wttj,adzuna"
    assert encode_job_providers(list(JOB_PROVIDER_CHOICES)) == JOB_PROVIDER_ALL
    assert uses_provider_fusion("wttj,adzuna")
    assert uses_provider_fusion("all")
    assert not uses_provider_fusion("wttj")


def test_selected_job_providers_keeps_subset_and_can_drop_career() -> None:
    subset = selected_job_providers("career_sites,wttj,adzuna")
    assert subset[:2] == [JOB_PROVIDER_CAREER_SITES, JOB_PROVIDER_WTTJ]
    boards = selected_job_providers("career_sites,wttj,adzuna", include_career=False)
    assert JOB_PROVIDER_CAREER_SITES not in boards
    assert boards == [JOB_PROVIDER_WTTJ, JOB_PROVIDER_ADZUNA]
    career_only = selected_job_providers("career_sites", include_career=False)
    assert career_only == []


def test_job_provider_menu_labels_are_short() -> None:
    from i18n import job_provider_menu_label, set_locale

    set_locale("fr")
    assert job_provider_menu_label("hellowork") == "HelloWork"
    assert job_provider_menu_label("career_sites") == "Sites carrière"
    assert "Apify" not in job_provider_menu_label("jobteaser")


def test_adzuna_stays_off_without_its_agreement() -> None:
    from job_providers import configured_providers, provider_secrets_from_getter

    keys = {"ADZUNA_APP_ID": "id", "ADZUNA_APP_KEY": "key"}

    def engines(**extra: str) -> list[str]:
        settings = {**keys, **extra}
        return configured_providers(
            secrets=provider_secrets_from_getter(lambda name, default="": settings.get(name, default))
        )

    assert JOB_PROVIDER_ADZUNA not in engines()
    assert JOB_PROVIDER_ADZUNA in engines(ADZUNA_ENABLED="1")
    # A candidate who had chosen only Adzuna gets the other engines.
    assert selected_job_providers("adzuna", available=engines()) == selected_job_providers(
        "all", available=engines()
    )
