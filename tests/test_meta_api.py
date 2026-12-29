"""Reference data routes used by the React interface."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def _client() -> TestClient:
    from api.main import app

    return TestClient(app)


def test_form_options_lists_accepted_values():
    body = _client().get("/meta/options").json()
    assert "CDI" in body["contract_types"]
    assert {"value": "confirme", "label": body["experience_levels"][1]["label"]} in body["experience_levels"]
    assert any(item["value"] == "Informatique" for item in body["sectors"])
    assert "France" in body["countries"] and "Republique centrafricaine" in body["countries"]
    assert "France" in body["postal_countries"] and "Senegal" not in body["postal_countries"]
    assert body["pay"]["of_countries"]["Senegal"] == "XOF" and "France" not in body["pay"]["of_countries"]
    assert body["pay"]["currencies"]["XOF"]["period"] == "month"


def test_france_regions_include_departments():
    regions = _client().get("/geo/fr/regions").json()
    idf = next(r for r in regions if r["name"] == "Île-de-France")
    assert {"code": "75", "name": "Paris"} in idf["departments"]


@pytest.mark.parametrize(
    "typed,first",
    [
        ("lyo", ("Lyon", "69", "Auvergne-Rhône-Alpes")),
        ("st etienne", ("Saint-Étienne", "42", "Auvergne-Rhône-Alpes")),
        ("59000", ("Lille", "59", "Hauts-de-France")),
        ("PARIS", ("Paris", "75", "Île-de-France")),
    ],
)
def test_a_city_gives_its_department_and_region(typed, first):
    city = _client().get("/geo/fr/cities", params={"q": typed}).json()[0]
    assert (city["name"], city["department"]["code"], city["department"]["region"]) == first


def test_cities_need_two_letters_of_a_real_name():
    for typed in ("", "l", "zzzz", "00000"):
        assert _client().get("/geo/fr/cities", params={"q": typed}).json() == []


def test_communes_rejects_unknown_department():
    assert _client().get("/geo/fr/departments/999/communes").status_code == 404


def test_communes_uses_geo_api(monkeypatch):
    import api.meta as meta

    meta._communes.cache_clear()
    monkeypatch.setattr(meta, "fetch_commune_names", lambda code: ("Paris",) if code == "75" else ())
    assert _client().get("/geo/fr/departments/75/communes").json() == ["Paris"]
    meta._communes.cache_clear()


def test_analysis_options_list_depths_and_configured_engines(sqlite_db):
    body = _client().get("/meta/analysis").json()
    assert [d["value"] for d in body["depths"]] == ["rapide", "standard", "etendu"]
    assert body["default_depth"] == "standard"
    values = [p["value"] for p in body["providers"]]
    assert body["default_provider"] in values


def test_options_include_application_statuses():
    statuses = _client().get("/meta/options").json()["application_statuses"]
    assert {"new", "applied", "interview"} <= {s["value"] for s in statuses}


def test_country_geo_lists_zones_and_cities(monkeypatch):
    import api.meta as meta

    client = _client()
    schema = client.get("/geo/countries/Allemagne").json()
    assert schema["level1_label"] == "Länder"
    assert "Bayern" in schema["level1_options"]

    seen = []

    def fake_fetch(country, level1="", level2=""):
        seen.append((country, level1, level2))
        return {"Bayern": ("München", "Augsburg"), "Berlin": ("Berlin",)}.get(level1, ())

    monkeypatch.setattr(meta, "fetch_cities_for_zone", fake_fetch)
    cities = client.get("/geo/countries/Allemagne/cities?level1=Bayern&level1=Berlin").json()
    assert cities == ["Augsburg", "Berlin", "München"]
    assert seen == [("Allemagne", "Bayern", ""), ("Allemagne", "Berlin", "")]
    assert client.get("/geo/countries/Atlantide").status_code == 404


def test_options_list_languages_and_requests_follow_the_language_header(sqlite_db):
    client = _client()
    languages = client.get("/meta/options").json()["languages"]
    assert {"value": "fr", "label": "Français"} in languages
    assert {"value": "en", "label": "English"} in languages

    fr = client.post("/auth/login", json={"email": "nobody@example.com", "password": "x"})
    en = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "x"},
        headers={"X-DowsonBost-Lang": "en"},
    )
    assert fr.status_code == en.status_code == 401
    assert fr.json()["detail"] != en.json()["detail"]


def test_legal_notice_comes_from_the_server_settings(monkeypatch):
    monkeypatch.setenv("LEGAL_PHONE", "01 02 03 04 05")
    monkeypatch.delenv("LEGAL_ADDRESS", raising=False)
    body = _client().get("/meta/legal").json()
    assert body["phone"] == "01 02 03 04 05"
    assert body["address"] == ""
    monkeypatch.setenv("LEGAL_PUBLISHER", "Jane Doe")
    assert _client().get("/meta/legal").json()["publisher"] == "Jane Doe"


def test_labels_and_notices_follow_the_interface_language(sqlite_db, monkeypatch):
    client = _client()
    english = {"X-DowsonBost-Lang": "en"}

    def label(headers):
        statuses = client.get("/meta/options", headers=headers).json()["application_statuses"]
        return next(item["label"] for item in statuses if item["value"] == "rejected")

    assert (label({}), label(english)) == ("Refus", "Rejected")

    monkeypatch.setattr("api.meta.configured_providers", lambda secrets: ["adzuna"])
    providers = client.get("/meta/analysis", headers=english).json()["providers"]
    assert providers == [{"value": "adzuna", "label": "Adzuna (free)"}]


def test_server_texts_exist_in_every_interface_language():
    import json
    import re
    from pathlib import Path

    source = Path("frontend/src/i18n.tsx").read_text(encoding="utf-8")
    languages = re.findall(r'value: "(\w+)", label', source)
    assert {"fr", "en"} < set(languages)
    texts = {code: json.loads(Path(f"locales/{code}.json").read_text(encoding="utf-8")) for code in languages}
    # Texts used by the server: errors, labels, analysis progress, recruiter and candidate e-mails.
    source = "".join(Path(name).read_text(encoding="utf-8") for name in ("auth.py", "email_service.py", "api/meta.py"))
    prefixes = ("api.", "depth.", "experience.", "job_age.", "sector.", "status.", "analysis.progress.", "job.followup_",
                "job.apply_email_", "email.")
    shown = [key for key in texts["fr"] if key.startswith(prefixes) or (key.startswith("auth.") and f'"{key}"' in source)]
    assert len(shown) > 100
    for code, known in texts.items():
        assert [key for key in shown if not known.get(key) and key != "email.sent_brevo"] == [], code
