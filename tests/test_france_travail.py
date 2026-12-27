"""Official France Travail API."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest

import france_travail
from france_travail import SEARCH_URL, departments_for, search_offers
from job_filters import apply_strict_job_filters
from job_providers import JOB_PROVIDER_FRANCE_TRAVAIL, JOB_PROVIDER_LINKEDIN, configured_providers
from services import job_search

OFFER = {
    "id": "204XYZ",
    "intitule": "Comptable (H/F)",
    "description": "Tenue des comptes.",
    # Recent: the search leaves out the older offers.
    "dateCreation": f"{date.today() - timedelta(days=2)}T08:00:00.000Z",
    "lieuTravail": {"libelle": "33 - Bordeaux", "codePostal": "33000"},
    "entreprise": {"nom": "Acme"},
    "typeContrat": "CDI",
    "experienceLibelle": "3 An(s)",
    "salaire": {"libelle": "Annuel de 32000 Euros"},
    "contact": {"courriel": "prive@acme.test"},
}
KEYS = {"FRANCE_TRAVAIL_CLIENT_ID": "id", "FRANCE_TRAVAIL_CLIENT_SECRET": "secret"}


def _answer(payload=None, status: int = 200) -> MagicMock:
    response = MagicMock(ok=status < 400, status_code=status, text="")
    response.json.return_value = payload or {}
    return response


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(france_travail, "_token", {"value": "", "client": "", "expires_at": 0.0})
    post = MagicMock(return_value=_answer({"access_token": "jeton", "expires_in": 1499}))
    get = MagicMock(return_value=_answer({"resultats": [OFFER]}, status=206))
    monkeypatch.setattr(france_travail.requests, "post", post)
    monkeypatch.setattr(france_travail.requests, "get", get)
    return MagicMock(post=post, get=get)


def test_departments_come_from_a_department_or_a_region() -> None:
    assert departments_for("Gironde, France") == ["33"]
    assert departments_for("Provence-Alpes-Côte d'Azur, France") == ["04", "05", "06", "13", "83", "84"]
    assert departments_for("France") == departments_for("Lyon, France") == []


def test_offer_is_read_without_the_private_contact(api) -> None:
    (job,) = search_offers("Comptable H/F", "Gironde, France", "id", "s", contract_type="CDI", max_age_days=7)
    assert job["url"].endswith("/204XYZ")
    assert job["location"] == "Bordeaux, 33000, France"
    assert "32000" in job["description"]
    assert "prive@" not in str(job)
    params = api.get.call_args.kwargs["params"]
    assert params["motsCles"] == "Comptable"
    assert (params["departement"], params["typeContrat"], params["publieeDepuis"]) == ("33", "CDI", 7)


def test_offer_passes_the_department_filter(api) -> None:
    profile = {
        "country": "France",
        "contract_type": "CDI",
        "job_max_age_days": 30,
        "experience_level": "tous",
        "selected_departments": [{"code": "33", "name": "Gironde", "region": "Nouvelle-Aquitaine"}],
    }
    job = {**search_offers("Comptable", "Gironde, France", "id", "s")[0], "published_at": ""}
    assert apply_strict_job_filters([job], profile)[0]
    profile["selected_departments"] = [{"code": "59", "name": "Nord", "region": "Hauts-de-France"}]
    assert not apply_strict_job_filters([job], profile)[0]


def test_region_is_split_and_the_token_is_reused(api) -> None:
    search_offers("Comptable", "Provence-Alpes-Côte d'Azur, France", "id", "s")
    assert [call.kwargs["params"]["departement"] for call in api.get.call_args_list] == ["04,05,06,13,83", "84"]
    assert api.post.call_count == 1


def test_no_offer_and_revoked_token(api) -> None:
    api.get.side_effect = [_answer(status=401), _answer(status=204)]
    assert search_offers("Comptable", "", "id", "s") == []
    assert api.post.call_count == 2


def test_wrong_keys_are_explained(api) -> None:
    api.post.return_value = _answer(status=400)
    with pytest.raises(RuntimeError, match="FRANCE_TRAVAIL_CLIENT_ID"):
        search_offers("Comptable", "", "id", "s")


def test_official_access_does_not_need_serpapi(api, monkeypatch) -> None:
    monkeypatch.setattr(job_search, "get_secret", lambda name, default="": KEYS.get(name, default))
    available = configured_providers(
        secrets={"france_travail_client_id": "id", "france_travail_client_secret": "s"}
    )
    assert JOB_PROVIDER_FRANCE_TRAVAIL in available
    assert JOB_PROVIDER_LINKEDIN not in available
    monkeypatch.setattr(job_search, "serpapi_quota_exhausted", lambda: True)
    found = job_search._search_all_providers_with_fallback(
        "Comptable", "Gironde, France", "France", providers=[JOB_PROVIDER_FRANCE_TRAVAIL]
    )
    assert found["jobs"][0]["source"] == "France Travail"
    assert job_search.search_jobs(JOB_PROVIDER_FRANCE_TRAVAIL, "Comptable", "", "Canada") == []
    assert SEARCH_URL in api.get.call_args.args
